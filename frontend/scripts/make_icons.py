"""Generate the application icons.

The mark is the same shape as the placeholder in the introduction: three
stacked chevrons around a vertical spine, on a dark rounded square.
"""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "src-tauri" / "icons"

BACKGROUND = (24, 26, 32, 255)
ACCENT = (232, 236, 245, 255)
ACCENT_DIM = (150, 160, 180, 255)


def draw_mark(size: int) -> Image.Image:
    """Draw the mark at the given size."""
    scale = 4
    canvas = Image.new("RGBA", (size * scale, size * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    side = size * scale
    radius = int(side * 0.22)
    draw.rounded_rectangle(
        (0, 0, side - 1, side - 1),
        radius=radius,
        fill=BACKGROUND,
    )

    # The spine.
    spine_x = side // 2
    draw.line(
        (spine_x, side * 0.18, spine_x, side * 0.82),
        fill=ACCENT,
        width=max(2, int(side * 0.035)),
    )

    # Three chevrons, narrowing towards the bottom.
    rows = [
        (0.28, 0.40, ACCENT, 0.40),
        (0.46, 0.58, ACCENT_DIM, 0.34),
        (0.64, 0.74, ACCENT_DIM, 0.28),
    ]
    for top, bottom, colour, span in rows:
        width = max(2, int(side * 0.032 * span / 0.4))
        draw.line(
            (
                spine_x - side * span,
                side * top,
                spine_x,
                side * bottom,
            ),
            fill=colour,
            width=width,
            joint="curve",
        )
        draw.line(
            (
                spine_x,
                side * bottom,
                spine_x + side * span,
                side * top,
            ),
            fill=colour,
            width=width,
            joint="curve",
        )

    return canvas.resize((size, size), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    for size in (32, 128, 256, 512):
        image = draw_mark(size)
        image.save(OUT / f"{size}x{size}.png")
        if size == 512:
            image.save(OUT / "icon.png")
            image.save(OUT / "128x128@2x.png")

    # Windows needs an .ico.
    draw_mark(256).save(
        OUT / "icon.ico",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )

    # macOS wants an .icns, but it is only built on macOS.
    print(f"icons written to {OUT}")


if __name__ == "__main__":
    main()
