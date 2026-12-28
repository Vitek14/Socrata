"""Document extraction: choosing a parser, a model path and an inference runner.

Layout-aware extractors (the built-in PDF text path lives in parser.py):

* **Docling** (the default) — layout and table models, text and structure.
* **MinerU** — a heavier pipeline that also handles formulas and complex
  layouts.  It runs in its own virtual environment, so it is invoked as a
  subprocess rather than imported.

Docling uses the backend's torch installation, whereas MinerU selects its
own ONNX provider independently.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

EXTRACTORS = ("docling", "mineru", "pymupdf")
DEVICES = ("auto", "cpu", "cuda", "vulkan")


def default_mineru_python() -> str:
    """Find MinerU's own Python, if it is installed.

    MinerU lives in a separate virtual environment, so it cannot be imported
    directly.  ``MINERU_PYTHON`` points at it; otherwise the usual names are
    tried, and the PATH is searched.
    """
    from app.services import mineru

    return mineru.interpreter()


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
    mineru_tier: str = "flash"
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
    pages: dict[int, str]

    @property
    def markdown(self) -> str:
        return "\n\n".join(self.pages[n] for n in sorted(self.pages))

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
            # A MinerU model directory is not a Docling artifacts directory.
            fallback = ExtractionConfig(device=config.device, formula_enrichment=config.formula_enrichment)
            try:
                result = _extract_docling(pdf_path, fallback, media_dir)
            except Exception as second:
                raise RuntimeError(f"MinerU: {exc}; Docling: {second}") from second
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
    options.generate_page_images = False
    options.generate_picture_images = True
    options.images_scale = 1.5
    options.do_ocr = False
    options.do_table_structure = True

    from app.services import extractor_info

    # The Settings downloader writes a local artifacts tree. With no explicit
    # path Docling would otherwise download the same weights into the HF cache.
    artifacts = Path(config.model_path).expanduser() if config.model_path else extractor_info.docling_cache_dir()
    if config.model_path or extractor_info.has_docling_models(artifacts):
        if not artifacts.is_dir():
            raise ValueError(f"Docling model directory not found: {artifacts}. Download models in Settings.")
        if options.do_formula_enrichment and not (artifacts / "ds4sd--CodeFormula").is_dir():
            from docling.models.code_formula_model import CodeFormulaModel

            CodeFormulaModel.download_models(local_dir=artifacts / "ds4sd--CodeFormula")
        options.artifacts_path = str(artifacts)

    options.accelerator_options.device = (
        AcceleratorDevice.CUDA
        if device == "cuda"
        else AcceleratorDevice.CPU
    )

    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )
    import fitz
    from app.services.parser import build_outline_from_document

    from io import BytesIO
    from docling.datamodel.base_models import DocumentStream

    output = ExtractionResult(pages={}, device=device, model_path=str(options.artifacts_path or ""))
    media_dir.mkdir(parents=True, exist_ok=True)
    # Docling 2.26 indexes figures by absolute page number even with page_range.
    # Give it self-contained batches to bound bitmap memory without that crash.
    with fitz.open(pdf_path) as source:
        for offset in range(0, len(source), 24):
            size = min(24, len(source) - offset)
            if len(source) <= 24:
                batch = str(pdf_path)
            else:
                with fitz.open() as part:
                    part.insert_pdf(source, from_page=offset, to_page=offset + size - 1)
                    batch = DocumentStream(name=f"batch-{offset}.pdf", stream=BytesIO(part.tobytes()))
            doc = converter.convert(batch).document
            for number in range(1, size + 1):
                try:
                    output.pages[offset + number] = doc.export_to_markdown(page_no=number)
                except Exception:
                    logger.warning("Docling export failed on page %d", offset + number, exc_info=True)
            for heading in build_outline_from_document(doc):
                heading["page"] += offset
                output.outline.append(heading)
            _save_pictures(doc, output.images, media_dir, offset)
            del doc
    return output


def _save_pictures(doc: Any, images: list[dict[str, Any]], media_dir: Path, offset: int) -> None:
    for picture in doc.pictures:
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

        filename = f"image_{len(images) + 1:04d}.png"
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
            caption = picture.caption_text(doc) or ""
        except Exception:
            pass

        images.append(
            {
                "filename": filename,
                "page_number": offset + page_number,
                "bbox": bbox,
                "caption": caption,
            }
        )


def _extract_mineru(
    pdf_path: Path, config: ExtractionConfig, media_dir: Path
) -> ExtractionResult:
    """Run MinerU in its own virtual environment."""
    python = config.mineru_python or default_mineru_python()
    if not python:
        raise RuntimeError(
            "MinerU was not found. Install it in Settings → Document extraction."
        )
    from app.services import mineru

    if not Path(python).is_file():
        raise RuntimeError("MinerU is missing. Install it in Settings → Document extraction.")
    models = Path(config.model_path).expanduser() if config.model_path else mineru.model_dir()
    env = mineru.environment()
    env.update(MINERU_MODEL_BASE_DIR=str(models.absolute()),
               HF_HOME=str(mineru.root() / "hf-cache"), HF_HUB_DISABLE_XET="1")
    # The standalone ONNX runtime selects its own accelerator, not backend torch.
    device = {"cpu": "cpu", "cuda": "gpu"}.get(config.device, "auto")
    env["MINERU_MODEL_ONNX_DEVICE"] = device
    if device == "cpu":
        env["MINERU_DEVICE_MODE"] = "cpu"
    media_dir.mkdir(parents=True, exist_ok=True)
    # Each invocation gets its own directory, even when uploads overlap.
    with tempfile.TemporaryDirectory(dir=media_dir.parent) as temp:
        mineru.run([python, "-I", str(mineru.HELPER), str(pdf_path.resolve()),
                    temp, "--tier", config.mineru_tier], env, 3600)
        data = json.loads((Path(temp) / "manifest.json").read_text(encoding="utf-8"))
        pages = {int(n): text for n, text in data["pages"].items()}
        if not any(t.strip() for t in pages.values()):
            raise ValueError("MinerU returned no readable text")
        for image in data["images"]:
            name = Path(image["filename"]).name
            shutil.copyfile(Path(temp) / name, media_dir / name)
    return ExtractionResult(pages=pages, images=data["images"], extractor="mineru",
                            device=device, model_path=str(models))


def mineru_available(python: str = "") -> bool:
    """Whether MinerU's own environment can be reached from here."""
    from app.services import mineru

    return mineru.probe(python)[0]
