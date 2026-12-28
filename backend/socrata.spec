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
import sys
import sysconfig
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
    # Docling fetches its model weights through this, and only imports it
    # inside the download function, so PyInstaller cannot see it.
    "huggingface_hub",
    "huggingface_hub.utils",
    "huggingface_hub.utils.tqdm",
    # huggingface_hub reaches for this lazily; leaving it out made the
    # download fail in the frozen build with "No module named
    # 'unittest.mock'" rather than anything useful.
    "unittest",
    "unittest.mock",
    # pandas is imported by part of docling's model layer; it is bundled,
    # not excluded, for the same reason.
    "pandas",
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

    # pandas is here on purpose: docling's layout model imports it, and
    # leaving it out made "download the models" fail with
    # "No module named 'pandas'" in the frozen build.
    "grpc",
    "grpc_tools",
    "scipy.stats",

    "sklearn.datasets",
    "torchtext",
    "sentencepiece",
    "PIL.ImageQt",
]

# Data files the packages need at runtime.
DATAS = [(str(ROOT / "scripts" / "mineru_parse.py"), "scripts")]
UV = Path(sysconfig.get_path("scripts")) / ("uv.exe" if sys.platform == "win32" else "uv")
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
    binaries=[(str(UV), ".")],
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

# Two shapes are possible.
#
# The one-folder build leaves the libraries beside the executable, in an
# ``_internal`` folder.  It starts quickly, but some of them carry a
# hashed name — libwebp-51b0b3f7.so.7.2.0, for instance — and the
# AppImage tools cannot resolve those.
#
# The one-file build puts everything inside the executable, so the
# tools only see one binary linking against the ordinary system
# libraries.  The Linux build uses that one; it starts a little more
# slowly, because the files are unpacked at startup.
ONEFILE = os.environ.get("SOCRATA_ONEFILE", "").strip() not in ("", "0", "false")

if ONEFILE:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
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
else:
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
