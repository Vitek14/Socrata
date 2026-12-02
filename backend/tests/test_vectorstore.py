"""Unit tests for chunking and the vector index (no LLM needed)."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import vectorstore  # noqa: E402

failures: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    print(f"[{'PASS' if condition else 'FAIL'}] {label}{(' — ' + detail) if detail else ''}")
    if not condition:
        failures.append(label)


def test_split_text() -> None:
    # Short paragraphs merge into a single chunk: chunks are sized for
    # retrieval, not for mirroring the source's paragraph breaks.
    chunks = vectorstore.split_text("First para.\n\nSecond para.\n\nThird para.")
    check("short paragraphs merge", len(chunks) == 1, str(len(chunks)))
    check(
        "merged chunk keeps the text",
        "First para." in chunks[0] and "Third para." in chunks[0],
    )

    # A chapter larger than the limit is split into several chunks.
    big = "\n\n".join(f"Paragraph {i}. " + "word " * 60 for i in range(12))
    pieces = vectorstore.split_text(big, chunk_chars=500, overlap=50)
    check("large text splits", len(pieces) > 1, str(len(pieces)))

    check("empty text", vectorstore.split_text("") == [])
    check("whitespace only", vectorstore.split_text("   \n\n  ") == [])

    long_paragraph = "Sentence one. " * 400
    pieces = vectorstore.split_text(long_paragraph, chunk_chars=500)
    check(
        "long paragraph split on sentences",
        len(pieces) > 1,
        f"{len(pieces)} pieces",
    )
    check(
        "pieces respect the limit",
        all(len(p) <= 700 for p in pieces),
        f"max={max(len(p) for p in pieces)}",
    )


def test_overlap() -> None:
    text = "\n\n".join(f"Paragraph number {i} with some filler text." for i in range(10))
    chunks = vectorstore.split_text(text, chunk_chars=200, overlap=60)
    check("multiple chunks", len(chunks) > 1, str(len(chunks)))
    check(
        "consecutive chunks overlap",
        chunks[0][-30:] in chunks[1] or chunks[1][:30] in chunks[0],
    )


def test_index_and_query() -> None:
    storage = Path(tempfile.mkdtemp(prefix="socrata-chroma-"))

    chapters = [
        {
            "id": 1,
            "index": 0,
            "title": "Scaled Dot-Product Attention",
            "start_page": 4,
            "end_page": 5,
            "text": (
                "The scaled dot-product attention computes scores by taking the dot "
                "product of the query and key vectors, then dividing by the square "
                "root of the key dimension to counteract large gradients.\n\n"
                "Multi-head attention runs several such attention operations in "
                "parallel, each with its own projection matrices, and concatenates "
                "the results before a final linear projection.\n\n"
                "Positional encoding injects information about the absolute or "
                "relative position of a token into its representation, because the "
                "attention mechanism itself is permutation invariant.\n\n"
                "The Transformer encoder stack repeats a multi-head self-attention "
                "sub-layer and a position-wise feed-forward sub-layer, each wrapped "
                "in a residual connection and followed by layer normalisation."
            ),
        },
        {
            "id": 2,
            "index": 1,
            "title": "Training",
            "start_page": 7,
            "end_page": 8,
            "text": (
                "Training used the Adam optimiser with a warmup schedule over "
                "400,000 steps and a dropout rate of 0.1 applied to the output of "
                "each sub-layer.\n\n"
                "The batch size was 25000 source tokens and 25000 target tokens, "
                "distributed across eight NVIDIA P100 GPUs.\n\n"
                "Regularisation included label smoothing and residual dropout."
            ),
        },
    ]

    count = vectorstore.index_project(storage, 1, chapters)
    check("index built", count > 0, f"{count} chunks")
    check("collection counted", vectorstore.chunk_count(storage, 1) == count)

    results = vectorstore.query(
        storage, 1, "how is the scaling factor derived?", top_k=3
    )
    check("query returns results", len(results) > 0, str(len(results)))
    if results:
        top = results[0]
        check(
            "top hit is about attention",
            "scaled" in top.text.lower() or "attention" in top.text.lower(),
            top.text[:70],
        )
        check("metadata attached", top.chapter_title != "", top.chapter_title)
        check("score in range", 0.0 <= top.score <= 1.0, str(top.score))

    scoped = vectorstore.query(
        storage, 1, "dropout and optimisers", top_k=3, chapter_ids=[2]
    )
    check(
        "chapter filter applied",
        all(c.chapter_id == 2 for c in scoped),
        str([c.chapter_id for c in scoped]),
    )

    empty = vectorstore.query(storage, 99, "anything")
    check("unknown project returns nothing", empty == [])

    vectorstore.delete_project(storage, 1)
    check("collection deleted", vectorstore.chunk_count(storage, 1) == 0)


if __name__ == "__main__":
    test_split_text()
    test_overlap()
    test_index_and_query()
    print()
    if failures:
        print(f"{len(failures)} FAILURES: {failures}")
        raise SystemExit(1)
    print("All vector store tests passed.")
