"""PDF parsing via Docling, with a PyMuPDF fallback.

Produces:
  * per-page text
  * extracted images (saved under storage/media/{project_id}/)
  * a structural outline (headings) used to build chapters and the TOC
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

    @property
    def page_count(self) -> int:
        return len(self.pages)


# --------------------------------------------------------------------------
# Docling
# --------------------------------------------------------------------------
def _run_docling(pdf_path: Path, media_dir: Path) -> ParsedDocument:
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions

    pipeline_options = PdfPipelineOptions()
    pipeline_options.generate_page_images = True
    pipeline_options.generate_picture_images = True
    pipeline_options.images_scale = 2.0
    pipeline_options.do_ocr = False
    pipeline_options.do_table_structure = True

    converter = DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
        }
    )
    result = converter.convert(str(pdf_path))
    doc = result.document

    parsed = ParsedDocument()

    # --- pages -----------------------------------------------------------
    page_sizes: dict[int, tuple[float, float]] = {}
    for page in doc.pages:
        size = getattr(page, "size", None)
        if size is not None:
            page_sizes[int(page.page_no)] = (float(size.width), float(size.height))

    for page_no in range(1, len(doc.pages) + 1):
        try:
            text = doc.export_to_markdown(page_no=page_no)
        except Exception:  # pragma: no cover - defensive
            logger.debug("export_to_markdown failed for page %s", page_no, exc_info=True)
            text = ""
        width, height = page_sizes.get(page_no, (0.0, 0.0))
        parsed.pages.append(
            ParsedPage(page_number=page_no, text=text, width=width, height=height)
        )

    # --- pictures -------------------------------------------------------
    media_dir.mkdir(parents=True, exist_ok=True)
    counter = 0
    for picture in doc.pictures:
        counter += 1
        page_no = 1
        bbox: list[float] = []
        try:
            prov = picture.prov[0] if picture.prov else None
            if prov is not None:
                page_no = int(getattr(prov, "page_no", 1) or 1)
                box = prov.bbox
                if box is not None:
                    bbox = [
                        float(box.l),
                        float(box.t),
                        float(box.r),
                        float(box.b),
                    ]
        except Exception:  # pragma: no cover - defensive
            logger.debug("Could not read picture metadata", exc_info=True)

        filename = f"image_{counter:04d}.png"
        target = media_dir / filename
        try:
            pil_image = picture.get_image(doc)
            if pil_image is None:
                continue
            pil_image.save(target)
        except Exception:
            logger.warning("Failed to save picture %s", filename, exc_info=True)
            continue

        caption = ""
        try:
            captions = picture.captions or []
            if captions:
                caption = captions[0].text
        except Exception:
            pass

        parsed.images.append(
            ParsedImage(page_number=page_no, path=filename, bbox=bbox, caption=caption)
        )

    # --- outline --------------------------------------------------------
    parsed.outline = _build_outline(doc)
    return parsed


def _build_outline(doc: Any) -> list[dict[str, Any]]:
    """Collect headings from Docling's document structure."""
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
                {
                    "title": text,
                    "level": HEADING_LABELS[label],
                    "page": page,
                }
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


# --------------------------------------------------------------------------
# PyMuPDF fallback
# --------------------------------------------------------------------------
def _run_pymupdf(pdf_path: Path, media_dir: Path) -> ParsedDocument:
    """Fallback parser used when Docling fails."""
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
    parsed.outline = _outline_from_text(parsed)
    return parsed


def _outline_from_text(parsed: ParsedDocument) -> list[dict[str, Any]]:
    """Heuristic outline built from markdown headings in page text."""
    outline: list[dict[str, Any]] = []
    for page in parsed.pages:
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
# Chapter segmentation
# --------------------------------------------------------------------------
def segment_chapters(
    parsed: ParsedDocument, target_chapters: int = 8
) -> list[dict[str, Any]]:
    """Split the document into chapters using the outline, else by page count.

    Returns a list of dicts: title, start_page, end_page, text, headings.
    """
    # Only level <= 2 headings become chapter boundaries; level 3 stays a
    # sub-heading inside the chapter it belongs to.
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


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------
def parse_pdf(pdf_path: Path, media_dir: Path) -> tuple[ParsedDocument, str]:
    """Parse a PDF.  Returns (document, parser_name)."""
    try:
        parsed = _run_docling(pdf_path, media_dir)
        if parsed.page_count == 0:
            raise RuntimeError("Docling returned no pages")
        return parsed, "docling"
    except Exception:
        logger.warning("Docling parsing failed, falling back to PyMuPDF", exc_info=True)
        parsed = _run_pymupdf(pdf_path, media_dir)
        return parsed, "pymupdf"
