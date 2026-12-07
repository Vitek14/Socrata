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
        .manage(backend::Backend::new())
        .setup(|app| {
            let handle = app.handle().clone();

            // The backend is started in the background, so the window opens
            // without waiting for it; the frontend asks how it is doing.
            // In development it is usually already running, and then it is
            // simply used as it is.
            eprintln!("{}", backend::describe(&handle));
            backend::start(&handle);

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            backend_url,
            backend::backend_status,
            backend::backend_restart
        ])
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
