"""What graphics hardware this machine has.

torch only knows what its own build can see.  A CUDA build with no driver
behaves exactly like a machine with no card at all, and "CUDA: no" leaves
the user guessing which of the two it is — so the machine itself is asked.

The CUDA *toolkit* is not part of this: it carries compilers, not the
display driver, and torch needs the driver.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

#: Keeps a console window from flashing when a probe is run on Windows.
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


@dataclass
class GpuInfo:
    """The graphics hardware, as the operating system describes it."""

    #: The names the OS gives the display adapters.
    names: list[str] = field(default_factory=list)
    #: Whether any of them is an NVIDIA card.
    nvidia: bool = False
    #: The NVIDIA driver version, when it can be read.
    driver: str = ""
    #: Where nvidia-smi was found, if it was.
    tool: str = ""
    #: A readable explanation, when something is missing.
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "names": self.names,
            "nvidia": self.nvidia,
            "driver": self.driver,
            "tool": self.tool,
            "detail": self.detail,
        }


def _run(command: list[str], timeout: float = 20.0) -> str:
    """Run a small probe and return its output, or "" if it fails."""
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return ""

    if completed.returncode != 0:
        return ""
    return completed.stdout or ""


def _windows_adapters() -> list[str]:
    """The display adapters Windows knows about.

    WMI through PowerShell, because wmic is gone from current Windows.
    """
    output = _run(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "(Get-CimInstance Win32_VideoController).Name",
        ]
    )
    return [line.strip() for line in output.splitlines() if line.strip()]


def _linux_adapters() -> list[str]:
    """The display adapters a Linux machine knows about."""
    output = _run(["lspci"])
    if not output:
        return []

    names = []
    for line in output.splitlines():
        if "VGA compatible controller" in line or "3D controller" in line:
            names.append(line.split(": ", 1)[-1].strip())
    return names


def _darwin_adapters() -> list[str]:
    output = _run(["system_profiler", "SPDisplaysDataType"])
    return [
        line.split(":", 1)[1].strip()
        for line in output.splitlines()
        if line.strip().startswith("Chipset Model:")
    ]


def _adapters() -> list[str]:
    if sys.platform == "win32":
        return _windows_adapters()
    if sys.platform == "darwin":
        return _darwin_adapters()
    return _linux_adapters()


def _nvidia_smi() -> str:
    """Where nvidia-smi is, if it is anywhere.

    It is installed with the display driver, not with the CUDA toolkit,
    and on Windows it lives in System32 — so it is looked for there as
    well as on the PATH.
    """
    found = shutil.which("nvidia-smi")
    if found:
        return found

    if sys.platform == "win32":
        for candidate in (
            Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvidia-smi.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "NVIDIA Corporation"
            / "NVSMI"
            / "nvidia-smi.exe",
        ):
            if candidate.is_file():
                return str(candidate)

    return ""


def _driver_version(tool: str) -> str:
    """The NVIDIA driver version, from nvidia-smi or /proc."""
    if tool:
        output = _run(
            [
                tool,
                "--query-gpu=driver_version",
                "--format=csv,noheader",
            ]
        )
        for line in output.splitlines():
            version = line.strip()
            if version:
                return version

    # On Linux the loaded driver says so even without nvidia-smi.
    try:
        text = Path("/proc/driver/nvidia/version").read_text(
            encoding="utf-8", errors="ignore"
        )
    except OSError:
        return ""

    match = re.search(r"Kernel Module\s+([0-9][0-9.]*)", text)
    return match.group(1) if match else text.strip()[:60]


def gpu_info() -> GpuInfo:
    """Describe the graphics hardware, and what is missing for CUDA."""
    info = GpuInfo()
    info.names = _adapters()
    info.tool = _nvidia_smi()
    info.driver = _driver_version(info.tool)

    looked_for = " ".join(info.names).lower()
    info.nvidia = "nvidia" in looked_for or bool(info.tool)

    if info.nvidia:
        return info

    generic = any(
        marker in looked_for
        for marker in ("basic display", "microsoft basic", "standard vga")
    )

    if generic:
        info.detail = (
            "Windows is using a generic display driver, so no graphics card "
            "is recognised. If this machine has an NVIDIA card, install its "
            "driver — the driver, not the CUDA toolkit, is what torch needs — "
            "and check that `nvidia-smi` works in a terminal."
        )
    elif info.names:
        info.detail = (
            f"The graphics adapter is {', '.join(info.names)}, which is not an "
            "NVIDIA card, so CUDA cannot be used. Choose the CPU build; "
            "extraction still works, just slower."
        )
    else:
        info.detail = (
            "No graphics adapter could be identified, so CUDA cannot be used. "
            "Choose the CPU build, or install the NVIDIA driver if there is "
            "an NVIDIA card in this machine."
        )

    return info
