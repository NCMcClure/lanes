fn main() {
    // Only the commands named here can be called from the page, and only through the
    // `allow-*` permissions that capabilities/main.json grants.
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(
        tauri_build::AppManifest::new().commands(&["companion_connection", "restart_companion"]),
    ))
    .expect("failed to run the Tauri build script");
}
