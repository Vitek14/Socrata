"""Reconcile extraction with physical PDF pages, then form contiguous chapters."""

from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)
MAX_HEADING_LEN = 160
HEADING_LABELS = {"title": 1, "section_header": 2}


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


def build_outline_from_document(doc: Any) -> list[dict[str, Any]]:
    outline = []
    for item in doc.texts:
        label = getattr(item.label, "value", item.label)
        text = (item.text or "").strip()
        if label in HEADING_LABELS and item.prov and 0 < len(text) <= MAX_HEADING_LEN:
            outline.append({"title": text, "level": HEADING_LABELS[label], "page": item.prov[0].page_no})
    return outline


def _outline_from_text(pages: list[ParsedPage]) -> list[dict[str, Any]]:
    outline = []
    for page in pages:
        for line in page.text.splitlines():
            line = line.strip()
            if not line or len(line) > MAX_HEADING_LEN:
                continue
            heading = re.match(r"^(#{1,6})\s+(.+)", line)
            if heading:
                outline.append({"title": heading[2], "level": len(heading[1]), "page": page.page_number})
            elif re.match(r"^(?:chapter|part|глава|раздел)\s+[\divxlc]+\b", line, re.I):
                outline.append({"title": line, "level": 1, "page": page.page_number})
            elif re.match(r"^\d+(?:\.\d+)*\.?\s+[^\W\d]", line) and len(line.split()) <= 10:
                outline.append({"title": line, "level": 2, "page": page.page_number})
    return outline


def _pictures(doc: Any, page: Any, media_dir: Path, images: list[ParsedImage]) -> None:
    for item in page.get_images(full=True):
        try:
            asset = doc.extract_image(item[0])
            if not asset or asset["ext"] not in {"png", "jpeg", "jpg", "webp"}:
                continue
            name = f"image_{len(images) + 1:04d}.{asset['ext']}"
            (media_dir / name).write_bytes(asset["image"])
            images.append(ParsedImage(page.number + 1, name))
        except Exception:
            logger.debug("Could not read page image", exc_info=True)


def _missing_prose(markdown: str, native: str) -> bool:
    """Layout models can misclassify whole paragraphs as running headers.

    Trust a longer native layer only for plain prose with a substantial gap.
    Replacing tables, equations or OCR with PDF drawing order makes them worse.
    """
    if len(native) < 80 or len(markdown) >= 0.85 * len(native) or any(
        mark in markdown for mark in ("|", "$$", "<table", "<!-- formula")
    ):
        return False
    words = Counter(re.findall(r"\w+", native.casefold()))
    missing = words - Counter(re.findall(r"\w+", markdown.casefold()))
    return len(words) >= 10 and missing.total() >= 0.28 * words.total()


def parse_pdf(pdf_path: Path, media_dir: Path, config: Any = None) -> tuple[ParsedDocument, str]:
    import fitz
    from app.services import extraction

    config = config or extraction.ExtractionConfig()
    media_dir.mkdir(parents=True, exist_ok=True)
    parsed = ParsedDocument(extractor="pymupdf")
    with fitz.open(pdf_path) as doc:
        if doc.needs_pass or not len(doc):
            raise ValueError("The PDF is locked or has no pages. Upload an unlocked copy.")
        pages: dict[int, str] = {}
        if config.extractor != "pymupdf":
            try:
                result = extraction.extract(pdf_path, config, media_dir)
                pages = result.pages
                parsed = ParsedDocument(
                    images=[ParsedImage(i["page_number"], i["filename"], i.get("bbox", []),
                                        i.get("caption", "")) for i in result.images],
                    outline=result.outline, extractor=result.extractor, device=result.device,
                    model_path=result.model_path, warning=result.warning,
                )
            except Exception as exc:
                logger.warning("Using PDF text fallback", exc_info=True)
                parsed.warning = f"{config.extractor} failed: {str(exc)[:650]}. Used built-in PDF text instead."

        recovered = 0
        for number in range(1, len(doc) + 1):
            text = pages.get(number, "")
            page = doc[number - 1]
            native = page.get_text("text", sort=True).strip()
            if native and (not re.sub(r"<!--.*?-->", "", text, flags=re.S).strip()
                           or _missing_prose(text, native)):
                text = native
                recovered += 1
            if parsed.extractor == "pymupdf":
                _pictures(doc, page, media_dir, parsed.images)
            parsed.pages.append(ParsedPage(number, text))
        if recovered and parsed.extractor != "pymupdf":
            parsed.warning += f" Recovered text on {recovered} pages from the PDF text layer."
        if not any(re.sub(r"<!--.*?-->", "", p.text, flags=re.S).strip() for p in parsed.pages):
            raise ValueError(f"{parsed.warning} No readable text. For scans, enable MinerU and try again.".strip())

        # Native bookmarks are usually a better hierarchy than inferred headings.
        try:
            bookmarks = [dict(level=level, title=title.strip(), page=page)
                         for level, title, page in doc.get_toc()
                         if 1 <= page <= len(doc) and title.strip()]
        except Exception:
            bookmarks = []
        if len({h['page'] for h in bookmarks}) > 1:
            parsed.outline = bookmarks
        elif not parsed.outline:
            parsed.outline = _outline_from_text(parsed.pages) or bookmarks
    return parsed, parsed.extractor


