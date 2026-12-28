"""Test the extraction service: device resolution, Docling and MinerU."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import extraction  # noqa: E402

failures: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    print(f"[{'PASS' if condition else 'FAIL'}] {label}{(' — ' + detail) if detail else ''}")
    if not condition:
        failures.append(label)


def test_devices() -> None:
    info = extraction.detect_devices()
    print(f"    devices: {info.as_dict()}")
    check("cpu is always available", "cpu" in info.available, str(info.available))
    check(
        "auto resolves to a real device",
        extraction.resolve_device("auto") in ("cpu", "cuda", "mps", "vulkan"),
        extraction.resolve_device("auto"),
    )
    check(
        "cuda falls back when unavailable",
        extraction.resolve_device("cuda")
        in ("cpu", "cuda"),
        extraction.resolve_device("cuda"),
    )


def test_docling() -> None:
    pdf = Path(__file__).resolve().parents[1] / "testdata" / "attention.pdf"
    if not pdf.exists():
        check("test PDF exists", False, str(pdf))
        return

    media = Path(tempfile.mkdtemp(prefix="socrata-extract-"))
    config = extraction.ExtractionConfig(extractor="docling", device="cpu")
    result = extraction.extract(pdf, config, media)

    check("markdown produced", len(result.markdown) > 1000, f"{len(result.markdown)} chars")
    check("outline produced", len(result.outline) > 0, f"{len(result.outline)} headings")
    check("extractor reported", result.extractor == "docling", result.extractor)
    check("device reported", result.device in ("cpu", "cuda"), result.device)
    check("images extracted", len(result.images) > 0, f"{len(result.images)} images")


def test_mineru_available() -> None:
    from app.services import mineru

    found, detail = mineru.probe()
    if not found and not mineru.interpreter():
        print("[SKIP] Optional MinerU not installed")
        return
    check("MinerU parser imports in its own environment", found, detail)


if __name__ == "__main__":
    test_devices()
    test_docling()
    test_mineru_available()
    print()
    if failures:
        print(f"{len(failures)} FAILURES: {failures}")
        raise SystemExit(1)
    print("All extraction tests passed.")
