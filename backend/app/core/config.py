"""Application settings, loaded from environment variables / .env."""

from functools import lru_cache
import os
from pathlib import Path
import sys

from pydantic_settings import BaseSettings, SettingsConfigDict

#: The version of the API this backend speaks.  Bumped when a route the
#: frontend relies on appears or changes, so an old backend that was not
#: rebuilt can say so instead of answering "Not Found".
API_VERSION = 5

BACKEND_DIR = Path(__file__).resolve().parents[2]


def _trust_the_network() -> None:
    """Point HTTPS at the certificate bundle that ships with the app.

    A frozen build carries its own OpenSSL, whose compiled-in CA directory
    is the one from the machine it was compiled on.  Where that directory
    does not exist — which is most user machines — every HTTPS request
    fails to verify, and a download reads as "that package does not
    exist".  Naming the bundle explicitly settles it for urllib, requests,
    httpx and huggingface_hub at once.

    An environment variable that is already set is left alone: someone
    behind a corporate proxy knows better than certifi does.
    """
    try:
        import certifi
    except Exception:
        return

    try:
        bundle = certifi.where()
    except Exception:
        return

    for name in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
        os.environ.setdefault(name, bundle)


_trust_the_network()

# A frozen build unpacks into a temporary folder that is wiped when it
# exits, and it usually starts from a folder it cannot write to: an
# AppImage mounts itself read-only, and the Windows installer puts the app
# in Program Files.  The data therefore has to be resolved to somewhere
# writable before anything touches the disk.
FROZEN = getattr(sys, "frozen", False)

#: The folder used under the per-user data folder.  It is the app's
#: identifier, which is what the desktop shell resolves its own data folder
#: from, so a backend started by hand and one started by the app share their
#: database instead of keeping two.
APP_FOLDER = "app.socrata.study"


def _user_data_home() -> Path:
    """The per-user folder the app is allowed to write to.

    Each platform puts it where that platform expects an application to
    keep its data, so a roaming profile, a backup or an uninstaller finds
    it.
    """
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA", "").strip() or os.environ.get(
            "APPDATA", ""
        ).strip()
        if base:
            return Path(base) / APP_FOLDER
        return Path.home() / "AppData" / "Local" / APP_FOLDER

    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_FOLDER

    base = os.environ.get("XDG_DATA_HOME", "").strip()
    if base:
        return Path(base) / APP_FOLDER
    return Path.home() / ".local" / "share" / APP_FOLDER


def _is_writable(directory: Path) -> bool:
    """Whether a folder can be created, written to, and cleaned up.

    A read-only mount fails on the create; Program Files fails on the
    write when the user is not an administrator.  Both have to be tried,
    because the error does not always come from the same call.
    """
    probe = directory / f".socrata-probe-{os.getpid()}"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe.write_text("", encoding="utf-8")
        return True
    except OSError:
        return False
    finally:
        try:
            probe.unlink()
        except OSError:
            pass


def data_dir() -> Path:
    """Where the app keeps its data.

    A development run keeps everything in ``backend/``.  A frozen build
    keeps it beside the executable when that folder is writable — a
    portable copy unpacked into a home folder, for instance — and in the
    per-user data folder otherwise.
    """
    configured = os.environ.get("SOCRATA_DATA_DIR", "").strip()
    if configured:
        return Path(configured).expanduser()

    if not FROZEN:
        return BACKEND_DIR

    beside = Path(sys.executable).resolve().parent
    if _is_writable(beside):
        return beside

    return _user_data_home()


def _database_url() -> str:
    """The database address to use when the environment names none.

    A frozen build cannot rely on a relative path: the working directory
    is the read-only place the app was started from.  A desktop run has a
    data folder even when the backend came from the source, so the database
    follows it there; running the backend on its own keeps it in
    ``backend/``.
    """
    if not FROZEN and not os.environ.get("SOCRATA_DATA_DIR", "").strip():
        return "sqlite:///./socrata.db"
    return f"sqlite:///{(data_dir() / 'socrata.db').as_posix()}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR / ".env", BACKEND_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Socrata"
    debug: bool = False

    # --- Database -------------------------------------------------------
    # PostgreSQL in Docker Compose; SQLite works for local development.
    database_url: str = _database_url()

    # --- Storage --------------------------------------------------------
    storage_dir: Path = data_dir() / "storage"
    media_dirname: str = "media"

    # --- LLM (OpenAI-compatible) ---------------------------------------
    # The llama.cpp router's default port.  Point this at whatever your
    # provider exposes.
    llm_base_url: str = "http://localhost:9931/v1"
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout: float = 300.0
    llm_max_tokens: int = 2000
    llm_temperature: float = 0.7

    # --- Backend URL (for a future Tauri build) -------------------------
    # The address the frontend uses to reach this backend.  A desktop build
    # can point it at 127.0.0.1 instead of a Docker hostname.
    backend_public_url: str = "http://localhost:8000"

    # --- Document extraction --------------------------------------------
    # Which extractor parses an uploaded PDF: docling, mineru or pymupdf.
    extractor: str = "docling"
    # Where the extractor's model weights live.  Empty means the library's
    # own cache.
    extractor_model_path: str = ""
    extractor_device: str = "auto"
    # MinerU lives in its own virtual environment.  Point this at the
    # python.exe of that environment, or leave it empty to look for it on
    # the PATH.
    mineru_python: str = ""
    mineru_tier: str = "flash"
    #: Read formulas with docling's formula model (they arrive as LaTeX).
    extractor_formula_enrichment: bool = False

    # Optional OpenRouter attribution headers
    openrouter_site_url: str = ""
    openrouter_site_name: str = ""

    # --- Socratic dialogue ---------------------------------------------
    socratic_max_turns: int = 6
    #: The language the questions are asked in.  "auto" follows the
    #: document; anything else is what the user chose.
    socratic_language: str = "auto"
    socratic_min_turns: int = 2
    # Characters of chapter text sent to the LLM for the dialogue.
    socratic_context_chars: int = 4200

    # --- CORS -----------------------------------------------------------
    cors_origins: str = "*"

    # --- Server ---------------------------------------------------------
    # The port the API listens on.  The desktop shell sets it when it
    # starts the backend as a sidecar.
    server_port: int = 8000
    server_host: str = "127.0.0.1"

    @property
    def upload_dir(self) -> Path:
        return self.storage_dir / "uploads"

    @property
    def media_root(self) -> Path:
        return self.storage_dir / self.media_dirname

    @property
    def media_base_url(self) -> str:
        return f"/{self.media_dirname}"

    @property
    def cors_origin_list(self) -> list[str]:
        if self.cors_origins.strip() == "*":
            return ["*"]
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    settings = Settings()

    # Failing here has to say what to do about it, because the desktop app
    # shows this message and nothing else.
    try:
        for directory in (
            settings.storage_dir,
            settings.upload_dir,
            settings.media_root,
        ):
            directory.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise RuntimeError(
            f"Socrata cannot write its data to {settings.storage_dir}: {error}. "
            "Point SOCRATA_DATA_DIR at a folder that can be written to."
        ) from error

    return settings


settings = get_settings()
