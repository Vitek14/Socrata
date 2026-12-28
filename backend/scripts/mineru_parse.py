"""Run in the isolated MinerU 4 environment. Keep real PDF page indices."""

from __future__ import annotations

import argparse
import json
import re
from importlib.metadata import version
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", nargs="?", type=Path)
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument("--tier", default="flash", choices=("flash", "basic", "standard", "advanced"))
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    from docvortex.export import materialize_middle
    from mineru.parser import MinerUParser, ParseResult
    import onnxruntime  # noqa: F401 - catch missing native DLLs during setup

    if args.check:
        print(version("mineru"))
        return
    if not args.source or not args.output:
        parser.error("a PDF and an output directory are required")

    result = MinerUParser(tier=args.tier).parse(args.source)
    middle, assets = materialize_middle(result.middle_json)
    pages = {}
    images = []
    for page in middle.pages:
        number = page.page_idx + 1
        single = middle.model_copy(update={"pages": [page]})
        text = ParseResult(middle_json=single).markdown()

        def image(match: re.Match[str]) -> str:
            caption, path = match.groups()
            payload = assets.get(path)
            suffix = Path(path).suffix.lower()
            if payload and suffix in {".jpg", ".jpeg", ".png", ".webp"}:
                filename = f"image_{len(images) + 1:04d}{suffix}"
                (args.output / filename).write_bytes(payload)
                images.append({"filename": filename, "page_number": number, "caption": caption})
            # The reader already displays figures alongside the text.
            return caption

        pages[number] = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", image, text)
    (args.output / "manifest.json").write_text(
        json.dumps({"pages": pages, "images": images}, ensure_ascii=False), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