def segment_chapters(parsed: ParsedDocument, target_chapters: int = 8) -> list[dict[str, Any]]:
    """Use the highest useful outline level. Never lose front matter or blank pages."""
    total = parsed.page_count
    if not total:
        return []
    headings = sorted((h for h in parsed.outline if 1 <= h.get("page", 0) <= total
                       and h.get("title", "").strip()), key=lambda h: h["page"])
    counts = Counter(h["title"].strip().casefold() for h in headings)
    # Books often nest chapters under a handful of broad Part bookmarks.
    # Prefer named chapters over these parts or a mass of section headings.
    named = {h["page"]: h["title"] for h in headings
             if re.match(r"^(?:chapter|глава|kapitel|chapitre|capítulo)\s+\w+", h["title"], re.I)
             and counts[h["title"].strip().casefold()] < 3}
    starts: dict[int, str] = named if len(named) >= 2 else {}
    if not starts:
        for level in (1, 2, 3):
            for h in headings:
                title = h["title"].strip()
                if h.get("level", 1) == level and counts[title.casefold()] < 3:
                    starts.setdefault(h["page"], title)
            if len(starts) >= max(2, (total + 39) // 40):
                break

    if len(starts) < 2 or (total >= 12 and len(starts) > total * 0.65):
        # Unstructured books or a running header on nearly every page. Prefer
        # nearby actual headings to arbitrary splits; avoid one-page tails.
        count = min(max(1, target_chapters, (total + 23) // 24), max(1, total // 3))
        cuts = [1]
        for i in range(1, count):
            ideal = 1 + round(total * i / count)
            nearby = [n for n in starts if abs(n - ideal) <= total / (4 * count)
                      and cuts[-1] + 2 <= n <= total - 1]
            cuts.append(min(nearby, key=lambda n: abs(n - ideal), default=ideal))
        starts = {n: starts.get(n, "") for n in cuts}
    else:
        first = min(starts)
        if first > 4:
            starts[1] = f"Pages 1–{first - 1}"
        else:
            starts[1] = starts.pop(first)

    # Merge empty ranges (divider sheets, plates) into adjacent reading, not
    # their own sessions. Every physical page belongs to exactly one range.
    cuts = sorted(starts)
    groups: list[tuple[int, int, str]] = []
    start = 1
    for n, stop in zip(cuts, [*cuts[1:], total + 1]):
        if any(p.text.strip() for p in parsed.pages[n - 1:stop - 1]):
            groups.append((start, stop - 1, starts[n]))
            start = stop
    if groups and start <= total:
        first, _, title = groups[-1]
        groups[-1] = (first, total, title)
    chapters = []
    cursor = 0
    for start, end, title in groups:
        offset = cursor
        while cursor < len(headings) and headings[cursor]["page"] <= end:
            cursor += 1
        section = headings[offset:cursor]
        chapters.append({
            "title": title or (section[0]["title"] if section else f"Pages {start}–{end}"),
            "start_page": start, "end_page": end, "headings": section,
            "text": "\n\n".join(p.text for p in parsed.pages[start - 1:end]),
        })
    return chapters
