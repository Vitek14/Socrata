"""Installing the GPU libraries at runtime.

The installer ships a backend without torch, because torch with CUDA is
several gigabytes and only a minority of users have a GPU.  The libraries
are downloaded on demand instead, into a folder the user can choose — the
drives do not all hold the same amount — so nothing is installed
system-wide and an uninstall takes them away with the app's data.

Each build is unpacked into a folder of its own and activated by a pointer
file.  This is not tidiness: a running backend has the DLLs of the build it
loaded mapped into memory, and on Windows those files cannot be replaced,
so an install over them ends in "Permission denied".  Keeping them apart
also means a build that is already on disk is switched to rather than
downloaded again.

The pieces that are downloaded:

* **torch** — the tensor library the extraction models run on.
* **torchvision** — the image transforms the picture classifier uses.
* **nvidia\\*** — the CUDA runtime, only for the CUDA builds.

``app.services.wheels`` fetches them, because the CUDA builds pull in a
dozen ``nvidia-*-cu12`` wheels that have to be matched with each other.
"""

from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import shutil
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger(__name__)

# Where the libraries go, relative to the app.  Set by the desktop shell.
ENV_LIBRARY_DIR = "SOCRATA_LIBRARY_DIR"

# The PyTorch version the wheels are pinned to, so a build is reproducible.
TORCH_VERSION = "2.6.0"
TORCHVISION_VERSION = "0.21.0"


@dataclass(frozen=True)
class RuntimeBuild:
    """One set of libraries a user can install."""

    id: str
    label: str
    detail: str
    #: The PyTorch index the wheels come from.
    index: str
    #: The CUDA version, or "" for the CPU build.
    cuda: str = ""
    #: Whether the build needs an NVIDIA GPU.
    needs_gpu: bool = False
    #: The packages the build installs.
    packages: tuple[str, ...] = ("torch", "torchvision")
    #: The NVIDIA driver version the build needs, as a readable range.
    driver: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "detail": self.detail,
            "index": self.index,
            "cuda": self.cuda,
            "needs_gpu": self.needs_gpu,
            "packages": list(self.packages),
            "driver": self.driver,
        }


BUILDS: dict[str, RuntimeBuild] = {
    build.id: build
    for build in (
        RuntimeBuild(
            id="cpu",
            label="CPU only",
            detail=(
                "No GPU libraries. The smallest download, and enough for "
                "reading papers — the extraction runs slower."
            ),
            index="https://download.pytorch.org/whl/cpu",
        ),
        RuntimeBuild(
            id="cu126",
            label="NVIDIA CUDA 12.6",
            detail="For recent NVIDIA drivers, from 560 onwards.",
            index="https://download.pytorch.org/whl/cu126",
            cuda="12.6",
            needs_gpu=True,
            driver="560 or newer",
        ),
        RuntimeBuild(
            id="cu124",
            label="NVIDIA CUDA 12.4",
            detail=(
                "For drivers from 550 to 559. This is what most cards "
                "ship with."
            ),
            index="https://download.pytorch.org/whl/cu124",
            cuda="12.4",
            needs_gpu=True,
            driver="550 to 559",
        ),
        RuntimeBuild(
            id="cu121",
            label="NVIDIA CUDA 12.1",
            detail="For older drivers, from 525 to 549.",
            index="https://download.pytorch.org/whl/cu121",
            cuda="12.1",
            needs_gpu=True,
            driver="525 to 549",
        ),
    )
}


@dataclass
class InstallStatus:
    """What is installed, and what is missing."""

    #: Where the libraries live.
    library_dir: str = ""
    #: The build that is installed, or "" when nothing is.
    installed_build: str = ""
    #: Whether torch can be imported from the library folder.
    torch_available: bool = False
    #: Whether a CUDA device was found.
    cuda_available: bool = False
    #: The names of the CUDA devices.
    cuda_devices: list[str] = field(default_factory=list)
    #: The torch version that is installed.
    torch_version: str = ""
    #: The version of the CUDA runtime torch was built against.
    torch_cuda: str = ""
    #: The build the user asked for.
    selected_build: str = "cpu"
    #: The builds that are already on disk, ready to be switched to.
    installed_builds: list[str] = field(default_factory=list)
    #: Whether the install needs to happen.
    needs_install: bool = False
    #: A readable explanation of what is missing.
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "library_dir": self.library_dir,
            "installed_build": self.installed_build,
            "installed_builds": self.installed_builds,
            "torch_available": self.torch_available,
            "cuda_available": self.cuda_available,
            "cuda_devices": self.cuda_devices,
            "torch_version": self.torch_version,
            "torch_cuda": self.torch_cuda,
            "selected_build": self.selected_build,
            "needs_install": self.needs_install,
            "detail": self.detail,
        }


