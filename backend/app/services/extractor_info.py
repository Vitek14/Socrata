"""Where the extractors keep their models, and how to get them.

The two extractors cache their weights in their own way:

* **Docling** downloads its layout and table models from Hugging Face into
  ``~/.cache/docling/models`` (or the directory given by ``artifacts_path``).
* **MinerU** keeps its models wherever its own configuration says, usually
  under ``~/.mineru/models``.

This module reports the paths that are actually in use, whether the weights
are there, and where to get them if they are not.
"""

from __future__ import annotations

import logging
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Where each extractor publishes its weights.
EXTRACTOR_SOURCES: dict[str, dict[str, Any]] = {
    "docling": {
        "label": "Docling",
        "homepage": "https://github.com/docling-project/docling",
        "models_page": "https://huggingface.co/ds4sd/docling-models",
        "install": "pip install docling",
        # The models are fetched automatically on the first run.
        "note": (
            "Docling downloads its layout and table models automatically the "
            "first time it reads a document."
        ),
    },
    "mineru": {
        "label": "MinerU",
        "homepage": "https://github.com/opendatalab/MinerU",
        "models_page": "https://huggingface.co/opendatalab",
        "install": "pip install -U 'mineru[core]'",
        "note": (
            "MinerU downloads its models on the first run. Keep it in its own "
            "virtual environment, and point MINERU_PYTHON at it."
        ),
    },
}


@dataclass
class ExtractorInfo:
    extractor: str
    label: str
    installed: bool = False
    model_path: str = ""
    model_path_exists: bool = False
    cache_dir: str = ""
    models_present: bool = False
    detail: str = ""
    install: str = ""
    homepage: str = ""
    models_page: str = ""
    note: str = ""
    extras: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "extractor": self.extractor,
            "label": self.label,
            "installed": self.installed,
            "model_path": self.model_path,
            "model_path_exists": self.model_path_exists,
            "cache_dir": self.cache_dir,
            "models_present": self.models_present,
            "detail": self.detail,
            "install": self.install,
            "homepage": self.homepage,
            "models_page": self.models_page,
            "note": self.note,
            "extras": self.extras,
        }


def _home() -> Path:
    return Path(os.path.expanduser("~"))


def docling_cache_dir() -> Path:
    """Where Docling keeps its downloaded models."""
    configured = os.environ.get("DOCLING_ARTIFACTS_PATH", "").strip()
    if configured:
        return Path(configured)
    return _home() / ".cache" / "docling" / "models"


def mineru_cache_dir() -> Path:
    """Where MinerU keeps its downloaded models."""
    configured = os.environ.get("MINERU_MODEL_DIR", "").strip()
    if configured:
        return Path(configured)
    return _home() / ".mineru" / "models"


def _has_models(directory: Path) -> bool:
    try:
        if not directory.exists():
            return False
        # Any model file or a nested model folder counts.
        for pattern in ("*.onnx", "*.safetensors", "*.bin", "*.pt"):
            if next(directory.rglob(pattern), None) is not None:
                return True
        return any(
            child.is_dir() and any(child.iterdir()) for child in directory.iterdir()
        )
    except OSError:
        return False


def describe(
    extractor: str,
    model_path: str = "",
    mineru_python: str = "",
) -> ExtractorInfo:
    """Describe where an extractor's models live and whether they are there."""
    source = EXTRACTOR_SOURCES.get(extractor, EXTRACTOR_SOURCES["docling"])
    info = ExtractorInfo(
        extractor=extractor,
        label=source["label"],
        install=source["install"],
        homepage=source["homepage"],
        models_page=source["models_page"],
        note=source["note"],
    )

    if extractor == "mineru":
        info.installed = bool(mineru_python) and Path(mineru_python).exists()
        info.cache_dir = str(mineru_cache_dir())
        if not info.installed:
            info.detail = (
                "MinerU was not found. Install it in its own environment and "
                "point MINERU_PYTHON at its python.exe."
            )
    else:
        try:
            import docling  # noqa: F401

            info.installed = True
        except Exception:
            info.installed = False
            info.detail = "Docling is not installed in this environment."
        info.cache_dir = str(docling_cache_dir())

    info.model_path = model_path
    info.model_path_exists = bool(model_path) and Path(model_path).exists()
    if model_path:
        # The user pointed at their own weights.
        info.models_present = _has_models(Path(model_path))
    else:
        info.models_present = _has_models(Path(info.cache_dir))

    if info.installed and not info.models_present and not info.detail:
        info.detail = (
            "The models have not been downloaded yet. They are fetched "
            "automatically on the first run."
        )

    return info


def all_extractors(
    model_path: str = "",
    mineru_python: str = "",
) -> list[ExtractorInfo]:
    """Describe every extractor."""
    return [
        describe("docling", model_path, mineru_python),
        describe("mineru", model_path, mineru_python),
    ]
