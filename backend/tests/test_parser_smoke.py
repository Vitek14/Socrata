"""Smoke test: parse a PDF and check the extracted structure."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import parser  # noqa: E402

PDF = Path(__file__).resolve().parents[1] / "testdata" / "attention.pdf"
MEDIA = Path(__file__).resolve().parents[1] / "storage" / "media" / "_smoke"


def main() -> None:
    MEDIA.mkdir(parents=True, exist_ok=True)
    parsed, parser_name = parser.parse_pdf(PDF, MEDIA)
    print(f"parser: {parser_name}")
    print(f"pages: {parsed.page_count}")
    print(f"images: {len(parsed.images)}")
    print(f"outline entries: {len(parsed.outline)}")
    for entry in parsed.outline[:12]:
        print(f"  p.{entry['page']} (h{entry['level']}) {entry['title'][:70]}")

    total_text = sum(len(p.text) for p in parsed.pages)
    print(f"total text chars: {total_text}")
    print("--- page 1 excerpt ---")
    print(parsed.pages[0].text[:400])

    chapters = parser.segment_chapters(parsed)
    print(f"chapters: {len(chapters)}")
    for chapter in chapters[:6]:
        print(
            f"  [{chapter['start_page']}-{chapter['end_page']}] "
            f"{chapter['title'][:60]} ({len(chapter['text'])} chars)"
        )


if __name__ == "__main__":
    main()
