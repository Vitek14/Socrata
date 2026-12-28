"""Vector index over the parsed document, backed by Chroma.

Chroma runs in-process with a persistent directory inside the storage volume,
so there is no extra service to run.  The index is built once per project
after parsing, and the Socratic dialogue retrieves the passages relevant to
the student's answer instead of sending a truncated chapter.
"""

from __future__ import annotations

import logging
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# A chunk is roughly a paragraph pair.  Sized so a retrieved passage fits
# comfortably in a small local model's context.
DEFAULT_CHUNK_CHARS = 1200
DEFAULT_CHUNK_OVERLAP = 150

_collection_lock = threading.Lock()
_client = None
_client_path: Path | None = None


@dataclass
class RetrievedChunk:
    text: str
    chapter_id: int | None
    chapter_title: str
    page_start: int
    page_end: int
    score: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "chapter_id": self.chapter_id,
            "chapter_title": self.chapter_title,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "score": round(self.score, 4),
        }


def _index_root(storage_dir: Path) -> Path:
    return storage_dir / "chroma"


def get_client(storage_dir: Path):
    """Return the Chroma client, creating the persistent store on first use."""
    global _client, _client_path

    root = _index_root(storage_dir)
    with _collection_lock:
        if _client is not None and _client_path == root:
            return _client

        try:
            import chromadb
            from chromadb.config import Settings as ChromaSettings

            if model_root := os.getenv("SOCRATA_MODEL_DIR"):
                # Chroma's built-in embedder otherwise hardcodes ~/.cache/chroma.
                from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import ONNXMiniLM_L6_V2

                ONNXMiniLM_L6_V2.DOWNLOAD_PATH = Path(model_root) / "chroma" / ONNXMiniLM_L6_V2.MODEL_NAME
        except ImportError:  # pragma: no cover - optional dependency
            logger.warning("chromadb is not installed; vector search is unavailable")
            return None

        root.mkdir(parents=True, exist_ok=True)
        _client = chromadb.PersistentClient(
            path=str(root),
            settings=ChromaSettings(anonymized_telemetry=False, allow_reset=True),
        )
        _client_path = root
        return _client


def reset_client() -> None:
    """Drop the cached client (used after settings change / in tests)."""
    global _client, _client_path
    with _collection_lock:
        _client = None
        _client_path = None


