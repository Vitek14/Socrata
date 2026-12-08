"""Document extraction: choosing a parser, a model path and an inference runner.

Two extractors are supported:

* **Docling** (the default) — layout and table models, text and structure.
* **MinerU** — a heavier pipeline that also handles formulas and complex
  layouts.  It runs in its own virtual environment, so it is invoked as a
  subprocess rather than imported.

Both accept a model directory and a device.  The device is resolved in order:
the user's choice, then whatever the machine actually offers, falling back to
CPU.  The resolution is reported so the UI can show what will really be used.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

EXTRACTORS = ("docling", "mineru")
DEVICES = ("auto", "cpu", "cuda", "vulkan")


def default_mineru_python() -> str:
    """Find MinerU's own Python, if it is installed.

    MinerU lives in a separate virtual environment, so it cannot be imported
    directly.  ``MINERU_PYTHON`` points at it; otherwise the usual names are
    tried, and the PATH is searched.
    """
    configured = os.environ.get("MINERU_PYTHON", "").strip()
    if configured:
        return configured

    import shutil

    for name in ("mineru", "python"):
        found = shutil.which(name)
        if found and "mineru" in found.lower():
            return found

    return ""


@dataclass
class DeviceInfo:
    """What the machine can actually run."""

    device: str = "cpu"
    available: list[str] = field(default_factory=list)
    cuda_available: bool = False
    cuda_devices: list[str] = field(default_factory=list)
    vulkan_available: bool = False
    torch_available: bool = False
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "device": self.device,
            "available": self.available,
            "cuda_available": self.cuda_available,
            "cuda_devices": self.cuda_devices,
            "vulkan_available": self.vulkan_available,
            "torch_available": self.torch_available,
            "detail": self.detail,
        }


@dataclass
class ExtractionConfig:
    extractor: str = "docling"
    model_path: str = ""
    device: str = "auto"
    mineru_tier: str = "standard"
    mineru_local: bool = True
    mineru_python: str = ""
    #: Ask docling to run its formula model and emit LaTeX.  Slower, and it
    #: downloads one more model, but it is the difference between a formula
    #: and "β 1 = 0 9 . , β 2 = 0 98 ." in the text.
    formula_enrichment: bool = False


# --------------------------------------------------------------------------
# Device detection
# --------------------------------------------------------------------------
def detect_devices() -> DeviceInfo:
    """Report which inference runners this machine offers."""
    info = DeviceInfo()
    info.available.append("cpu")

    try:
        import torch

        info.torch_available = True
        if torch.cuda.is_available():
            info.cuda_available = True
            info.available.append("cuda")
            try:
                for index in range(torch.cuda.device_count()):
                    info.cuda_devices.append(torch.cuda.get_device_name(index))
            except Exception:
                logger.debug("Could not list CUDA devices", exc_info=True)
        if getattr(torch.backends, "mps", None) is not None and torch.backends.mps.is_available():
            info.available.append("mps")
    except Exception:
        logger.debug("torch is not importable here", exc_info=True)

    # Vulkan is only reachable through llama.cpp, not through torch.
    info.vulkan_available = _vulkan_available()

    return info


def _vulkan_available() -> bool:
    """Look for a Vulkan loader.

    Vulkan is only reachable through llama.cpp, so the check looks at the
    llama.cpp build directory.  ``LLAMA_CPP_DIR`` points at it; otherwise the
    usual names are tried.
    """
    candidates: list[Path] = []

    configured = os.environ.get("LLAMA_CPP_DIR", "").strip()
    if configured:
        candidates.append(Path(configured))

    for name in ("llama.cpp", "llama-cpp"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found).parent)

    candidates.extend(
        [
            Path.cwd() / "llama.cpp",
            Path.home() / "llama.cpp",
            Path("/usr/local/lib"),
            Path("/usr/lib"),
        ]
    )

    for directory in candidates:
        try:
            if not directory.exists():
                continue
            for pattern in ("vulkan-1.dll", "libvulkan.so*", "vulkan-1.so*"):
                if list(directory.glob(pattern)):
                    return True
        except OSError:
            continue
    return False


def resolve_device(preferred: str) -> str:
    """Turn the user's preference into a device that actually works."""
    preferred = (preferred or "auto").lower()
    if preferred in ("cpu", "cuda", "vulkan", "mps"):
        if preferred == "cuda":
            info = detect_devices()
            return "cuda" if info.cuda_available else "cpu"
        if preferred == "vulkan":
            info = detect_devices()
            return "vulkan" if info.vulkan_available else "cpu"
        return preferred

    # "auto": prefer the GPU when there is one.
    info = detect_devices()
    if info.cuda_available:
        return "cuda"
    return "cpu"


