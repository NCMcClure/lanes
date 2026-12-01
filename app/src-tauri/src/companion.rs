//! Runs `lanes-companion serve-ui` as a helper program and keeps it running.
//!
//! The companion prints one line of JSON on standard output, `{"port": n, "token": "..."}`, and
//! then serves its local API on 127.0.0.1 until it is stopped, or until its standard input (a pipe
//! this app holds open) closes, which is how it learns the app is gone. This
//! module starts it, reads that line, hands it to the page through `companion_connection`,
//! restarts it with a growing pause if it dies, and stops it when the app quits.
//!
//! Where the program is looked for, in order:
//! 1. `LANES_COMPANION_BIN`, a full path, for development or an unusual install.
//! 2. Next to this app's own executable: where Tauri puts `bundle.externalBin`
//!    (`binaries/lanes-companion-<target triple>` in the source tree, `lanes-companion` once bundled).
//! 3. `lanes-companion` on the PATH, such as after `pip install ./companion`.

use std::io::{BufRead, BufReader, Read, Write};
use std::net::TcpStream;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::mpsc;
use std::sync::{Arc, Condvar, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter};

/// Told to the page whenever the connection changes, so it can reconnect at once.
pub const CHANGED_EVENT: &str = "companion-changed";

/// Pauses between restarts; the last one repeats. A run longer than a minute starts over.
const BACKOFF: &[u64] = &[1, 2, 5, 10, 30, 60];
const FIRST_LINE_WAIT: Duration = Duration::from_secs(30);

#[derive(Clone, Serialize)]
#[serde(tag = "state", rename_all = "lowercase")]
pub enum Connection {
    Starting,
    Ready { port: u16, token: String },
    Failed { message: String },
}

#[derive(Deserialize)]
struct FirstLine {
    port: u16,
    token: String,
}

struct Inner {
    connection: Connection,
    child: Option<Child>,
    /// The port the last run listened on, asked for again on a restart so the page keeps its address.
    port: Option<u16>,
    quitting: bool,
    retry_now: bool,
}

#[derive(Clone)]
pub struct Companion {
    inner: Arc<(Mutex<Inner>, Condvar)>,
}

impl Companion {
    pub fn new() -> Self {
        let inner = Inner { connection: Connection::Starting, child: None, port: None, quitting: false, retry_now: false };
        Companion { inner: Arc::new((Mutex::new(inner), Condvar::new())) }
    }

    pub fn connection(&self) -> Connection {
        self.inner.0.lock().unwrap().connection.clone()
    }

    /// Stop the running companion (if any) and start again without waiting out the pause.
    pub fn restart(&self) {
        let (lock, wake) = &*self.inner;
        let mut inner = lock.lock().unwrap();
        inner.retry_now = true;
        if let Some(child) = inner.child.as_mut() {
            stop(child);
        }
        wake.notify_all();
    }

    /// Stop the companion for good; called as the app exits.
    pub fn shutdown(&self) {
        let (lock, wake) = &*self.inner;
        let mut inner = lock.lock().unwrap();
        inner.quitting = true;
        if let Some(mut child) = inner.child.take() {
            stop(&mut child);
        }
        wake.notify_all();
    }

    /// Start the supervising thread.
    pub fn start(&self, app: AppHandle) {
        let this = self.clone();
        thread::spawn(move || this.supervise(app));
    }

    fn set(&self, app: &AppHandle, connection: Connection) {
        self.inner.0.lock().unwrap().connection = connection;
        let _ = app.emit(CHANGED_EVENT, ());
    }

