"""Where the extractors keep their models, and how to get them.

The two extractors cache their weights in their own way:

* **Docling** downloads its layout and table models from Hugging Face into
  ``~/.cache/docling/models`` (or the directory given by ``artifacts_path``).
* **MinerU** uses ``<library>/mineru/models`` for managed installations.

This module reports the paths that are actually in use, whether the weights
are there, and where to get them if they are not.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.services import mineru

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
        "install": f"mineru=={mineru.VERSION}",
        "note": (
            "Install MinerU in Settings. It downloads models on first use."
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
    if root := os.getenv("SOCRATA_MODEL_DIR"):
        return Path(root) / "docling"
    return _home() / ".cache" / "docling" / "models"


def mineru_cache_dir() -> Path:
    """Where MinerU keeps its downloaded models."""
    return mineru.model_dir()


def has_docling_models(directory: Path) -> bool:
    # Match the two layouts supported by Docling, not unrelated files or
    # partial downloads in a Hugging Face cache.
    repo = directory / "ds4sd--docling-models"
    artifacts = (repo if repo.is_dir() else directory) / "model_artifacts"
    try:
        return all(any(p.suffix in {".safetensors", ".bin", ".pt"} for p in (artifacts / name).rglob("*"))
                   for name in ("layout", "tableformer"))
    except OSError:
        return False


def _hf_docling_cache() -> Path | None:
    """Docling's automatic downloader keeps each model revision in the HF cache."""
    try:
        from huggingface_hub import try_to_load_from_cache

        layout = try_to_load_from_cache("ds4sd/docling-models", "model_artifacts/layout/model.safetensors",
                                        revision="v2.1.0")
        table = try_to_load_from_cache("ds4sd/docling-models",
                                       "model_artifacts/tableformer/accurate/tableformer_accurate.safetensors",
                                       revision="v2.2.0")
        if isinstance(layout, str) and isinstance(table, str):
            return Path(layout).parents[4]
    except (ImportError, OSError):
        pass
    return None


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
        info.installed, info.detail = mineru.probe(mineru_python)
        info.cache_dir = str(mineru_cache_dir())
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
    directory = Path(model_path or info.cache_dir).expanduser()
    if extractor == "mineru":
        info.models_present = any(directory.rglob("*.onnx"))
    else:
        info.models_present = has_docling_models(directory)
        if not info.models_present and not model_path and not os.getenv("DOCLING_ARTIFACTS_PATH"):
            cached = _hf_docling_cache()
            if cached:
                info.cache_dir, info.models_present = str(cached), True

    if info.installed and not info.models_present and not info.detail:
        info.detail = (
            "The models have not been downloaded yet. They are fetched "
            "automatically on the first run."
        )

    return info


def all_extractors(
    model_path: str = "",
    mineru_python: str = "",
    mineru_model_path: str = "",
) -> list[ExtractorInfo]:
    """Describe every extractor."""
    return [
        describe("docling", model_path, mineru_python),
        describe("mineru", mineru_model_path, mineru_python),
    ]
