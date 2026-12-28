"""Deterministic long-book regression. Add --mineru or --docling for real models."""

import argparse
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services import extraction, parser


def book(pdf: Path, count: int) -> None:
    toc = []
    with fitz.open() as doc:
        for n in range(1, count + 1):
            page = doc.new_page()
            if n % 23 == 0:  # true blank sheet: should not shift subsequent ranges
                continue
            if n % 10 == 3:
                title = f"Chapter {n // 10 + 1}: Observations"
                toc.append([1, title, n])
                page.insert_text((60, 75), title, fontsize=19)
            if n % 10 == 6:
                toc.append([2, f"Exercise {n}", n])
            page.insert_text((60, 125), f"Leaf{n:04d} records a new measurement of the falling object.")
            page.insert_text((60, 210), "We calculate the average speed using the distance and elapsed time.")
            page.insert_text((60, 310), f"End{n:04d} is the last observation on this sheet.")
        doc.set_toc(toc)
        doc.save(pdf)


class Pages(unittest.TestCase):
    def verify(self, engine: str, count: int) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "sample.pdf"
            book(pdf, count)
            config = extraction.ExtractionConfig(extractor=engine, device="cpu", mineru_tier="flash")
            parsed, used = parser.parse_pdf(pdf, Path(tmp) / "media", config)
            self.assertEqual(used, engine, parsed.warning)
            self.assertEqual(parsed.page_count, count)
            chapters = parser.segment_chapters(parsed)
            print(engine, count, "pages,", len(chapters), "chapters,", parsed.warning or "no fallback")
            self.assertEqual([n for c in chapters for n in range(c['start_page'], c['end_page'] + 1)],
                             list(range(1, count + 1)))
            self.assertTrue(all(c["text"].strip() for c in chapters))
            self.assertEqual(chapters[1]["start_page"], 13)
            for page in parsed.pages:
                n = page.page_number
                if n % 23 == 0:
                    self.assertFalse(page.text.strip())
                else:
                    self.assertIn(f"Leaf{n:04d}", page.text)
                    self.assertIn(f"End{n:04d}", page.text)

    def verify_scan(self, device: str) -> None:
        # A digital PDF can look correct even with a broken OCR installation:
        # the native text layer rescues it. Rasterise first to rule that out.
        with tempfile.TemporaryDirectory() as tmp, fitz.open() as source, fitz.open() as scanned:
            pdf = Path(tmp) / 'scan.pdf'
            for i in range(1, 4):
                original = source.new_page()
                original.insert_text((90, 125), f'Chapter {i}: Motion', fontsize=23)
                original.insert_text((90, 210), 'Speed equals distance divided by time.', fontsize=15)
                original.insert_text((90, 265), f'Page {i} of a scanned physics book.', fontsize=14)
                page = scanned.new_page()
                page.insert_image(page.rect, stream=original.get_pixmap(matrix=fitz.Matrix(1.7, 1.7)).tobytes())
                self.assertFalse(page.get_text().strip())
            scanned.save(pdf)
            config = extraction.ExtractionConfig(extractor='mineru', device=device, mineru_tier='flash')
            parsed, used = parser.parse_pdf(pdf, Path(tmp) / 'media', config)
            self.assertEqual(used, 'mineru', parsed.warning)
            self.assertEqual(parsed.page_count, 3)
            for page in parsed.pages:
                self.assertIn(f'Chapter {page.page_number}', page.text)
                self.assertIn('distance divided by time', page.text)
            print('MinerU Flash OCR: all three image-only pages read, requested device:', device)

    def test_book(self):
        self.verify("pymupdf", 240)

    def test_nested_bookmarks_do_not_hide_chapters(self):
        pages = [parser.ParsedPage(i, f"Paragraph {i}") for i in range(1, 101)]
        headings = [{"title": f"Part {p}", "level": 1, "page": p} for p in (1, 51)]
        headings.extend({"title": f"Chapter {i}", "level": 2, "page": i} for i in range(2, 101, 10))
        headings.extend({"title": "Running header", "level": 1, "page": i} for i in range(1, 101))
        chapters = parser.segment_chapters(parser.ParsedDocument(pages=pages, outline=headings))
        self.assertEqual(len(chapters), 10)
        self.assertEqual((chapters[0]["start_page"], chapters[0]["end_page"]), (1, 11))
        self.assertEqual(chapters[-1]["end_page"], 100)

    def test_fallback_keeps_physical_pages(self):
        result = extraction.ExtractionResult(pages={1: "Front\n\n" + "Second paragraph. " * 20, 3: "Chapter"})
        with tempfile.TemporaryDirectory() as tmp, patch.object(extraction, "extract", return_value=result):
            pdf = Path(tmp) / "sample.pdf"
            book(pdf, 30)
            parsed, _ = parser.parse_pdf(pdf, Path(tmp) / "media")
            self.assertEqual(len(parsed.pages), 30)
            self.assertEqual(parsed.pages[0].text, result.pages[1])
            self.assertIn("Leaf0002", parsed.pages[1].text)
            self.assertIn("Recovered", parsed.warning)


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--mineru", action="store_true")
    args.add_argument("--docling", action="store_true")
    args.add_argument('--scan', choices=('cpu', 'cuda', 'auto'), help='Run MinerU OCR on an image-only PDF')
    options = args.parse_args()
    if options.scan:
        Pages().verify_scan(options.scan)
    for engine in ("mineru", "docling"):
        if getattr(options, engine):
            Pages().verify(engine, 120)
    unittest.main(argv=[sys.argv[0]])