    fn supervise(&self, app: AppHandle) {
        let mut attempt = 0usize;
        loop {
            if self.inner.0.lock().unwrap().quitting {
                return;
            }
            let started = Instant::now();
            let port = self.inner.0.lock().unwrap().port;
            match self.run_once(&app, port) {
                Ok(()) => {}
                Err(Problem::NotFound) => {
                    self.set(&app, Connection::Failed {
                        message: "The Lanes helper program is missing from this computer. Reinstall Lanes to put it back."
                            .into(),
                    });
                }
                Err(Problem::Stopped) => {}
            }
            if started.elapsed() > Duration::from_secs(60) {
                attempt = 0;
            }
            let pause = Duration::from_secs(BACKOFF[attempt.min(BACKOFF.len() - 1)]);
            attempt += 1;

            let (lock, wake) = &*self.inner;
            let mut inner = lock.lock().unwrap();
            if inner.quitting {
                return;
            }
            if !matches!(inner.connection, Connection::Failed { .. }) {
                inner.connection = Connection::Failed {
                    message: format!(
                        "The Lanes helper stopped. It will start again in {} second{}.",
                        pause.as_secs(),
                        if pause.as_secs() == 1 { "" } else { "s" }
                    ),
                };
                let _ = app.emit(CHANGED_EVENT, ());
            }
            if !inner.retry_now {
                inner = wake.wait_timeout_while(inner, pause, |i| !i.quitting && !i.retry_now).unwrap().0;
            }
            if inner.retry_now {
                inner.retry_now = false;
                attempt = 0;
            }
            if inner.quitting {
                return;
            }
            inner.connection = Connection::Starting;
            drop(inner);
            let _ = app.emit(CHANGED_EVENT, ());
        }
    }

    /// One run of the companion: start it, wait for its first line, then wait for it to end.
    fn run_once(&self, app: &AppHandle, port: Option<u16>) -> Result<(), Problem> {
        let mut child = spawn(port)?;
        let stdout = child.stdout.take().expect("stdout is piped");
        let stderr = child.stderr.take().expect("stderr is piped");

        // Its log goes to standard error; it must be read, or the pipe fills and the companion stalls.
        thread::spawn(move || {
            for line in BufReader::new(stderr).lines().map_while(Result::ok) {
                eprintln!("[companion] {line}");
            }
        });
        let (tx, rx) = mpsc::channel();
        thread::spawn(move || {
            let mut reader = BufReader::new(stdout);
            let mut first = String::new();
            let _ = tx.send(reader.read_line(&mut first).ok().map(|_| first));
            let _ = std::io::copy(&mut reader, &mut std::io::sink());
        });

        {
            let mut inner = self.inner.0.lock().unwrap();
            if inner.quitting {
                stop(&mut child);
                return Ok(());
            }
            inner.child = Some(child);
        }

        let first = rx.recv_timeout(FIRST_LINE_WAIT).ok().flatten();
        match first.as_deref().map(str::trim).and_then(|l| serde_json::from_str::<FirstLine>(l).ok()) {
            Some(line) => {
                self.inner.0.lock().unwrap().port = Some(line.port);
                self.set(app, Connection::Ready { port: line.port, token: line.token });
            }
            None => {
                eprintln!("[companion] did not print its address; stopping it");
                let mut inner = self.inner.0.lock().unwrap();
                // The port it was asked for may be taken now; let it choose a free one next time.
                inner.port = None;
                if let Some(child) = inner.child.as_mut() {
                    stop(child);
                }
            }
        }

        // Wait for it to end, a little at a time, so `shutdown` and `restart` can reach the child.
        loop {
            {
                let mut inner = self.inner.0.lock().unwrap();
                match inner.child.as_mut().map(|c| c.try_wait()) {
                    None => return Ok(()), // taken by shutdown
                    Some(Ok(Some(status))) => {
                        eprintln!("[companion] exited ({status})");
                        inner.child = None;
                        return Err(Problem::Stopped);
                    }
                    Some(Ok(None)) => {}
                    Some(Err(_)) => {
                        inner.child = None;
                        return Err(Problem::Stopped);
                    }
                }
            }
            thread::sleep(Duration::from_millis(500));
        }
    }
}

enum Problem {
    NotFound,
    Stopped,
}

