// Finding and starting the backend.
//
// The backend is a Python application, so the desktop shell has to run it
// with a Python that can import its dependencies.  The interpreters on the
// PATH are tried in turn; the first one that can import the backend's
// requirements wins.
//
// The backend source is bundled as a resource, so a user who installed
// Socrata's Python dependencies gets a working app without a separate
// install.

use std::path::PathBuf;
use std::process::{Child, Command, Stdio};

use tauri::Manager;

/// Where the bundled backend source lives.
const BUNDLED_BACKEND: &str = "backend";

/// The port the backend listens on.
pub const BACKEND_PORT: u16 = 8765;

/// The backend process, if this app started one.
pub struct Backend {
    child: std::sync::Mutex<Option<Child>>,
}

impl Backend {
    pub fn new() -> Self {
        Self {
            child: std::sync::Mutex::new(None),
        }
    }

    /// Stop the backend, if it is running.
    pub fn stop(&self) {
        if let Ok(mut guard) = self.child.lock() {
            if let Some(mut child) = guard.take() {
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    }
}

/// The address the frontend should use to reach the backend.
pub fn backend_url() -> String {
    format!("http://127.0.0.1:{BACKEND_PORT}")
}

/// The folder holding the backend source.
fn bundled_dir(app: &tauri::AppHandle) -> Option<PathBuf> {
    app.path()
        .resolve(BUNDLED_BACKEND, tauri::path::BaseDirectory::Resource)
        .ok()
        .filter(|path| path.is_dir())
}

/// A Python that can import the backend's dependencies.
///
/// On Windows the Microsoft Store leaves a `python.exe` on the PATH that
/// opens the store instead of running Python, so the interpreter has to be
/// asked whether it works.
fn find_python() -> Option<PathBuf> {
    for name in ["python", "python3", "py"] {
        let Some(path) = which(name) else {
            continue;
        };

        // `py` needs the version flag; the others must not have it.
        let probe = if name == "py" {
            vec!["-3", "-c", "import fastapi, uvicorn"]
        } else {
            vec!["-c", "import fastapi, uvicorn"]
        };

        if Command::new(&path)
            .args(&probe)
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .map(|status| status.success())
            .unwrap_or(false)
        {
            return Some(path);
        }
    }

    None
}

/// Look for a program on the PATH.
fn which(name: &str) -> Option<PathBuf> {
    let paths = std::env::var_os("PATH")?;
    std::env::split_paths(&paths)
        .map(|directory| directory.join(name))
        .find(|path| path.is_file())
}

/// Start the backend and wait for it to answer.
pub fn start(app: &tauri::AppHandle) {
    let Some(directory) = bundled_dir(app) else {
        eprintln!(
            "the backend folder was not bundled; point Socrata at a running \
             backend in Settings"
        );
        return;
    };

    let Some(python) = find_python() else {
        eprintln!(
            "no Python with the backend's dependencies was found; install \
             them with `pip install -r requirements.txt`, or point Socrata \
             at a running backend in Settings"
        );
        return;
    };

    let mut command = Command::new(&python);
    command
        .current_dir(&directory)
        .env("SOCRATA_PORT", BACKEND_PORT.to_string())
        .env("SOCRATA_HOST", "127.0.0.1")
        .env("PYTHONUNBUFFERED", "1")
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .arg("run.py");

    match command.spawn() {
        Ok(child) => {
            *app.state::<Backend>().child.lock().unwrap() = Some(child);
            if !wait_for_port(BACKEND_PORT) {
                eprintln!(
                    "the backend did not answer on port {BACKEND_PORT}; start \
                     it separately and point Socrata at it in Settings"
                );
            }
        }
        Err(error) => eprintln!("the backend could not be started: {error}"),
    }
}

/// Whether something is listening on the port.
pub fn port_is_open(port: u16) -> bool {
    std::net::TcpStream::connect_timeout(
        &format!("127.0.0.1:{port}").parse().expect("valid address"),
        std::time::Duration::from_millis(400),
    )
    .is_ok()
}

/// Wait for the backend to bind its port.
fn wait_for_port(port: u16) -> bool {
    for _ in 0..75 {
        if port_is_open(port) {
            return true;
        }
        std::thread::sleep(std::time::Duration::from_millis(200));
    }
    false
}

/// The path of a file inside the bundle, for diagnostics.
pub fn describe(app: &tauri::AppHandle) -> String {
    match bundled_dir(app) {
        Some(directory) => format!("backend at {}", directory.display()),
        None => "no bundled backend".to_string(),
    }
}
