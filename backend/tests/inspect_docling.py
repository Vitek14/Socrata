"""Inspect the docling document structure for the attention.pdf test file."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from docling.document_converter import DocumentConverter  # noqa: E402
from docling.datamodel.pipeline_options import PdfPipelineOptions  # noqa: E402

PDF = Path(__file__).resolve().parents[1] / "testdata" / "attention.pdf"

options = PdfPipelineOptions()
options.generate_page_images = True
options.generate_picture_images = True
options.images_scale = 2.0
options.do_ocr = False

converter = DocumentConverter()
result = converter.convert(str(PDF))
doc = result.document

print("doc type:", type(doc).__name__)
print("pages:", len(doc.pages))
print("texts:", len(doc.texts))
print("pictures:", len(doc.pictures))
print("tables:", len(doc.tables))

print("\n--- first 3 texts ---")
for item in doc.texts[:3]:
    print(" label:", item.label, "| text:", repr(item.text[:70]))
    print("   prov:", item.prov)
    print("   bbox:", getattr(item, "bbox", None))

print("\n--- labels histogram ---")
from collections import Counter

print(Counter(str(t.label) for t in doc.texts))

print("\n--- pictures ---")
for picture in doc.pictures[:2]:
    print(" prov:", picture.prov)
    print(" bbox:", picture.bbox)
    print(" captions:", picture.captions)
    print(" get_image sig ok")

print("\n--- page item ---")
page = doc.pages[0]
print(" attrs:", [a for a in dir(page) if not a.startswith("_")][:40])

print("\n--- export_to_markdown(page_no=1) ---")
print(doc.export_to_markdown(page_no=1)[:600])

print("\n--- full export head ---")
print(doc.export_to_markdown()[:600])

print("\n--- get_image(doc) ---")
if doc.pictures:
    img = doc.pictures[0].get_image(doc)
    print("image:", type(img), getattr(img, "size", None))
