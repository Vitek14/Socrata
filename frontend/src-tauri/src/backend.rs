// Finding and starting the backend.
//
// The backend is shipped in one of two forms:
//
// 1. A compiled binary, built with PyInstaller.  This is what the
//    installer carries, and it needs nothing from the system.
// 2. The Python source, for a development build.
//
// If neither is there, the user is told to point Socrata at a backend they
// started themselves.

use std::path::PathBuf;
use std::process::{Child, Command, Stdio};

use tauri::Manager;

/// Where the bundled backend lives.
const BUNDLED_BACKEND: &str = "backend";

/// The name of the compiled backend, per platform.
#[cfg(target_os = "windows")]
const SIDECAR_NAME: &str = "socrata-backend.exe";
#[cfg(not(target_os = "windows"))]
const SIDECAR_NAME: &str = "socrata-backend";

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

/// The folder holding the backend.
fn bundled_dir(app: &tauri::AppHandle) -> Option<PathBuf> {
    app.path()
        .resolve(BUNDLED_BACKEND, tauri::path::BaseDirectory::Resource)
        .ok()
        .filter(|path| path.is_dir())
}

/// The compiled backend, if it was bundled.
///
/// The backend is built in two shapes.  The one-folder build puts the
/// executable inside a folder of its own, next to its libraries; the
/// one-file build is a single executable.  Both are looked for.
fn sidecar_binary(app: &tauri::AppHandle) -> Option<PathBuf> {
    let directory = bundled_dir(app)?;

    for candidate in [
        directory.join(SIDECAR_NAME),
        directory.join("socrata-backend").join(SIDECAR_NAME),
    ] {
        if candidate.is_file() {
            return Some(candidate);
        }
    }

    None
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

    // The extraction libraries are installed here, next to the app, so
    // nothing lands on the C: drive.
    let library_dir = directory.join("runtime");

    let mut command = if let Some(binary) = sidecar_binary(app) {
        // PyInstaller looks for its libraries next to the executable, so
        // that is where the program runs from.
        let mut command = Command::new(&binary);
        if let Some(parent) = binary.parent() {
            command.current_dir(parent);
        }
        command
    } else {
        let Some(python) = find_python() else {
            eprintln!(
                "no backend and no Python with the backend's dependencies were \
                 found; point Socrata at a running backend in Settings"
            );
            return;
        };

        let mut command = Command::new(python);
        command.current_dir(&directory);
        command.arg("run.py");
        command
    };

    command
        .env("SOCRATA_PORT", BACKEND_PORT.to_string())
        .env("SOCRATA_HOST", "127.0.0.1")
        .env("SOCRATA_LIBRARY_DIR", &library_dir)
        .env("PYTHONUNBUFFERED", "1")
        .stdout(Stdio::null())
        .stderr(Stdio::null());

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

/// What was found, for diagnostics.
pub fn describe(app: &tauri::AppHandle) -> String {
    match sidecar_binary(app) {
        Some(path) => format!("the backend binary at {}", path.display()),
        None => match bundled_dir(app) {
            Some(directory) => format!("the backend source at {}", directory.display()),
            None => "no bundled backend".to_string(),
        },
    }
}
