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
//
// New writable installations keep data beside the desktop executable.
// Preserve older per-user databases and avoid transient AppImage mounts.

use std::fs::{self, File, OpenOptions};
use std::io::Write as _;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, ExitStatus, Stdio};
use std::sync::Mutex;
use std::time::Duration;

use serde::Serialize;
use tauri::{AppHandle, Manager};

/// Where the bundled backend lives.
const BUNDLED_BACKEND: &str = "backend";

/// The file the backend's output is written to.
const LOG_FILE: &str = "backend.log";

/// The name of the compiled backend, per platform.
#[cfg(target_os = "windows")]
const SIDECAR_NAME: &str = "socrata-backend.exe";
#[cfg(not(target_os = "windows"))]
const SIDECAR_NAME: &str = "socrata-backend";

/// Leave 8765 free for AnkiConnect, which runs alongside Socrata.
pub const BACKEND_PORT: u16 = 18765;

/// How often the port is checked while the backend starts.
const POLL_INTERVAL: Duration = Duration::from_millis(250);

/// How much of the log is kept for the diagnostics panel.
const LOG_TAIL_BYTES: u64 = 4000;

/// What the app knows about the backend.
#[derive(Clone, Default)]
struct Status {
    ready: bool,
    problem: String,
    data_dir: String,
    log_path: String,
}

/// The backend process, if this app started one.
pub struct Backend {
    child: Mutex<Option<Child>>,
    status: Mutex<Status>,
    /// Set when the app is closing, so the watcher stops looking.
    stopping: std::sync::atomic::AtomicBool,
}

impl Backend {
    pub fn new() -> Self {
        Self {
            child: Mutex::new(None),
            status: Mutex::new(Status::default()),
            stopping: std::sync::atomic::AtomicBool::new(false),
        }
    }

    fn is_stopping(&self) -> bool {
        self.stopping.load(std::sync::atomic::Ordering::Relaxed)
    }

    /// Stop the backend, if it is running.
    pub fn stop(&self) {
        self.stopping
            .store(true, std::sync::atomic::Ordering::Relaxed);

        if let Ok(mut guard) = self.child.lock() {
            if let Some(mut child) = guard.take() {
                // The backend shuts down cleanly on a kill request, but
                // the app is on its way out, so it is not waited for.
                if child.try_wait().ok().flatten().is_none() {
                    let _ = child.kill();
                }
                let _ = child.wait();
            }
        }
    }

    fn snapshot(&self) -> BackendSnapshot {
        let status = self
            .status
            .lock()
            .map(|status| status.clone())
            .unwrap_or_default();

        BackendSnapshot {
            ready: status.ready,
            address: backend_url(),
            problem: status.problem,
            log_tail: tail(&status.log_path, LOG_TAIL_BYTES),
            data_dir: status.data_dir,
            log_path: status.log_path,
        }
    }

    fn update<F: FnOnce(&mut Status)>(&self, change: F) {
        if let Ok(mut status) = self.status.lock() {
            change(&mut status);
        }
    }
}

impl Default for Backend {
    fn default() -> Self {
        Self::new()
    }
}

/// What the frontend is told about the backend.
#[derive(Serialize, Clone)]
pub struct BackendSnapshot {
    /// Whether the port answers.
    pub ready: bool,
    /// The address the frontend should use.
    pub address: String,
    /// Why the backend is not up, if it is not.
    pub problem: String,
    /// Where the backend keeps its database, uploads and models.
    pub data_dir: String,
    /// Where the backend's output was written.
    pub log_path: String,
    /// The last lines of that log.
    pub log_tail: String,
}

/// The address the frontend should use to reach the backend.
pub fn backend_url() -> String {
    format!("http://127.0.0.1:{BACKEND_PORT}")
}

