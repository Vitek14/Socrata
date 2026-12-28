"""Manage a separate MinerU runtime without touching the backend's Python."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from app.core.config import settings
from app.services import runtime

VERSION = "4.5.6"
TIERS = ("flash", "basic", "standard", "advanced")
HELPER = Path(__file__).resolve().parents[2] / "scripts" / "mineru_parse.py"
_installing = threading.Lock()
# uv's non-interactive output has no reliable byte total. Report the actual
# operation in progress rather than guessing a percentage from cache size.
_stage: tuple[str, float] | None = None
_last_probe: tuple[str, float, bool, str] | None = None


def progress() -> dict[str, object]:
    stage = _stage
    if stage is None:
        return {"active": False, "phase": "", "elapsed": 0}
    phase, started = stage
    return {"active": True, "phase": phase, "elapsed": int(time.monotonic() - started)}


def root() -> Path:
    return runtime.library_dir() / "mineru"


def _python(env: Path) -> Path:
    return env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def interpreter() -> str:
    configured = settings.mineru_python.strip()
    managed = _python(root() / VERSION)
    if managed.is_file():
        return str(managed)
    if configured:
        return str(Path(configured).expanduser().absolute())
    # The mineru executable is a CLI, not an interpreter.
    cli = shutil.which("mineru")
    if cli:
        sibling = Path(cli).with_name("python.exe" if os.name == "nt" else "python")
        if sibling.is_file():
            return str(sibling)
    return ""


def model_dir() -> Path:
    explicit = os.getenv("MINERU_MODEL_BASE_DIR") or os.getenv("MINERU_MODEL_DIR")
    if explicit:
        return Path(explicit).expanduser()
    if not _python(root() / VERSION).is_file() and (settings.mineru_python or os.getenv("MINERU_HOME")):
        return Path(os.getenv("MINERU_HOME") or "~/.mineru").expanduser() / "models"
    return root() / "models"


def environment() -> dict[str, str]:
    env = os.environ.copy()
    # Frozen Linux programs prepend their private libraries to the loader path.
    # They are not binary-compatible with a standalone Python or uv.
    if getattr(sys, "frozen", False):
        env["LD_LIBRARY_PATH"] = env.get("LD_LIBRARY_PATH_ORIG", "")
    for key in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT"):
        env.pop(key, None)
    if _python(root() / VERSION).is_file():
        # A stale config from another MinerU installation can prevent even a
        # freshly installed parser from opening. Keep this installation local.
        env.pop("MINERU_CONFIG", None)
        env["MINERU_HOME"] = str(root())
    env.update(PYTHONUTF8="1", PYTHONNOUSERSITE="1", PYTHONIOENCODING="utf-8")
    return env


def run(command: list[str], env: dict[str, str], timeout: int) -> str:
    try:
        proc = subprocess.run(
            command, env=env, encoding="utf-8", errors="replace", capture_output=True,
            timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"MinerU timed out after {timeout} seconds.") from exc
    if proc.returncode:
        detail = (proc.stderr or proc.stdout).strip()[-1000:]
        raise RuntimeError(detail or f"Process stopped with code {proc.returncode}.")
    return proc.stdout.strip()


def probe(python: str = "", *, refresh: bool = False) -> tuple[bool, str]:
    global _last_probe
    if not refresh and _installing.locked():
        return False, "MinerU setup is in progress."
    python = python or interpreter()
    if not python:
        return False, "Install MinerU below, or set MINERU_PYTHON to an existing environment."
    if not Path(python).is_file():
        return False, f"MinerU interpreter not found: {python}"
    if not HELPER.is_file():
        return False, "MinerU helper is missing. Rebuild or update the desktop backend."
    if not refresh and _last_probe and _last_probe[0] == python and time.monotonic() - _last_probe[1] < 120:
        return _last_probe[2:]
    try:
        version = run([python, "-I", str(HELPER), "--check"], environment(), 60)
        ok, detail = True, f"MinerU {version} · {python}"
    except (OSError, RuntimeError) as exc:
        ok, detail = False, f"Could not load MinerU in {python}: {exc}"
    _last_probe = (python, time.monotonic(), ok, detail)
    return ok, detail


def _uv() -> str:
    name = "uv.exe" if os.name == "nt" else "uv"
    if getattr(sys, "frozen", False):
        return str(Path(sys._MEIPASS) / name)
    local = Path(sys.executable).with_name(name)
    found = str(local) if local.is_file() else shutil.which(name)
    if not found:
        raise RuntimeError("Install the backend requirements (uv is missing).")
    return found


def install() -> str:
    global _stage, _last_probe
    if not _installing.acquire(blocking=False):
        raise RuntimeError("MinerU installation is already running.")
    try:
        started = time.monotonic()
        _stage = ("Preparing the library folder", started)
        _last_probe = None
        base = root()
        base.mkdir(parents=True, exist_ok=True)
        env = environment()
        temp = base / "tmp"
        temp.mkdir(exist_ok=True)
        env.update(UV_PYTHON_INSTALL_DIR=str(base / "python"), UV_CACHE_DIR=str(base / "cache"),
                   TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp))
        target = base / VERSION
        python = str(_python(target))
        uv = [_uv(), "--no-config", "--no-progress"]
        if not Path(python).is_file():
            _stage = ("Setting up private Python 3.12", started)
            # A desktop install must not depend on a system interpreter that
            # may be upgraded or uninstalled outside Socrata.
            managed = ["--managed-python"] if getattr(sys, "frozen", False) else []
            run([*uv, "venv", *managed, "--python", "3.12", str(target)], env, 600)
        _stage = (f"Installing MinerU {VERSION} and dependencies", started)
        packages = [*uv, "pip", "install", "--python", python, f"mineru=={VERSION}"]
        run(packages, env, 1800)
        _stage = ("Checking the parser and ONNX runtime", started)
        ok, detail = probe(python, refresh=True)
        if not ok:
            # uv otherwise treats a damaged wheel as installed if its metadata
            # survived. Only reinstall after a failed check, never on a healthy run.
            _stage = ("Repairing the private environment", started)
            run([*packages, "--reinstall"], env, 1800)
            _stage = ("Verifying the repair", started)
            ok, detail = probe(python, refresh=True)
        if not ok:
            raise RuntimeError(detail)
        return detail
    finally:
        _stage = None
        _installing.release()