# --------------------------------------------------------------------------
# Extraction
# --------------------------------------------------------------------------
@dataclass
class ExtractionResult:
    markdown: str
    images: list[dict[str, Any]] = field(default_factory=list)
    outline: list[dict[str, Any]] = field(default_factory=list)
    extractor: str = "docling"
    device: str = "cpu"
    model_path: str = ""
    warning: str = ""


def extract(
    pdf_path: Path,
    config: ExtractionConfig,
    media_dir: Path,
) -> ExtractionResult:
    """Parse a PDF with the configured extractor."""
    if config.extractor == "mineru":
        try:
            return _extract_mineru(pdf_path, config, media_dir)
        except Exception as exc:
            logger.warning("MinerU extraction failed, falling back to Docling", exc_info=True)
            fallback = ExtractionConfig(
                extractor="docling",
                model_path=config.model_path,
                device=config.device,
            )
            result = _extract_docling(pdf_path, fallback, media_dir)
            result.warning = f"MinerU failed ({exc}); used Docling instead."
            return result

    return _extract_docling(pdf_path, config, media_dir)


def _extract_docling(
    pdf_path: Path, config: ExtractionConfig, media_dir: Path
) -> ExtractionResult:
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import (
        AcceleratorDevice,
        PdfPipelineOptions,
    )
    from docling.document_converter import DocumentConverter, PdfFormatOption

    device = resolve_device(config.device)

    options = PdfPipelineOptions()
    if getattr(config, "formula_enrichment", False):
        options.do_formula_enrichment = True
    options.generate_page_images = True
    options.generate_picture_images = True
    options.images_scale = 2.0
    options.do_ocr = False
    options.do_table_structure = True

    # Docling's own cache, unless the user points at their own weights.
    if config.model_path:
        artifacts = Path(config.model_path)
        if artifacts.exists():
            options.artifacts_path = str(artifacts)

    options.accelerator_options.device = (
        AcceleratorDevice.CUDA
        if device == "cuda"
        else AcceleratorDevice.CPU
    )

    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )
    result = converter.convert(str(pdf_path))
    doc = result.document

    pages: list[dict[str, Any]] = []
    for page_number in range(1, len(doc.pages) + 1):
        try:
            text = doc.export_to_markdown(page_no=page_number)
        except Exception:
            text = ""
        pages.append({"page_number": page_number, "text": text})

    images: list[dict[str, Any]] = []
    media_dir.mkdir(parents=True, exist_ok=True)
    for number, picture in enumerate(doc.pictures, start=1):
        page_number = 1
        bbox: list[float] = []
        try:
            prov = picture.prov[0] if picture.prov else None
            if prov is not None:
                page_number = int(getattr(prov, "page_no", 1) or 1)
                box = prov.bbox
                if box is not None:
                    bbox = [float(box.l), float(box.t), float(box.r), float(box.b)]
        except Exception:
            logger.debug("Could not read picture metadata", exc_info=True)

        filename = f"image_{number:04d}.png"
        try:
            image = picture.get_image(doc)
            if image is None:
                continue
            image.save(media_dir / filename)
        except Exception:
            logger.warning("Could not save picture %s", filename, exc_info=True)
            continue

        caption = ""
        try:
            captions = picture.captions or []
            if captions:
                caption = captions[0].text
        except Exception:
            pass

        images.append(
            {
                "filename": filename,
                "page_number": page_number,
                "bbox": bbox,
                "caption": caption,
            }
        )

    from app.services.parser import build_outline_from_document

    outline = build_outline_from_document(doc)

    return ExtractionResult(
        markdown="\n\n".join(page["text"] for page in pages),
        images=images,
        outline=outline,
        extractor="docling",
        device=device,
        model_path=options.artifacts_path or "",
    )


