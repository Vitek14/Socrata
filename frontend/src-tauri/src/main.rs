// Socrata desktop application.
//
// The React frontend is the same one the web build uses; this shell starts
// the backend and points the frontend at it.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend;

use tauri::{Manager, RunEvent};

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .setup(|app| {
            let handle = app.handle().clone();

            // In development the backend is usually already running, so it is
            // only started when nothing answers on the port.
            if !backend::port_is_open(backend::BACKEND_PORT) {
                eprintln!("{}", backend::describe(&handle));
                backend::start(&handle);
            }

            Ok(())
        })
        .manage(backend::Backend::new())
        .invoke_handler(tauri::generate_handler![backend_url])
        .build(tauri::generate_context!())
        .expect("error while building the Socrata application")
        .run(|app, event| {
            // The backend is a child process, so it has to be stopped with
            // the app.
            if let RunEvent::Exit = event {
                app.state::<backend::Backend>().stop();
            }
        });
}

/// The address the frontend should use to reach the backend.
#[tauri::command]
fn backend_url() -> String {
    backend::backend_url()
}
