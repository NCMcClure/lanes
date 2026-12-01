//! The Lanes desktop shell: one window, a tray icon, and the companion running beside it.

mod companion;

use companion::{Companion, Connection, CHANGED_EVENT};
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, RunEvent, State, WindowEvent};
use tauri_plugin_autostart::MacosLauncher;

/// Passed when the app is started at login, so it starts in the tray instead of opening a window.
const HIDDEN_ARG: &str = "--hidden";
/// Told to the page after the tray's "Sync now", with the companion's HTTP status (0: not reached).
const TRAY_SYNC_EVENT: &str = "tray-sync";

/// Where the page finds the companion: its port and token, or why it isn't running yet.
/// Asked for by command, never put in the page's address or left in a global.
#[tauri::command]
fn companion_connection(companion: State<'_, Companion>) -> Connection {
    companion.connection()
}

/// The page's "Try again" when the companion isn't answering.
#[tauri::command]
fn restart_companion(companion: State<'_, Companion>) {
    companion.restart();
}

fn show_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

fn tray_sync(app: &AppHandle) {
    let companion = app.state::<Companion>().inner().clone();
    let app = app.clone();
    std::thread::spawn(move || {
        let status = match companion.connection() {
            Connection::Ready { port, token } => companion::sync_now(port, &token).unwrap_or(0),
            _ => 0,
        };
        let _ = app.emit(TRAY_SYNC_EVENT, status);
        let _ = app.emit(CHANGED_EVENT, ());
    });
}

fn build_tray(app: &AppHandle) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "Open Lanes", true, None::<&str>)?;
    let sync = MenuItem::with_id(app, "sync", "Sync now", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Quit Lanes", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&open, &sync, &PredefinedMenuItem::separator(app)?, &quit])?;

    // macOS draws a template icon in the menu bar's own colour; elsewhere the full-colour mark
    // reads on a light or a dark panel alike.
    #[cfg(target_os = "macos")]
    let icon = tauri::include_image!("icons/tray-template.png");
    #[cfg(not(target_os = "macos"))]
    let icon = tauri::include_image!("icons/tray.png");

    TrayIconBuilder::with_id("main")
        .icon(icon)
        .icon_as_template(cfg!(target_os = "macos"))
        .tooltip("Lanes")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id.as_ref() {
            "open" => show_window(app),
            "sync" => tray_sync(app),
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = event {
                show_window(tray.app_handle());
            }
        })
        .build(app)?;
    Ok(())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let companion = Companion::new();

    let app = tauri::Builder::default()
        // First, so a second launch only brings the open window forward.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| show_window(app)))
        .plugin(tauri_plugin_autostart::init(MacosLauncher::LaunchAgent, Some(vec![HIDDEN_ARG])))
        .plugin(tauri_plugin_dialog::init())
        .manage(companion.clone())
        .invoke_handler(tauri::generate_handler![companion_connection, restart_companion])
        .setup(|app| {
            build_tray(app.handle())?;
            app.state::<Companion>().start(app.handle().clone());
            if !std::env::args().any(|a| a == HIDDEN_ARG) {
                show_window(app.handle());
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            // Closing the window keeps Lanes running in the tray; Quit is in the tray menu.
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building the Lanes app");

    app.run(move |_app, event| match event {
        // With no window open the app would otherwise exit; it lives in the tray until Quit.
        RunEvent::ExitRequested { api, code: None, .. } => api.prevent_exit(),
        RunEvent::Exit => companion.shutdown(),
        _ => {}
    });
}