def _extract_mineru(
    pdf_path: Path, config: ExtractionConfig, media_dir: Path
) -> ExtractionResult:
    """Run MinerU in its own virtual environment."""
    python = config.mineru_python or default_mineru_python()
    if not python:
        raise RuntimeError(
            "MinerU was not found. Set MINERU_PYTHON to the python.exe of "
            "MinerU's own environment, or install it and try again."
        )
    if not Path(python).exists():
        raise RuntimeError(f"MinerU's Python was not found at {python}")

    script = Path(__file__).resolve().parents[2] / "scripts" / "mineru_parse.py"
    if not script.exists():
        raise RuntimeError(f"The MinerU helper script is missing at {script}")

    output_dir = media_dir.parent / "mineru"
    output_dir.mkdir(parents=True, exist_ok=True)

    command = [
        python,
        str(script),
        # Absolute paths: the subprocess runs with a different working directory.
        str(pdf_path.resolve()),
        str(output_dir.resolve()),
        "--tier",
        config.mineru_tier,
    ]
    logger.info("Running MinerU: %s", " ".join(command))
    # MinerU prints UTF-8 on Windows, where the default codec is cp1251.
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=1800,
        cwd=str(output_dir),
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"MinerU exited with {completed.returncode}: "
            f"{(completed.stderr or completed.stdout or '')[-800:]}"
        )

    markdown = _read_mineru_markdown(output_dir)
    images = _collect_mineru_images(output_dir, media_dir)
    outline = _outline_from_markdown(markdown)

    return ExtractionResult(
        markdown=markdown,
        images=images,
        outline=outline,
        extractor="mineru",
        device=resolve_device(config.device),
        model_path=config.model_path,
    )


def _read_mineru_markdown(output_dir: Path) -> str:
    """MinerU writes the document markdown next to its output."""
    for name in ("document.md", "markdown.md"):
        path = output_dir / name
        if path.exists():
            try:
                text = path.read_text(encoding="utf-8", errors="replace").strip()
            except Exception:
                continue
            if text:
                return text
    return ""


def _collect_mineru_images(output_dir: Path, media_dir: Path) -> list[dict[str, Any]]:
    """Move MinerU's extracted images into the project's media folder."""
    media_dir.mkdir(parents=True, exist_ok=True)
    images: list[dict[str, Any]] = []
    image_dir = output_dir / "images"
    if not image_dir.exists():
        return images

    for number, path in enumerate(sorted(image_dir.iterdir()), start=1):
        if not path.is_file():
            continue
        filename = f"image_{number:04d}{path.suffix}"
        try:
            shutil.copy2(path, media_dir / filename)
        except Exception:
            logger.warning("Could not copy MinerU image %s", path, exc_info=True)
            continue
        images.append({"filename": filename, "page_number": 0, "bbox": [], "caption": ""})
    return images


def _outline_from_markdown(markdown: str) -> list[dict[str, Any]]:
    """Headings from MinerU's markdown, with page numbers guessed from order."""
    import re

    outline: list[dict[str, Any]] = []
    for line in markdown.splitlines():
        match = re.match(r"^(#{1,6})\s+(.*)$", line.strip())
        if not match:
            continue
        title = match.group(2).strip()
        if not title:
            continue
        outline.append({"title": title, "level": len(match.group(1)), "page": 0})
    return outline


def mineru_available(python: str = "") -> bool:
    """Whether MinerU's own environment can be reached from here."""
    return bool(python) and Path(python).exists()
