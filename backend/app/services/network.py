"""Reaching the places the app downloads from.

"Could not download" is the same sentence whether the package is missing,
the index is broken, or the machine cannot reach it at all.  The last of
those is a network the backend cannot see: DNS, a proxy, a firewall, or a
certificate that something in the middle re-signs.  This probe walks the
connection one step at a time, so the failing one can be named.
"""

from __future__ import annotations

import logging
import socket
import ssl
from typing import Any
from urllib.parse import urlsplit

from app.services import wheels

logger = logging.getLogger(__name__)

#: Where the app fetches from, in the order an install would use them.
SOURCES: tuple[tuple[str, str], ...] = (
    ("the Python package index", "https://pypi.org/simple/torch/"),
    ("the PyTorch CPU index", "https://download.pytorch.org/whl/cpu/torch/"),
    ("the PyTorch CUDA index", "https://download.pytorch.org/whl/cu126/torch/"),
    ("the model weights", "https://huggingface.co/api/models/ds4sd/docling-models"),
)


def _step(steps: list[dict[str, Any]], name: str, ok: bool, detail: str) -> bool:
    steps.append({"step": name, "ok": ok, "detail": detail})
    return ok


def _dns(host: str, port: int) -> tuple[bool, str]:
    try:
        found = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except OSError as error:
        return False, str(error)

    addresses = sorted({info[4][0] for info in found})
    return True, ", ".join(addresses[:3])


def _tcp(host: str, port: int, timeout: float) -> tuple[bool, str]:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, f"{host}:{port}"
    except OSError as error:
        return False, str(error)


def _tls(host: str, port: int, timeout: float) -> tuple[bool, str]:
    context = wheels._ssl_context() or ssl.create_default_context()
    try:
        with socket.create_connection((host, port), timeout=timeout) as raw:
            with context.wrap_socket(raw, server_hostname=host) as secure:
                issuer = ""
                try:
                    certificate = secure.getpeercert() or {}
                    issuer = dict(certificate.get("issuer", ())).get(
                        "organizationName", ""
                    )
                except Exception:
                    issuer = ""
                return True, " ".join(
                    part for part in (secure.version() or "", issuer) if part
                )
    except Exception as error:
        return False, str(error)


def _http(url: str, timeout: float) -> tuple[bool, str]:
    try:
        with wheels._open(url, timeout) as response:
            body = response.read(2048)
            return True, f"HTTP {getattr(response, 'status', 200)}, {len(body)} bytes"
    except Exception as error:
        return False, str(error)


def check(url: str, timeout: float = 12.0) -> dict[str, Any]:
    """Test one address, stopping at the first step that fails."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    port = parts.port or (443 if parts.scheme == "https" else 80)

    steps: list[dict[str, Any]] = []

    ok, detail = _dns(host, port)
    if not _step(steps, "name lookup", ok, detail):
        return {"url": url, "host": host, "ok": False, "steps": steps}

    ok, detail = _tcp(host, port, timeout)
    if not _step(steps, "connection", ok, detail):
        return {"url": url, "host": host, "ok": False, "steps": steps}

    if parts.scheme == "https":
        ok, detail = _tls(host, port, timeout)
        if not _step(steps, "certificate", ok, detail):
            return {"url": url, "host": host, "ok": False, "steps": steps}

    ok, detail = _http(url, timeout)
    _step(steps, "download", ok, detail)

    return {"url": url, "host": host, "ok": ok, "steps": steps}


def check_sources() -> dict[str, Any]:
    """Test every place the app downloads from."""
    sources = [
        {"label": label, **check(url)} for label, url in SOURCES
    ]

    failing = [source for source in sources if not source["ok"]]
    if not failing:
        summary = "Everything the app downloads from answers."
    else:
        summary = "; ".join(
            f"{source['label']} ({source['host']}): "
            + next(
                (
                    f"{step['step']} failed — {step['detail']}"
                    for step in source["steps"]
                    if not step["ok"]
                ),
                "failed",
            )
            for source in failing
        )

    return {"sources": sources, "summary": summary}