/// An AppImage runs from a transient mount, not the directory the user chose.
fn data_dir(app: &tauri::AppHandle) -> Result<PathBuf, String> {
    let user = app.path().app_local_data_dir().map_err(|e| e.to_string())?;
    let executable = std::env::var_os("APPIMAGE")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute() && p.is_file())
        .or_else(|| std::env::current_exe().ok());
    let portable = executable
        .as_deref()
        .and_then(Path::parent)
        .map(|p| p.join("SocrataData"));
    let configured = std::env::var_os("SOCRATA_DATA_DIR")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute());
    select_data_dir(portable, user, configured)
}

fn select_data_dir(
    portable: Option<PathBuf>,
    user: PathBuf,
    configured: Option<PathBuf>,
) -> Result<PathBuf, String> {
    let writable = |dir: &Path| {
        let mut builder = fs::DirBuilder::new();
        #[cfg(unix)]
        {
            use std::os::unix::fs::DirBuilderExt;
            builder.mode(0o700);
        }
        builder.recursive(true).create(dir)?;
        let probe = dir.join(format!(".write-test-{}", std::process::id()));
        drop(
            OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(&probe)?,
        );
        fs::remove_file(probe)
    };
    let require = |dir: PathBuf| {
        writable(&dir)
            .map_err(|err| format!("Cannot write to {}: {err}", dir.display()))
            .map(|_| dir)
    };
    if let Some(path) = configured {
        return require(path);
    }
    if let Some(dir) = portable {
        // Never silently switch to an empty library on upgrade or permission loss.
        if dir.join("socrata.db").is_file() {
            return require(dir);
        }
        if !user.join("socrata.db").is_file() && writable(&dir).is_ok() {
            return Ok(dir);
        }
    }
    require(user)
}