# --------------------------------------------------------------------------
# Chunking
# --------------------------------------------------------------------------
def split_text(
    text: str,
    chunk_chars: int = DEFAULT_CHUNK_CHARS,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[str]:
    """Split text into overlapping chunks on paragraph boundaries.

    Long paragraphs are cut on sentence boundaries so a chunk never starts or
    ends mid-sentence.
    """
    text = (text or "").strip()
    if not text:
        return []

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if not paragraphs:
        return []

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    def flush() -> None:
        nonlocal current, current_len
        if not current:
            return
        chunk = "\n\n".join(current).strip()
        if chunk:
            chunks.append(chunk)
        if overlap > 0 and current:
            # Carry the tail of the previous chunk for context.
            tail: list[str] = []
            tail_len = 0
            for paragraph in reversed(current):
                if tail_len + len(paragraph) > overlap:
                    break
                tail.insert(0, paragraph)
                tail_len += len(paragraph) + 2
            current = tail
            current_len = tail_len
        else:
            current = []
            current_len = 0

    for paragraph in paragraphs:
        if len(paragraph) > chunk_chars:
            flush()
            for piece in _split_long_paragraph(paragraph, chunk_chars):
                chunks.append(piece)
            continue

        if current_len + len(paragraph) + 2 > chunk_chars and current:
            flush()

        current.append(paragraph)
        current_len += len(paragraph) + 2

    if current:
        chunk = "\n\n".join(current).strip()
        if chunk:
            chunks.append(chunk)

    return chunks


def _split_long_paragraph(paragraph: str, chunk_chars: int) -> list[str]:
    """Cut a long paragraph on sentence boundaries."""
    sentences = re.split(r"(?<=[.!?])\s+", paragraph)
    pieces: list[str] = []
    current = ""
    for sentence in sentences:
        if len(sentence) > chunk_chars:
            if current:
                pieces.append(current.strip())
                current = ""
            for start in range(0, len(sentence), chunk_chars):
                pieces.append(sentence[start : start + chunk_chars].strip())
            continue
        if current and len(current) + len(sentence) + 1 > chunk_chars:
            pieces.append(current.strip())
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        pieces.append(current.strip())
    return [p for p in pieces if p]


# --------------------------------------------------------------------------
# Indexing
# --------------------------------------------------------------------------
def collection_name(project_id: int) -> str:
    return f"project_{project_id}"


def index_project(
    storage_dir: Path,
    project_id: int,
    chapters: list[dict[str, Any]],
    embedding_model: str = "default",
) -> int:
    """Embed and store every chapter of a project.  Returns the chunk count."""
    client = get_client(storage_dir)
    if client is None:
        return 0

    name = collection_name(project_id)
    try:
        client.delete_collection(name)
    except Exception:
        pass

    documents: list[str] = []
    metadatas: list[dict[str, Any]] = []
    ids: list[str] = []

    for chapter in chapters:
        chapter_id = chapter.get("id")
        title = chapter.get("title", "")
        start_page = int(chapter.get("start_page", 0) or 0)
        end_page = int(chapter.get("end_page", 0) or 0)
        for number, chunk in enumerate(
            split_text(chapter.get("text", ""), DEFAULT_CHUNK_CHARS, DEFAULT_CHUNK_OVERLAP)
        ):
            documents.append(chunk)
            metadatas.append(
                {
                    "chapter_id": int(chapter_id) if chapter_id is not None else 0,
                    "chapter_title": title,
                    "chapter_index": int(chapter.get("index", 0) or 0),
                    "page_start": start_page,
                    "page_end": end_page,
                    "chunk": number,
                }
            )
            ids.append(f"c{chapter_id}-n{number}")

    if not documents:
        return 0

    collection = client.create_collection(
        name=name,
        metadata={
            "hnsw:space": "cosine",
            "embedding_model": embedding_model,
        },
    )
    collection.add(documents=documents, metadatas=metadatas, ids=ids)
    logger.info(
        "Indexed project %s: %s chunks across %s chapters",
        project_id,
        len(documents),
        len(chapters),
    )
    return len(documents)


def delete_project(storage_dir: Path, project_id: int) -> None:
    if not _index_root(storage_dir).exists():
        return
    client = get_client(storage_dir)
    if client is None:
        return
    try:
        client.delete_collection(collection_name(project_id))
    except Exception:
        logger.debug("No vector collection for project %s", project_id, exc_info=True)


def chunk_count(storage_dir: Path, project_id: int) -> int:
    client = get_client(storage_dir)
    if client is None:
        return 0
    try:
        return client.get_collection(collection_name(project_id)).count()
    except Exception:
        return 0


# --------------------------------------------------------------------------
# Retrieval
# --------------------------------------------------------------------------
def query(
    storage_dir: Path,
    project_id: int,
    text: str,
    top_k: int = 6,
    chapter_ids: list[int] | None = None,
) -> list[RetrievedChunk]:
    """Retrieve the passages most relevant to ``text``.

    When ``chapter_ids`` is given the search is restricted to those chapters,
    so the tutor only sees material from the session being studied.
    """
    if not _index_root(storage_dir).exists():
        return []
    client = get_client(storage_dir)
    if client is None:
        return []

    try:
        collection = client.get_collection(collection_name(project_id))
    except Exception:
        logger.debug("No vector collection for project %s", project_id, exc_info=True)
        return []

    if collection.count() == 0:
        return []

    where: dict[str, Any] | None = None
    if chapter_ids:
        where = {"chapter_id": {"$in": [int(c) for c in chapter_ids]}}

    try:
        result = collection.query(
            query_texts=[text],
            n_results=max(1, int(top_k)),
            where=where,
        )
    except Exception:
        logger.warning("Vector query failed", exc_info=True)
        return []

    documents = (result.get("documents") or [[]])[0]
    metadatas = (result.get("metadatas") or [[]])[0]
    distances = (result.get("distances") or [[]])[0]

    chunks: list[RetrievedChunk] = []
    for index, document in enumerate(documents):
        metadata = metadatas[index] if index < len(metadatas) else {}
        distance = distances[index] if index < len(distances) else 1.0
        chunks.append(
            RetrievedChunk(
                text=document,
                chapter_id=metadata.get("chapter_id"),
                chapter_title=metadata.get("chapter_title", ""),
                page_start=int(metadata.get("page_start", 0) or 0),
                page_end=int(metadata.get("page_end", 0) or 0),
                # Cosine distance -> similarity in [0, 1].
                score=max(0.0, 1.0 - float(distance)),
            )
        )
    return chunks
