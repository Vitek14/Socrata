// Socrata desktop application.
//
// The React frontend is the same one the web build uses; this shell starts
// the backend as a sidecar process and tells the frontend where to reach it.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::TcpStream;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::Duration;

use tauri::{Manager, State};

/// The backend process, if this app started one.
struct Backend {
    child: Mutex<Option<Child>>,
}

/// The port the backend listens on.
const BACKEND_PORT: u16 = 8765;

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .setup(|app| {
            let handle = app.handle().clone();

            // In development the backend is usually already running, so the
            // sidecar is only started when nothing answers on the port.
            if !backend_is_running(BACKEND_PORT) {
                start_backend(&handle);
            }

            Ok(())
        })
        .manage(Backend {
            child: Mutex::new(None),
        })
        .invoke_handler(tauri::generate_handler![backend_url])
        .run(tauri::generate_context!())
        .expect("error while running the Socrata application");
}

/// Whether something is already listening on the port.
fn backend_is_running(port: u16) -> bool {
    TcpStream::connect_timeout(
        &format!("127.0.0.1:{port}").parse().expect("valid address"),
        Duration::from_millis(400),
    )
    .is_ok()
}

/// Start the backend sidecar and wait for it to answer.
fn start_backend(handle: &tauri::AppHandle) {
    let executable = handle
        .path()
        .resolve("socrata-backend", tauri::path::BaseDirectory::Resource)
        .or_else(|_| {
            // In development the binary sits next to the frontend.
            std::env::current_exe().map(|path| {
                path.parent()
                    .unwrap_or_else(|| std::path::Path::new("."))
                    .join("socrata-backend")
            })
        });

    let Ok(executable) = executable else {
        eprintln!("the backend path could not be resolved");
        return;
    };

    if !executable.exists() {
        eprintln!(
            "the backend was not found at {}; start it separately",
            executable.display()
        );
        return;
    }

    let child = Command::new(&executable)
        .env("SOCRATA_PORT", BACKEND_PORT.to_string())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn();

    match child {
        Ok(child) => {
            *handle.state::<Backend>().child.lock().unwrap() = Some(child);
            // Give it a moment to bind the port.
            for _ in 0..50 {
                if backend_is_running(BACKEND_PORT) {
                    break;
                }
                std::thread::sleep(Duration::from_millis(200));
            }
        }
        Err(error) => eprintln!("the backend could not be started: {error}"),
    }
}

/// The address the frontend should use to reach the backend.
#[tauri::command]
fn backend_url() -> String {
    format!("http://127.0.0.1:{BACKEND_PORT}")
}