#[test]
fn portable_and_upgrade_paths() {
    let root = std::env::temp_dir().join(format!("socrata-path-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let local = root.join("SocrataData");
    let old = root.join("profile");
    let select = || select_data_dir(Some(local.clone()), old.clone(), None).unwrap();
    assert_eq!(select(), local);
    fs::remove_dir(&local).unwrap();
    fs::write(&local, "blocked").unwrap();
    assert_eq!(select(), old);
    fs::remove_file(&local).unwrap();
    fs::write(old.join("socrata.db"), "existing").unwrap();
    assert_eq!(select(), old);
    fs::create_dir(&local).unwrap();
    fs::write(local.join("socrata.db"), "portable").unwrap();
    assert_eq!(select(), local);
    fs::remove_dir_all(root).unwrap();
}

/// The folder holding the bundled backend.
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
///
/// Windows names its programs with an extension, so the plain name is not
/// a file there and has to be given one.
fn which(name: &str) -> Option<PathBuf> {
    let paths = std::env::var_os("PATH")?;
    let directories = std::env::split_paths(&paths);

    let mut names = vec![name.to_string()];
    if cfg!(target_os = "windows") && !name.ends_with(".exe") {
        names.push(format!("{name}.exe"));
    }

    for directory in directories {
        for candidate in &names {
            let path = directory.join(candidate);
            if path.is_file() {
                return Some(path);
            }
        }
    }

    None
}

/// Start the backend and wait for it to answer, in the background.
///
/// The window is not held up: the port is watched on its own thread, and
/// the frontend asks for the outcome.
pub fn start(app: &tauri::AppHandle) {
    let backend = app.state::<Backend>();
    backend
        .stopping
        .store(false, std::sync::atomic::Ordering::Relaxed);

    let data = match data_dir(app) {
        Ok(data) => data,
        Err(error) => return fail(&backend, error),
    };

    // The extraction libraries are not placed here: the backend decides
    // where they go, because the user may have chosen another drive for
    // them in the settings.
    let log_path = data.join(LOG_FILE);

    backend.update(|status| {
        status.data_dir = data.display().to_string();
        status.log_path = log_path.display().to_string();
    });

    // Something may already be listening: a backend from an earlier run,
    // or one the user started themselves.  Both are used as they are.
    if port_is_open(BACKEND_PORT) {
        backend.update(|status| {
            status.ready = true;
            status.problem.clear();
        });
        return;
    }

    // A start that is already under way is not started twice.
    {
        let mut guard = backend.child.lock().unwrap();
        if let Some(child) = guard.as_mut() {
            if matches!(child.try_wait(), Ok(None)) {
                return;
            }
            guard.take();
        }
    }

    if let Err(error) = fs::create_dir_all(&data) {
        fail(
            &backend,
            format!(
                "The folder for the backend's data could not be made: {} \
                 ({error})",
                data.display()
            ),
        );
        return;
    }

    let Some(directory) = bundled_dir(app) else {
        fail(
            &backend,
            format!(
                "The backend was not bundled with this build. Point Socrata \
                 at a running backend in Settings, or set the address to \
                 {}.",
                backend_url()
            ),
        );
        return;
    };

    let mut command = if let Some(binary) = sidecar_binary(app) {
        // PyInstaller looks for its libraries next to the executable, so
        // that is where the program runs from.  That folder is only read,
        // never written.
        let mut command = Command::new(&binary);
        if let Some(parent) = binary.parent() {
            command.current_dir(parent);
        }
        command
    } else {
        let Some(python) = find_python() else {
            fail(
                &backend,
                format!(
                    "No compiled backend and no Python with the backend's \
                     dependencies were found. Point Socrata at a running \
                     backend in Settings, or set the address to {}.",
                    backend_url()
                ),
            );
            return;
        };

        let mut command = Command::new(python);
        command.current_dir(&directory);
        command.arg("run.py");
        command
    };

    // The backend says why it stopped through its output, and the app has
    // no console to show it in, so it goes to a file.
    let (stdout, stderr) = match open_log(&log_path) {
        Some(mut file) => {
            let _ = writeln!(
                file,
                "--- Socrata backend: {} ---\n--- starting from {} ---\n--- data: {} ---",
                describe(app),
                directory.display(),
                data.display()
            );
            match file.try_clone() {
                Ok(clone) => (Stdio::from(file), Stdio::from(clone)),
                Err(_) => (Stdio::null(), Stdio::null()),
            }
        }
        None => (Stdio::null(), Stdio::null()),
    };

    // Set caches before importing any model library: some resolve paths at import time.
    if data.ends_with("SocrataData") {
        for (key, folder) in [
            ("HF_HOME", "huggingface"),
            ("TORCH_HOME", "torch"),
            ("SOCRATA_MODEL_DIR", ""),
            ("XDG_CACHE_HOME", "cache"),
        ] {
            if std::env::var_os(key).is_none() {
                command.env(key, data.join("models").join(folder));
            }
        }
    }
    command
        .env("SOCRATA_PORT", BACKEND_PORT.to_string())
        .env("SOCRATA_HOST", "127.0.0.1")
        // Web pages on unrelated origins must not read the library or send
        // JSON requests to AnkiConnect through the desktop backend.
        .env(
            "CORS_ORIGINS",
            "tauri://localhost,http://tauri.localhost,https://tauri.localhost,http://localhost:5173",
        )
        .env("SOCRATA_DATA_DIR", &data)
        .env("PYTHONUNBUFFERED", "1")
        .stdout(stdout)
        .stderr(stderr);

    match command.spawn() {
        Ok(child) => {
            *backend.child.lock().unwrap() = Some(child);
            backend.update(|status| {
                status.ready = false;
                status.problem.clear();
            });

            let handle = app.clone();
            std::thread::spawn(move || watch(handle));
        }
        Err(error) => fail(
            &backend,
            format!("The backend could not be started: {error}"),
        ),
    }
}

/// Watch the port until the backend answers or stops.
///
/// There is no deadline on purpose: a one-file build unpacks a few hundred
/// megabytes before it binds the port, and how long that takes depends on
/// the disk.  The backend either answers or ends, and the wait in between
/// is reported to the frontend, which decides when to stop waiting.
fn watch(app: AppHandle) {
    loop {
        if app.state::<Backend>().is_stopping() {
            return;
        }

        if port_is_open(BACKEND_PORT) {
            app.state::<Backend>().update(|status| {
                status.ready = true;
                status.problem.clear();
            });
            return;
        }

        if let Some(status) = finished(&app) {
            // Give the last of the output a moment to reach the file,
            // because that output is what explains the failure.
            std::thread::sleep(Duration::from_millis(400));
            let reason = describe_exit(status);
            reap(&app);
            fail(&app.state::<Backend>(), reason);
            return;
        }

        std::thread::sleep(POLL_INTERVAL);
    }
}

/// How the backend ended, if it has.
fn finished(app: &AppHandle) -> Option<ExitStatus> {
    let backend = app.state::<Backend>();
    let mut guard = backend.child.lock().ok()?;
    let child = guard.as_mut()?;

    match child.try_wait() {
        Ok(Some(status)) => Some(status),
        _ => None,
    }
}

/// Drop the child that has already ended, so a retry starts a new one.
fn reap(app: &AppHandle) {
    let backend = app.state::<Backend>();
    if let Ok(mut guard) = backend.child.lock() {
        if let Some(mut child) = guard.take() {
            let _ = child.try_wait();
        }
    };
}

fn describe_exit(status: ExitStatus) -> String {
    match status.code() {
        Some(code) => format!(
            "The backend stopped as soon as it started (exit code {code}). \
             Its last words are in the log below — a missing or unwritable \
             folder is the usual cause."
        ),
        None => "The backend was ended by the system as soon as it started.".to_string(),
    }
}

/// Record a failure, and say so on stderr for anyone running from a console.
fn fail(backend: &Backend, problem: String) {
    eprintln!("{problem}");
    backend.update(|status| {
        status.ready = false;
        status.problem = problem;
    });
}

fn open_log(path: &Path) -> Option<File> {
    OpenOptions::new()
        .create(true)
        .write(true)
        .truncate(true)
        .open(path)
        .ok()
}

/// The end of a file, as text.
fn tail(path: &str, bytes: u64) -> String {
    if path.is_empty() {
        return String::new();
    }

    let Ok(file) = File::open(path) else {
        return String::new();
    };

    let length = file.metadata().map(|meta| meta.len()).unwrap_or(0);
    let mut reader = std::io::BufReader::new(file);
    let mut buffer = Vec::new();

    if length > bytes {
        use std::io::Seek as _;
        let mut file = reader.into_inner();
        if file.seek(std::io::SeekFrom::Start(length - bytes)).is_err() {
            return String::new();
        }
        reader = std::io::BufReader::new(file);
    }

    use std::io::Read as _;
    if reader.read_to_end(&mut buffer).is_err() {
        return String::new();
    }

    String::from_utf8_lossy(&buffer).to_string()
}

/// Whether something is listening on the port.
pub fn port_is_open(port: u16) -> bool {
    std::net::TcpStream::connect_timeout(
        &format!("127.0.0.1:{port}").parse().expect("valid address"),
        Duration::from_millis(400),
    )
    .is_ok()
}

/// What was found, for the log.
pub fn describe(app: &tauri::AppHandle) -> String {
    match sidecar_binary(app) {
        Some(path) => format!("the backend binary at {}", path.display()),
        None => match bundled_dir(app) {
            Some(directory) => format!("the backend source at {}", directory.display()),
            None => "no bundled backend".to_string(),
        },
    }
}

/// The state of the backend, for the settings screen.
#[tauri::command]
pub fn backend_status(backend: tauri::State<Backend>) -> BackendSnapshot {
    backend.snapshot()
}

/// Start the backend again after a failure.
#[tauri::command]
pub fn backend_restart(app: AppHandle, backend: tauri::State<Backend>) -> BackendSnapshot {
    backend.update(|status| {
        status.ready = false;
        status.problem.clear();
    });

    let handle = app.clone();
    std::thread::spawn(move || start(&handle));

    backend.snapshot()
}
