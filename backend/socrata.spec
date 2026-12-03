# PyInstaller specification for the Socrata backend.
#
# The result is a self-contained backend that the desktop app runs as a
# sidecar: no Python installation needed.
#
# Two things are deliberately left out:
#
#   * torch and torchvision, and
#   * the CUDA runtime libraries.
#
# They are installed at runtime instead, into the app's own folder, by
# app.services.runtime.  That keeps the installer small and lets a user
# pick the build that matches their GPU.

import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).resolve()
# The spec lives in backend/, so run.py is right here.
ENTRY = ROOT / "run.py"

# The packages the backend imports lazily, so PyInstaller cannot see them.
HIDDEN_IMPORTS = [
    # Docling pulls its models in through these.
    "docling_ibm_models",
    "docling_ibm_models.layoutmodel.layout_predictor",
    "docling_ibm_models.tableformer.data_management.tf_predictor",
    "docling_ibm_models.tableformer_v2.model",
    "docling_ibm_models.reading_order.reading_order_rb",
    "docling_ibm_models.document_figure_classifier_model.document_figure_classifier_predictor",
    "docling.models.rapid_ocr_model",
    "docling.models.hf_vlm_model",
    "docling.models.ocr_mac_model",
    "docling.models.tesseract_ocr_model",
    "docling.models.code_formula_model",
    "docling.models.picture_description_vlm_model",
    # The embedding model and the vector store.
    "chromadb",
    "chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2",
    "onnxruntime",
    # Backends for the databases.
    "sqlalchemy.dialects.postgresql",
    "psycopg2",
    "psycopg",
    "alembic",
    # The LLM providers.
    "openai",
    "httpx",
    "httpcore",
    # The rest.
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
    "sqlmodel",
    "fastapi",
    "multipart",
    "PIL",
    "pymupdf",
    "fitz",
    "cv2",
    "numpy",
    # certifi carries the certificate bundle for the package indexes.
    "certifi",
    # packaging reads the requirement markers in the wheel metadata.
    "packaging",
    "packaging.requirements",
    "packaging.markers",
    "packaging.specifiers",
    "packaging.version",
    "packaging.utils",
]

# Everything that pulls in the GPU.  These are installed at runtime.
EXCLUDED = [
    "torch",
    "torchvision",
    "triton",
    "nvidia",
    "tensorboard",
    "IPython",
    "jupyter",
    "notebook",
    "pytest",
    "tkinter",
    "matplotlib",
    # The app never reaches for these; they are pulled in by the
    # libraries it does use, and they are large.

    "pandas",
    "pandas._libs",
    "grpc",
    "grpc_tools",
    "scipy.stats",

    "sklearn.datasets",
    "torchtext",
    "sentencepiece",
    "PIL.ImageQt",
]

# Data files the packages need at runtime.
DATAS = []
for package in (
    "docling",
    "docling_core",
    "docling_ibm_models",
    "docling_parse",
    "chromadb",
    "numpy",
    "pymupdf",
    "rapidocr_onnxruntime",
    "cv2",
    "certifi",
):
    try:
        DATAS += collect_data_files(package)
    except Exception:
        # A package that is not installed is not a problem.
        pass

a = Analysis(
    [str(ENTRY)],
    pathex=[str(ROOT)],
    binaries=[],
    datas=DATAS,
    hiddenimports=HIDDEN_IMPORTS,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDED,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="socrata-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="socrata-backend",
)
