"""Parse a PDF with MinerU and write Markdown plus the extracted images.

This runs inside MinerU's own virtual environment, because that is where the
models and the parser live.  Socrata calls it as a subprocess.

Usage:
    python mineru_parse.py <input.pdf> <output-dir> [--tier standard]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: mineru_parse.py <input.pdf> <output-dir> [--tier T]", file=sys.stderr)
        return 2

    source = Path(sys.argv[1])
    output = Path(sys.argv[2])
    tier = "standard"
    if "--tier" in sys.argv:
        index = sys.argv.index("--tier")
        if index + 1 < len(sys.argv):
            tier = sys.argv[index + 1]

    output.mkdir(parents=True, exist_ok=True)

    from mineru.parser import MinerUParser

    parser = MinerUParser(tier=tier)
    result = parser.parse(source)

    markdown = ""
    try:
        markdown = result.markdown() or ""
    except Exception as exc:
        print(f"could not render markdown: {exc}", file=sys.stderr)

    if not markdown:
        try:
            content = result.structured_content()
            markdown = "\n\n".join(
                str(item.get("text", ""))
                for item in (content or [])
                if isinstance(item, dict)
            )
        except Exception:
            markdown = ""

    (output / "document.md").write_text(markdown, encoding="utf-8")

    # The writer persists the images and the per-page JSON alongside it.
    images: list[str] = []
    try:
        from mineru.parser.writer import FileBasedDataWriter

        result.save(FileBasedDataWriter(str(output)))
    except Exception as exc:  # pragma: no cover - images are optional
        print(f"could not save images: {exc}", file=sys.stderr)

    # MinerU writes the figures into an "images" folder, as .jpg.
    image_dir = output / "images"
    if image_dir.exists():
        for number, path in enumerate(sorted(image_dir.iterdir()), start=1):
            if not path.is_file():
                continue
            target = image_dir / f"image_{number:04d}{path.suffix}"
            if path != target:
                path.replace(target)
            images.append(target.name)

    (output / "manifest.json").write_text(
        json.dumps({"markdown_bytes": len(markdown), "images": images}),
        encoding="utf-8",
    )

    print(f"wrote {len(markdown)} characters and {len(images)} images")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
