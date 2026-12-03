"""Installing the GPU libraries at runtime.

The installer ships a backend without torch, because torch with CUDA is
several gigabytes and only a minority of users have a GPU.  The libraries
are downloaded on demand instead, into the app's own folder, so nothing
lands on the C: drive or in the home directory.

The pieces that are downloaded:

* **torch** — the tensor library the extraction models run on.
* **torchvision** — the image transforms the picture classifier uses.
* **nvidia\\*** — the CUDA runtime, only for the CUDA builds.

pip does the work, because the CUDA builds pull in a dozen
``nvidia-*-cu12`` wheels that have to be matched with each other.
"""

from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import shutil
import subprocess
import sys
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
    #: Whether the install needs to happen.
    needs_install: bool = False
    #: A readable explanation of what is missing.
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "library_dir": self.library_dir,
            "installed_build": self.installed_build,
            "torch_available": self.torch_available,
            "cuda_available": self.cuda_available,
            "cuda_devices": self.cuda_devices,
            "torch_version": self.torch_version,
            "torch_cuda": self.torch_cuda,
            "selected_build": self.selected_build,
            "needs_install": self.needs_install,
            "detail": self.detail,
        }


def library_dir() -> Path:
    """Where the libraries are installed."""
    configured = os.environ.get(ENV_LIBRARY_DIR, "").strip()
    if configured:
        return _normalise(Path(configured))
    # Next to the app, so it moves with it.
    return Path(sys.executable).resolve().parent / "runtime"


def _normalise(path: Path) -> Path:
    """Strip the extended-length prefix Windows uses for long paths.

    The desktop shell hands over a path that starts with ``\\\\?\\``.  pip
    and the installers do not understand it, so it is taken off.
    """
    text = str(path)
    if text.startswith("\\\\?\\"):
        text = text[4:]
    return Path(text)


def site_packages(root: Path | None = None) -> Path:
    """The folder the libraries are unpacked into."""
    return _normalise(root or library_dir()) / "site-packages"


def _torch_package_dir(root: Path) -> Path | None:
    """The installed torch package, if there is one."""
    for candidate in (root / "torch", site_packages(root) / "torch"):
        if candidate.is_dir():
            return candidate
    return None


def _installed_build(root: Path) -> str:
    """Work out which build is installed."""
    marker = root / ".socrata-build"
    if marker.is_file():
        try:
            return marker.read_text(encoding="utf-8").strip()
        except OSError:
            pass

    # Fall back to looking at what is there.
    package = _torch_package_dir(root)
    if package is None:
        return ""

    version = _package_version(package)
    if "cu" in version:
        for build in BUILDS.values():
            if build.cuda and build.cuda.replace(".", "") in version:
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


def status(selected_build: str = "cpu") -> InstallStatus:
    """Report what is installed."""
    root = library_dir()
    info = InstallStatus(
        library_dir=str(root),
        installed_build=_installed_build(root),
        selected_build=selected_build if selected_build in BUILDS else "cpu",
    )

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

    selected = BUILDS.get(info.selected_build)
    if selected is not None and selected.needs_gpu and not info.cuda_available:
        info.needs_install = True
        info.detail = (
            f"The {info.selected_build} build is selected, but no CUDA "
            "device was found. Check the driver, or choose the CPU build."
        )
        return info

    if info.installed_build and info.installed_build != info.selected_build:
        info.needs_install = True
        info.detail = (
            f"The {info.installed_build} build is installed, but "
            f"{info.selected_build} was selected. Install it to switch."
        )

    return info


def available_builds() -> list[dict[str, Any]]:
    """The builds a user can choose between."""
    return [build.as_dict() for build in BUILDS.values()]


def install(
    build_id: str,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Download and install the libraries for a build.

    pip is pointed at the app's own folder, so nothing is installed
    system-wide and nothing lands on the C: drive.
    """
    build = BUILDS.get(build_id)
    if build is None:
        raise ValueError(f"unknown build: {build_id}")

    root = _normalise(library_dir())
    target = site_packages(root)
    root.mkdir(parents=True, exist_ok=True)
    target.mkdir(parents=True, exist_ok=True)

    def report(message: str) -> None:
        logger.info(message)
        if progress:
            progress(message)

    report(f"installing the {build.label} libraries into {target}")

    requirements = [
        f"{package}=={version}"
        for package, version in (
            ("torch", TORCH_VERSION),
            ("torchvision", TORCHVISION_VERSION),
        )
    ]

    try:
        reason = _run_pip(build, target, requirements, report)
    except Exception as error:
        logger.exception("the install failed")
        return {
            "ok": False,
            "build": build.id,
            "library_dir": str(root),
            "detail": f"The install failed: {error}",
        }

    if reason:
        logger.error("pip failed: %s", reason)
        return {
            "ok": False,
            "build": build.id,
            "library_dir": str(root),
            "detail": f"The install failed:\n{reason}",
        }

    # Record which build this is, so the app knows what it has.
    (root / ".socrata-build").write_text(build.id, encoding="utf-8")

    _remove_unneeded(target)

    report("the libraries are installed")
    return {
        "ok": True,
        "build": build.id,
        "library_dir": str(root),
        "detail": f"The {build.label} libraries are installed in {target}.",
    }


def _run_pip(
    build: RuntimeBuild,
    target: Path,
    requirements: list[str],
    report: Callable[[str], None],
) -> str:
    """Install the wheels with pip.

    pip is called in the running process, because a frozen build has no
    Python interpreter to start it with.  An empty return means it
    worked; anything else is the reason it did not.
    """
    from pip._internal.cli.main import main as pip_main

    arguments = [
        "install",
        "--upgrade",
        "--no-input",
        "--disable-pip-version-check",
        "--no-warn-script-location",
        "--target",
        str(target),
        "--index-url",
        build.index,
        "--extra-index-url",
        "https://pypi.org/simple",
        *requirements,
    ]

    # pip writes to the console; keep it out of the way, but hold on to
    # it so a failure can explain itself.
    output = io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        code = pip_main(arguments)

    if code == 0:
        return ""

    lines = [line for line in output.getvalue().splitlines() if line.strip()]
    reason = "\n".join(lines[-8:]) if lines else "no output"

    return (
        f"pip exited with {code}.\n{reason}\n\n"
        f"You can install the libraries by hand with:\n"
        f"pip install --target {target} "
        f"--index-url {build.index} {' '.join(requirements)}"
    )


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
    """Remove the installed libraries."""
    root = library_dir()
    if not root.exists():
        return {"ok": True, "detail": "There was nothing to remove."}

    shutil.rmtree(root, ignore_errors=True)
    return {
        "ok": True,
        "detail": f"The libraries in {root} were removed.",
    }
