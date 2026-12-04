"""Build static/logo.ico from a white-background 暃 tile."""

from __future__ import annotations

import io
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT = r"C:\Windows\Fonts\msyhbd.ttc"
SIZES = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
GLYPH = "\u6683"


def render(size: int) -> Image.Image:
    scale = 4 if size <= 64 else 2
    canvas = size * scale
    img = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    border = max(1, round(canvas * 0.018))
    radius = max(2, round(canvas * 0.225))
    draw.rounded_rectangle(
        [border / 2, border / 2, canvas - 1 - border / 2, canvas - 1 - border / 2],
        radius=radius,
        fill=(255, 255, 255, 255),
        outline=(226, 226, 226, 255),
        width=border,
    )

    font = ImageFont.truetype(FONT, int(canvas * 0.60))
    box = draw.textbbox((0, 0), GLYPH, font=font)
    text_w, text_h = box[2] - box[0], box[3] - box[1]
    x = (canvas - text_w) / 2 - box[0]
    y = (canvas - text_h) / 2 - box[1]
    draw.text((x, y), GLYPH, font=font, fill=(13, 13, 13, 255))

    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    frames = [render(size) for size in SIZES]

    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries = b""
    payload = b""
    for image in frames:
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        png = buffer.getvalue()
        width = 0 if image.width >= 256 else image.width
        height = 0 if image.height >= 256 else image.height
        entries += struct.pack(
            "<BBBBHHII", width, height, 0, 0, 1, 32, len(png), offset
        )
        payload += png
        offset += len(png)

    target = ROOT / "static" / "logo.ico"
    target.write_bytes(header + entries + payload)
    print(f"wrote {target} ({target.stat().st_size} bytes)")

    sheet = Image.new("RGB", (720, 360), (245, 245, 245))
    sheet.paste(Image.new("RGB", (360, 360), (24, 24, 26)), (360, 0))
    for index, size in enumerate([256, 64, 48, 32, 24, 16]):
        icon = render(size)
        x = 20 if index < 3 else 380
        y = 20 + (index % 3) * 110
        sheet.paste(icon, (x, y), icon)
        sheet.paste(icon, (x + 90, y), icon)

    preview = ROOT / "outputs" / "icon_preview.png"
    preview.parent.mkdir(exist_ok=True)
    sheet.save(preview)
    print(f"preview {preview}")


if __name__ == "__main__":
    main()
