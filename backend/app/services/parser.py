"""PDF parsing and chapter segmentation.

The heavy lifting lives in ``services/extraction.py``: it picks the extractor
(Docling or MinerU), the model directory and the inference runner.  This
module turns the extracted document into the structure the app stores:
per-page text, images and a chapter outline.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

MAX_HEADING_LEN = 120

# Docling label -> outline level.  Lower level == closer to the top.
HEADING_LABELS = {
    "title": 1,
    "section_header": 2,
    "page_header": 3,
}


@dataclass
class ParsedPage:
    page_number: int
    text: str
    width: float = 0.0
    height: float = 0.0


@dataclass
class ParsedImage:
    page_number: int
    path: str
    bbox: list[float] = field(default_factory=list)
    caption: str = ""


@dataclass
class ParsedDocument:
    pages: list[ParsedPage] = field(default_factory=list)
    images: list[ParsedImage] = field(default_factory=list)
    outline: list[dict[str, Any]] = field(default_factory=list)
    extractor: str = "docling"
    device: str = "cpu"
    model_path: str = ""
    warning: str = ""

    @property
    def page_count(self) -> int:
        return len(self.pages)


# --------------------------------------------------------------------------
# Outline
# --------------------------------------------------------------------------
def build_outline_from_document(doc: Any) -> list[dict[str, Any]]:
    """Collect headings from a Docling document."""
    outline: list[dict[str, Any]] = []
    try:
        for item in doc.texts:
            label = str(getattr(item, "label", "") or "")
            if label not in HEADING_LABELS:
                continue
            text = (getattr(item, "text", "") or "").strip()
            if not text or len(text) > MAX_HEADING_LEN:
                continue
            page = _page_of_prov(item)
            if page is None:
                continue
            outline.append(
                {"title": text, "level": HEADING_LABELS[label], "page": page}
            )
    except Exception:  # pragma: no cover - defensive
        logger.debug("Heading extraction failed", exc_info=True)
    return outline


def _page_of_prov(item: Any) -> int | None:
    try:
        prov = item.prov[0] if item.prov else None
        if prov is not None:
            return int(getattr(prov, "page_no", 1) or 1)
    except Exception:  # pragma: no cover - defensive
        pass
    return None


def _outline_from_text(pages: list[ParsedPage]) -> list[dict[str, Any]]:
    """Heuristic outline built from markdown headings in page text."""
    outline: list[dict[str, Any]] = []
    for page in pages:
        for line in page.text.splitlines():
            stripped = line.strip()
            if not stripped or len(stripped) > MAX_HEADING_LEN:
                continue
            markdown = re.match(r"^(#{1,6})\s+(.*)$", stripped)
            if markdown:
                outline.append(
                    {
                        "title": markdown.group(2).strip(),
                        "level": len(markdown.group(1)),
                        "page": page.page_number,
                    }
                )
                continue
            if re.match(r"^(\d+\.|[A-Z]\.)\s+\S", stripped) and len(stripped.split()) <= 12:
                outline.append({"title": stripped, "level": 2, "page": page.page_number})
    return outline


# --------------------------------------------------------------------------
# PyMuPDF fallback
# --------------------------------------------------------------------------
def _run_pymupdf(pdf_path: Path, media_dir: Path) -> ParsedDocument:
    """Last-resort parser, used when every extractor fails."""
    import fitz  # PyMuPDF

    parsed = ParsedDocument()
    media_dir.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(str(pdf_path))
    counter = 0
    for index, page in enumerate(doc, start=1):
        text = page.get_text("text")
        parsed.pages.append(
            ParsedPage(
                page_number=index,
                text=text,
                width=float(page.rect.width),
                height=float(page.rect.height),
            )
        )
        for image_info in page.get_images(full=True):
            xref = image_info[0]
            try:
                pix = fitz.Pixmap(doc, xref)
                if pix.n - pix.alpha >= 4:
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                counter += 1
                filename = f"image_{counter:04d}.png"
                pix.save(str(media_dir / filename))
                parsed.images.append(
                    ParsedImage(
                        page_number=index,
                        path=filename,
                        bbox=[0.0, 0.0, float(page.rect.width), float(page.rect.height)],
                    )
                )
            except Exception:
                logger.debug("Could not extract image xref %s", xref, exc_info=True)
    doc.close()
    parsed.outline = _outline_from_text(parsed.pages)
    parsed.extractor = "pymupdf"
    return parsed


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------
def parse_pdf(
    pdf_path: Path,
    media_dir: Path,
    config: Any = None,
) -> tuple[ParsedDocument, str]:
    """Parse a PDF.  Returns (document, extractor_name)."""
    from app.services import extraction

    if config is None:
        config = extraction.ExtractionConfig()

    try:
        result = extraction.extract(pdf_path, config, media_dir)
    except Exception:
        logger.warning("Extraction failed, falling back to PyMuPDF", exc_info=True)
        parsed = _run_pymupdf(pdf_path, media_dir)
        return parsed, "pymupdf"

    pages: list[ParsedPage] = []
    for page in result.markdown.split("\n\n"):
        pages.append(ParsedPage(page_number=len(pages) + 1, text=page))

    parsed = ParsedDocument(
        pages=pages,
        images=[
            ParsedImage(
                page_number=image.get("page_number", 0),
                path=image["filename"],
                bbox=list(image.get("bbox") or []),
                caption=image.get("caption", ""),
            )
            for image in result.images
        ],
        outline=result.outline,
        extractor=result.extractor,
        device=result.device,
        model_path=result.model_path,
        warning=result.warning,
    )

    if not parsed.pages:
        parsed = _run_pymupdf(pdf_path, media_dir)
        return parsed, "pymupdf"

    return parsed, result.extractor


# --------------------------------------------------------------------------
# Chapter segmentation
# --------------------------------------------------------------------------
def segment_chapters(
    parsed: ParsedDocument, target_chapters: int = 8
) -> list[dict[str, Any]]:
    """Split the document into chapters using the outline, else by page count.

    Returns a list of dicts: title, start_page, end_page, text, headings.
    """
    # Only level <= 2 headings become chapter boundaries; level 3 stays inside
    # the chapter it belongs to.
    boundaries: list[tuple[int, str]] = []
    last_page = 0
    for entry in parsed.outline:
        title = str(entry.get("title", "")).strip()
        page = int(entry.get("page", 1) or 1)
        level = int(entry.get("level", 1) or 1)
        if not title or level > 2:
            continue
        if page > last_page:
            boundaries.append((page, title))
            last_page = page

    if len(boundaries) < 2:
        return _split_by_pages(parsed, target_chapters)

    total_pages = max(parsed.page_count, 1)
    chapters: list[dict[str, Any]] = []
    for index, (page, title) in enumerate(boundaries):
        end_page = boundaries[index + 1][0] - 1 if index + 1 < len(boundaries) else total_pages
        end_page = max(end_page, page)
        text = "\n\n".join(
            p.text for p in parsed.pages if page <= p.page_number <= end_page
        )
        headings = [
            h for h in parsed.outline if page <= int(h.get("page", 1) or 1) <= end_page
        ]
        chapters.append(
            {
                "title": title,
                "start_page": page,
                "end_page": end_page,
                "text": text,
                "headings": headings,
            }
        )
    return chapters


def _split_by_pages(parsed: ParsedDocument, target_chapters: int) -> list[dict[str, Any]]:
    """Even split of the document when no usable outline was detected."""
    total = max(parsed.page_count, 1)
    count = max(1, min(target_chapters, total))
    size = max(1, -(-total // count))  # ceil
    chapters: list[dict[str, Any]] = []
    start = 1
    while start <= total:
        end = min(start + size - 1, total)
        text = "\n\n".join(p.text for p in parsed.pages if start <= p.page_number <= end)
        headings = [
            h for h in parsed.outline if start <= int(h.get("page", 1) or 1) <= end
        ]
        title = headings[0]["title"] if headings else f"Pages {start}–{end}"
        chapters.append(
            {
                "title": title,
                "start_page": start,
                "end_page": end,
                "text": text,
                "headings": headings,
            }
        )
        start = end + 1
    return chapters