# ---------------------------------------------------------------------------
# Where everything lives
# ---------------------------------------------------------------------------

#: The folder a build's packages are unpacked into.
ENV_DIRNAME = "site-packages"

#: The file naming the folder in use, relative to the library folder.
ACTIVE_FILE = ".active"

#: The file naming the build a folder holds.
MARKER_FILE = ".socrata-build"

#: Where the chosen location is remembered, relative to the app's data.
LOCATION_FILE = "library-location.json"


def default_library_dir() -> Path:
    """The library folder when nothing else is chosen."""
    from app.core.config import data_dir

    return _normalise(data_dir() / "runtime")


def _location_file() -> Path:
    from app.core.config import data_dir

    return data_dir() / LOCATION_FILE


def _preferences() -> dict[str, Any]:
    """What the user chose last time: the folder, and the build."""
    try:
        data = json.loads(_location_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_preferences(values: dict[str, Any]) -> None:
    current = _preferences()
    current.update(values)

    path = _location_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if current:
            path.write_text(json.dumps(current, indent=2), encoding="utf-8")
        else:
            path.unlink()
    except OSError:
        logger.debug("Could not save the preferences", exc_info=True)


def saved_location() -> Path | None:
    """The folder the user chose, if they chose one."""
    path = str(_preferences().get("path") or "").strip()
    return _normalise(Path(path).expanduser()) if path else None


def saved_build() -> str:
    """The build the user picked last time, if it is one of the builds."""
    build = str(_preferences().get("build") or "").strip()
    return build if build in BUILDS else ""


def select_build(build_id: str) -> None:
    """Remember which build the user asked for, so it is the one offered."""
    if build_id in BUILDS:
        _save_preferences({"build": build_id})


def library_dir() -> Path:
    """Where the libraries are installed.

    The environment variable is for a deployment that pins the folder, the
    saved location is what the user picked in Settings, and the default is
    beside the app's data — never beside the executable, which is inside a
    read-only AppImage mount or in Program Files.
    """
    configured = os.environ.get(ENV_LIBRARY_DIR, "").strip()
    if configured:
        return _normalise(Path(configured))

    chosen = saved_location()
    if chosen is not None:
        return chosen

    return default_library_dir()


def location_info() -> dict[str, Any]:
    """Where the libraries go, and whether that folder can be written to."""
    root = library_dir()
    return {
        "path": str(root),
        "default": str(default_library_dir()),
        "custom": saved_location() is not None,
        "from_environment": bool(os.environ.get(ENV_LIBRARY_DIR, "").strip()),
        "writable": is_writable(root),
    }


def set_location(path: str) -> dict[str, Any]:
    """Remember a folder for the libraries.

    An empty path goes back to the default.  The libraries already
    installed are left where they are: they are in use by the running
    backend, and moving them would be a copy of several gigabytes.
    """
    text = path.strip()

    if not text:
        # Only the folder is forgotten; the chosen build stays.
        current = _preferences()
        current.pop("path", None)
        path_file = _location_file()
        try:
            if current:
                path_file.write_text(json.dumps(current, indent=2), encoding="utf-8")
            else:
                path_file.unlink()
        except OSError:
            pass
        return location_info()

    target = _normalise(Path(text).expanduser())
    if not target.is_absolute():
        raise ValueError("the folder has to be given as a full path")
    if not is_writable(target):
        raise ValueError(f"{target} cannot be written to")

    _save_preferences({"path": str(target)})
    return location_info()


def _normalise(path: Path) -> Path:
    """Strip the extended-length prefix Windows uses for long paths.

    A path can arrive as ``\\\\?\\C:\\…``, which pip and the installers do not
    understand, so the prefix is taken off.
    """
    text = str(path)
    if text.startswith("\\\\?\\"):
        text = text[4:]
    return Path(text)


def is_writable(directory: Path) -> bool:
    """Whether a folder can be created, written to, and cleaned up.

    A read-only AppImage mount fails on the create; Program Files fails on
    the write when the user is not an administrator.  Both are tried, because
    the failure does not always come from the same call.
    """
    directory = _normalise(directory)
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


# ---------------------------------------------------------------------------
# The folder in use
# ---------------------------------------------------------------------------


def _env_name(build_id: str) -> str:
    return f"{ENV_DIRNAME}.{build_id}"


def _marker(env: Path) -> str:
    """The build an environment folder says it holds."""
    try:
        return (env / MARKER_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def active_env(root: Path | None = None) -> Path:
    """The folder whose packages are in use."""
    root = _normalise(root or library_dir())

    try:
        name = (root / ACTIVE_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        name = ""

    if name:
        chosen = root / name
        if chosen.is_dir():
            return chosen

    # The pointer outlived its folder.  With a single build left on disk
    # there is nothing to choose between.
    if name:
        found = _envs(root)
        if len(found) == 1:
            return next(iter(found.values()))

    # An install from before the folders were kept apart.
    return root / ENV_DIRNAME


def site_packages(root: Path | None = None) -> Path:
    """The folder the libraries are imported from."""
    return active_env(root)


def _activate(root: Path, env: Path) -> None:
    """Use this environment folder from the next start on."""
    (root / ACTIVE_FILE).write_text(env.name, encoding="utf-8")


def _env_build(root: Path, env: Path) -> str:
    """Which build a folder really holds, or "" if it holds none.

    The marker is trusted only as far as the wheel agrees with it.  An
    install from before each build had its own folder could leave a folder
    marked cu126 that actually contains the CPU wheel, and offering that as
    a usable build would keep the app switching to it forever.
    """
    claimed = _marker(env)
    if not claimed and env.name == ENV_DIRNAME:
        # The oldest layout kept the marker one level up.
        claimed = _marker(root)

    if claimed not in BUILDS or not (env / "torch").is_dir():
        return ""

    version = _package_version(env / "torch")
    if not version:
        return claimed

    actual = _build_from_version(version)
    return claimed if actual == claimed else ""


def _envs(root: Path) -> dict[str, Path]:
    """Every folder that holds a complete build, by build id.

    A build that is already on disk is not downloaded again, so a switch
    between two of them is instant.
    """
    found: dict[str, Path] = {}

    if not root.is_dir():
        return found

    for env in sorted(root.iterdir()):
        if not env.is_dir():
            continue
        if env.name != ENV_DIRNAME and not env.name.startswith(
            f"{ENV_DIRNAME}."
        ):
            continue

        build_id = _env_build(root, env)
        if not build_id:
            continue

        found.setdefault(build_id, env)

    return found


def _env_for(root: Path, build_id: str) -> Path | None:
    """The folder that already holds this build, if there is one."""
    return _envs(root).get(build_id)


def _fresh_env(root: Path, build_id: str) -> Path:
    """An empty folder to unpack a build into.

    A folder that is in use cannot be written over on Windows: the running
    backend has the DLLs mapped, and replacing one gives "Permission
    denied".  Every install therefore gets a folder of its own.
    """
    root.mkdir(parents=True, exist_ok=True)

    candidate = root / _env_name(build_id)
    if candidate.exists():
        shutil.rmtree(candidate, ignore_errors=True)
    if candidate.exists():
        # Something still holds the old files.
        candidate = root / f"{_env_name(build_id)}.{os.getpid()}"
        shutil.rmtree(candidate, ignore_errors=True)

    candidate.mkdir(parents=True, exist_ok=True)
    return candidate


def cleanup(root: Path | None = None) -> list[str]:
    """Remove folders left behind by an install that did not finish.

    Only folders that hold no usable build are touched, and only at
    startup, before anything has imported from them.
    """
    root = _normalise(root or library_dir())
    if not root.is_dir():
        return []

    kept = active_env(root)
    removed: list[str] = []

    for env in sorted(root.iterdir()):
        if not env.is_dir():
            continue
        if env.name != ENV_DIRNAME and not env.name.startswith(
            f"{ENV_DIRNAME}."
        ):
            continue
        if env == kept or _env_build(root, env):
            continue

        shutil.rmtree(env, ignore_errors=True)
        if not env.exists():
            removed.append(env.name)

    return removed


def _torch_package_dir(root: Path) -> Path | None:
    """The torch package that is in use, if there is one."""
    for candidate in (active_env(root) / "torch", root / "torch"):
        if candidate.is_dir():
            return candidate
    return None


def _build_from_version(version: str) -> str:
    """Which build a torch version belongs to.

    The wheel says what it is in its local version: ``2.6.0+cu126`` is a
    CUDA build, ``2.6.0+cpu`` and a plain ``2.6.0`` are CPU builds.  That is
    more trustworthy than a marker file, because it is the copy that is
    actually loaded.
    """
    for build in BUILDS.values():
        if build.cuda and f"cu{build.cuda.replace('.', '')}" in version:
            return build.id
    return "cpu"



def _package_version(package: Path) -> str:
    """The version of an installed package."""
    for candidate in (package / "version.py", package / "__init__.py"):
        if not candidate.is_file():
            continue
        try:
            text = candidate.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for line in text.splitlines():
            if line.startswith("__version__"):
                return line.split("=", 1)[1].strip().strip("\"'")
    return ""


def _run_python(code: str, extra_paths: list[Path] | None = None) -> tuple[int, str]:
    """Run a snippet that can see the library folder.

    A frozen build has no interpreter to start, so the snippet runs in
    this process with the library folder temporarily on the path.
    """
    parts = [str(path) for path in (extra_paths or [])]
    existing = os.environ.get("PYTHONPATH", "")
    if existing:
        parts.append(existing)

    added = [path for path in parts if path not in sys.path]
    sys.path[:0] = added
    os.environ["PYTHONPATH"] = os.pathsep.join(parts)

    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
            exec(compile(code, "<runtime probe>", "exec"), {"__name__": "__main__"})
    except Exception as error:
        return 1, f"{error}\n{buffer.getvalue()}"
    finally:
        for path in added:
            try:
                sys.path.remove(path)
            except ValueError:
                pass

    return 0, buffer.getvalue()


# ---------------------------------------------------------------------------
# What an install is doing, for the screen that shows it
# ---------------------------------------------------------------------------

_progress_lock = threading.Lock()
_progress: dict[str, Any] = {}


def _progress_start(build_id: str) -> None:
    with _progress_lock:
        _progress.clear()
        _progress.update(
            {
                "active": True,
                "build": build_id,
                "phase": "starting",
                "package": "",
                "downloaded": 0,
                "total": 0,
                "started": time.time(),
                "updated": time.time(),
            }
        )


def _progress_update(**values: Any) -> None:
    with _progress_lock:
        _progress.update(values)
        _progress["updated"] = time.time()


def _progress_finish() -> None:
    with _progress_lock:
        _progress.update(
            {"active": False, "phase": "done", "updated": time.time()}
        )


def progress() -> dict[str, Any]:
    """What the install in flight is doing.

    The speed is left to whoever is watching, because it is the change
    between two samples.
    """
    with _progress_lock:
        return dict(_progress) if _progress else {"active": False}


def status(selected_build: str = "") -> InstallStatus:
    """Report what is installed, and whether it can be installed here.

    With no build named, the one chosen last time is the one reported on.
    """
    if not selected_build:
        selected_build = saved_build() or "cpu"

    info = _status(selected_build)

    # A read-only install folder is better said before a few gigabytes are
    # fetched than after.
    if info.needs_install and not is_writable(Path(info.library_dir)):
        note = (
            f"The libraries have to go in {info.library_dir}, and that folder "
            "cannot be written to — the app was probably installed somewhere "
            "only an administrator can write to. Choose another folder under "
            "Extraction libraries."
        )
        info.detail = f"{note} {info.detail}".strip()

    return info


def _status(selected_build: str = "cpu") -> InstallStatus:
    """Report what is installed."""
    root = library_dir()
    info = InstallStatus(
        library_dir=str(root),
        selected_build=selected_build if selected_build in BUILDS else "cpu",
        installed_builds=sorted(_envs(root)),
    )

    # The build the folder claims to hold, and the one it actually holds.
    active = active_env(root)
    claimed = _marker(active)
    if not claimed and active.name == ENV_DIRNAME:
        claimed = _marker(root)
    package = _torch_package_dir(root)

    if package is None:
        info.needs_install = True
        info.detail = (
            "The extraction libraries are not installed. Without them the "
            "app cannot read PDFs."
        )
        return info

    info.torch_available = True
    info.torch_version = _package_version(package)
    info.installed_build = _build_from_version(info.torch_version) or claimed

    # Ask torch what it can see.
    probe = (
        "import json, torch;"
        "print(json.dumps({"
        "'cuda': torch.cuda.is_available(),"
        "'version': torch.version.cuda or '',"
        "'devices': [torch.cuda.get_device_name(i) "
        "for i in range(torch.cuda.device_count())] "
        "if torch.cuda.is_available() else []"
        "}))"
    )
    exit_code, output = _run_python(probe, [root, site_packages(root)])
    if exit_code == 0:
        try:
            data = json.loads(output.strip().splitlines()[-1])
            info.cuda_available = bool(data.get("cuda"))
            info.cuda_devices = list(data.get("devices") or [])
            info.torch_cuda = str(data.get("version") or "")
        except (ValueError, IndexError):
            logger.debug("Could not read the torch report", exc_info=True)

    notes: list[str] = []

    if claimed and info.installed_build and claimed != info.installed_build:
        # This is what an install over a running backend used to leave
        # behind: a folder marked cu126 holding the CPU build.
        notes.append(
            f"The folder is marked {claimed}, but the torch inside it is "
            f"{info.torch_version or 'unknown'}."
        )

    selected = BUILDS.get(info.selected_build)
    if selected is not None and selected.needs_gpu and not info.cuda_available:
        info.needs_install = True
        notes.append(
            f"The {info.selected_build} build is selected, but no CUDA device "
            "was found. Check the driver, or choose the CPU build."
        )
        info.detail = " ".join(notes)
        return info

    if info.installed_build and info.installed_build != info.selected_build:
        info.needs_install = True
        if info.selected_build in info.installed_builds:
            notes.append(
                f"The {info.installed_build} build is in use and "
                f"{info.selected_build} was selected. {info.selected_build} is "
                "already downloaded, so switching needs no download."
            )
        else:
            notes.append(
                f"The {info.installed_build} build is in use and "
                f"{info.selected_build} was selected. Install it to switch."
            )

    info.detail = " ".join(notes)
    return info


def available_builds() -> list[dict[str, Any]]:
    """The builds a user can choose between."""
    return [build.as_dict() for build in BUILDS.values()]


def install(
    build_id: str,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Download and install the libraries for a build.

    Each build gets a folder of its own and is activated by a pointer, so
    nothing is ever unpacked over a folder the running backend is using —
    on Windows the DLLs of a loaded torch cannot be replaced, and that is a
    "Permission denied" with no way around it.  A build that is already on
    disk is switched to instead of downloaded again.
    """
    build = BUILDS.get(build_id)
    if build is None:
        raise ValueError(f"unknown build: {build_id}")

    def report(message: str) -> None:
        logger.info(message)
        if progress:
            progress(message)

    _progress_start(build.id)
    try:
        result = _install_build(build, report)
    finally:
        _progress_finish()

    if result.get("ok"):
        # So the app offers this build again the next time it starts.
        select_build(build.id)

    return result


def _install_build(
    build: RuntimeBuild,
    report: Callable[[str], None],
) -> dict[str, Any]:
    """Install one build, reporting what it is doing as it goes."""
    root = _normalise(library_dir())

    # Failing here has to explain itself: a read-only folder is the one
    # thing a user hits on the first try.
    if not is_writable(root):
        return {
            "ok": False,
            "build": build.id,
            "library_dir": str(root),
            "detail": (
                f"The libraries cannot be installed in {root}, because that "
                "folder cannot be written to. Choose another folder under "
                "Extraction libraries in the settings."
            ),
        }

    # Already downloaded: switching is a pointer write, not a download.
    existing = _env_for(root, build.id)
    if existing is not None:
        _progress_update(phase="switching", package="")
        _activate(root, existing)
        report(f"the {build.label} libraries are already in {existing}")
        return {
            "ok": True,
            "build": build.id,
            "library_dir": str(root),
            "already_installed": True,
            "detail": (
                f"The {build.label} libraries were already downloaded to "
                f"{existing}. They are now the ones in use; restart Socrata."
            ),
        }

    target = _fresh_env(root, build.id)
    report(f"installing the {build.label} libraries into {target}")

    requirements = [
        f"{package}=={version}"
        for package, version in (
            ("torch", TORCH_VERSION),
            ("torchvision", TORCHVISION_VERSION),
        )
    ]

    try:
        reason = _run_install(build, target, requirements, report)
    except Exception as error:
        logger.exception("the install failed")
        shutil.rmtree(target, ignore_errors=True)
        return {
            "ok": False,
            "build": build.id,
            "library_dir": str(root),
            "detail": f"The install failed: {error}",
        }

    if reason:
        logger.error("the install failed: %s", reason)
        shutil.rmtree(target, ignore_errors=True)
        return {
            "ok": False,
            "build": build.id,
            "library_dir": str(root),
            "detail": f"The install failed:\n{reason}",
        }

    _progress_update(phase="finishing", package="")
    _remove_unneeded(target)

    # Record which build this folder holds.  It is written last, so a
    # folder is only ever offered as complete when it is.
    (target / MARKER_FILE).write_text(build.id, encoding="utf-8")
    _activate(root, target)

    report("the libraries are installed")
    return {
        "ok": True,
        "build": build.id,
        "library_dir": str(root),
        "already_installed": False,
        "detail": (
            f"The {build.label} libraries are installed in {target}. "
            "Restart Socrata for them to be used."
        ),
    }


def _run_install(
    build: RuntimeBuild,
    target: Path,
    requirements: list[str],
    report: Callable[[str], None],
) -> str:
    """Install the wheels.

    The wheels are fetched directly rather than through pip, because a
    frozen build has no interpreter to start pip with.  An empty return
    means it worked; anything else is the reason it did not.

    A CUDA build has to arrive as a CUDA build: the local version in the
    wheel name (``+cu126``) is checked, because an index that answers with
    the CPU wheel instead would otherwise install and then quietly never
    use the GPU.
    """
    from app.services import wheels

    packages = []
    for requirement in requirements:
        name, _, version = requirement.partition("==")
        packages.append((name.strip(), version.strip() or None))

    indexes = [build.index, "https://pypi.org/simple"]

    expect = {"torch": f"+{build.id}"} if build.needs_gpu else {}

    def on_progress(phase: str, package: str, done: int, total: int) -> None:
        _progress_update(
            phase=phase, package=package, downloaded=done, total=total
        )

    try:
        installed = wheels.install(
            packages,
            indexes,
            target,
            report,
            expect=expect,
            on_progress=on_progress,
        )
    except Exception as error:
        logger.exception("the install failed")
        return str(error)

    logger.info("installed %s", ", ".join(installed))
    return ""


def _remove_unneeded(target: Path) -> None:
    """Drop the files that are only needed to build against torch.

    The Windows wheels carry static libraries and headers that are of no
    use at runtime, and they are most of the download.
    """
    # The static libraries torch ships for linking.
    for pattern in ("*.lib", "*.a"):
        for path in target.rglob(pattern):
            try:
                path.unlink()
            except OSError:
                pass

    # The headers.
    include = target / "include"
    if include.is_dir():
        shutil.rmtree(include, ignore_errors=True)

    # The compiled test binaries.  ``torch.testing`` and ``torch._inductor``
    # stay: ``torch.autograd`` and ``torch._functorch`` import them.
    binaries = target / "torch" / "bin"
    if binaries.is_dir():
        shutil.rmtree(binaries, ignore_errors=True)


def remove() -> dict[str, Any]:
    """Remove the installed libraries, every build of them.

    Only the folders and pointers this module made are removed: the chosen
    location may be a folder the user keeps other things in.
    """
    root = _normalise(library_dir())
    if not root.is_dir():
        return {"ok": True, "detail": "There was nothing to remove."}

    removed: list[str] = []
    failed: list[str] = []

    for env in sorted(root.iterdir()):
        if not env.is_dir():
            continue
        if env.name != ENV_DIRNAME and not env.name.startswith(
            f"{ENV_DIRNAME}."
        ):
            continue
        shutil.rmtree(env, ignore_errors=True)
        if env.exists():
            failed.append(env.name)
        else:
            removed.append(env.name)

    for name in (ACTIVE_FILE, MARKER_FILE):
        try:
            (root / name).unlink()
        except OSError:
            pass

    removed_note = (
        f"Removed {', '.join(removed)} from {root}."
        if removed
        else "There was nothing to remove."
    )

    if failed:
        return {
            "ok": False,
            "detail": (
                f"{removed_note} These folders are in use and were left "
                f"alone, because the backend is running from them: "
                f"{', '.join(failed)}. Restart Socrata and remove them again."
            ),
        }

    return {"ok": True, "detail": removed_note}