fn candidates() -> Vec<PathBuf> {
    let name = if cfg!(windows) { "lanes-companion.exe" } else { "lanes-companion" };
    let mut out = Vec::new();
    if let Some(path) = std::env::var_os("LANES_COMPANION_BIN").filter(|p| !p.is_empty()) {
        out.push(PathBuf::from(path));
    }
    if let Some(dir) = std::env::current_exe().ok().and_then(|exe| exe.parent().map(PathBuf::from)) {
        out.push(dir.join(name));
    }
    out.push(PathBuf::from(name)); // found on the PATH
    out
}

fn spawn(port: Option<u16>) -> Result<Child, Problem> {
    for program in candidates() {
        if program.is_absolute() && !program.is_file() {
            continue;
        }
        let mut command = Command::new(&program);
        command
            .args(["serve-ui", "--port", &port.unwrap_or(0).to_string()])
            // Held open for as long as the child lives (it stays in `Child::stdin`). The companion
            // stops by itself when this pipe closes, which is what happens if the app is killed
            // outright on any system. A null stdin would read as closed and stop it at once.
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        // A development build loads its page from the Vite server, an origin the companion only
        // accepts with this set.
        #[cfg(debug_assertions)]
        command.env("LANES_COMPANION_DEV", "1");
        // If this app is killed outright (no chance to run `shutdown`), Linux sends the companion
        // SIGTERM too, so it isn't left syncing on its own. The signal follows the thread that
        // started it: the supervising thread, which lives as long as the app.
        #[cfg(target_os = "linux")]
        {
            use std::os::unix::process::CommandExt;
            // SAFETY: prctl is async-signal-safe and touches only the child being set up.
            unsafe {
                command.pre_exec(|| {
                    libc::prctl(libc::PR_SET_PDEATHSIG, libc::SIGTERM);
                    Ok(())
                });
            }
        }
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x0800_0000; // no console window for the helper
            command.creation_flags(CREATE_NO_WINDOW);
        }
        match command.spawn() {
            Ok(child) => {
                eprintln!("[companion] started {}", program.display());
                return Ok(child);
            }
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => continue,
            Err(e) => {
                eprintln!("[companion] could not start {}: {e}", program.display());
                continue;
            }
        }
    }
    Err(Problem::NotFound)
}

/// Ask the companion to stop, then make sure it has. On Unix it gets SIGTERM first, which a
/// PyInstaller build passes on to the Python process inside it; SIGKILL could leave that behind.
fn stop(child: &mut Child) {
    #[cfg(unix)]
    {
        if let Ok(pid) = i32::try_from(child.id()) {
            // SAFETY: sending a signal to a process this app started and has not yet reaped.
            unsafe {
                libc::kill(pid, libc::SIGTERM);
            }
            let deadline = Instant::now() + Duration::from_secs(3);
            while Instant::now() < deadline {
                if matches!(child.try_wait(), Ok(Some(_))) {
                    return;
                }
                thread::sleep(Duration::from_millis(100));
            }
        }
    }
    let _ = child.kill();
    let _ = child.wait();
}

/// POST /v1/sync to the companion and return the HTTP status, for the tray's "Sync now".
/// A few lines of HTTP over a socket, so the shell needs no HTTP library.
pub fn sync_now(port: u16, token: &str) -> std::io::Result<u16> {
    let mut stream = TcpStream::connect(("127.0.0.1", port))?;
    stream.set_read_timeout(Some(Duration::from_secs(900)))?;
    write!(
        stream,
        "POST /v1/sync HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAuthorization: Bearer {token}\r\n\
         Content-Type: application/json\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{{}}"
    )?;
    let mut reply = String::new();
    stream.read_to_string(&mut reply)?;
    reply
        .split_whitespace()
        .nth(1)
        .and_then(|code| code.parse().ok())
        .ok_or_else(|| std::io::Error::new(std::io::ErrorKind::InvalidData, "no status line"))
}
