"""Application settings, loaded from environment variables / .env."""

from functools import lru_cache
import os
from pathlib import Path
import sys

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]

# A frozen build unpacks into a temporary folder that is wiped when it
# exits, so the data has to live somewhere else.
FROZEN = getattr(sys, "frozen", False)


def _data_dir() -> Path:
    """Where the data is kept."""
    if not FROZEN:
        return BACKEND_DIR

    configured = os.environ.get("SOCRATA_DATA_DIR", "").strip()
    if configured:
        return Path(configured)

    # Next to the executable, which is where the desktop app puts it.
    return Path(sys.executable).resolve().parent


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
    database_url: str = "sqlite:///./socrata.db"

    # --- Storage --------------------------------------------------------
    storage_dir: Path = _data_dir() / "storage"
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
    # Which extractor parses an uploaded PDF: "docling" or "mineru".
    extractor: str = "docling"
    # Where the extractor's model weights live.  Empty means the library's
    # own cache.
    extractor_model_path: str = ""
    extractor_device: str = "auto"
    # MinerU lives in its own virtual environment.  Point this at the
    # python.exe of that environment, or leave it empty to look for it on
    # the PATH.
    mineru_python: str = ""
    mineru_tier: str = "standard"

    # Optional OpenRouter attribution headers
    openrouter_site_url: str = ""
    openrouter_site_name: str = ""

    # --- Socratic dialogue ---------------------------------------------
    socratic_max_turns: int = 6
    socratic_min_turns: int = 2
    # Characters of chapter text sent to the LLM for the dialogue.
    socratic_context_chars: int = 12000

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
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.media_root.mkdir(parents=True, exist_ok=True)
    return settings


settings = get_settings()
