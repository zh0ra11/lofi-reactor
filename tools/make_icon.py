"""Generate the application icon (run with a Python that has Pillow)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

SIZE = 1024
HERE = Path(__file__).resolve().parent.parent
OUT = HERE / "assets" / "icon.ico"
PNG = HERE / "assets" / "icon.png"


def rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def vertical_gradient(size: int, top: tuple[int, int, int],
                      bottom: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGB", (size, size))
    d = ImageDraw.Draw(img)
    for y in range(size):
        t = y / max(1, size - 1)
        color = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        d.line((0, y, size, y), fill=color)
    return img


def radial_glow(size: int, center: tuple[int, int], radius: int,
                color: tuple[int, int, int], alpha: int) -> Image.Image:
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    steps = 60
    for i in range(steps, 0, -1):
        r = radius * i / steps
        a = int(alpha * (1 - i / steps) ** 1.7)
        d.ellipse((center[0] - r, center[1] - r, center[0] + r, center[1] + r),
                  fill=(*color, a))
    return layer.filter(ImageFilter.GaussianBlur(radius // 12))


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    base = vertical_gradient(SIZE, (15, 18, 29), (6, 7, 12)).convert("RGBA")

    glow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    glow = Image.alpha_composite(glow, radial_glow(SIZE, (370, 330), 430, (255, 138, 61), 130))
    glow = Image.alpha_composite(glow, radial_glow(SIZE, (690, 760), 460, (255, 79, 154), 115))
    glow = Image.alpha_composite(glow, radial_glow(SIZE, (820, 250), 320, (79, 215, 255), 80))
    base = Image.alpha_composite(base, glow)

    # record body
    disc = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(disc)
    cx, cy, r = SIZE // 2, SIZE // 2 + 6, 336
    d.ellipse((cx - r - 14, cy - r - 8, cx + r + 18, cy + r + 24), fill=(0, 0, 0, 120))
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(11, 13, 20, 255),
              outline=(255, 255, 255, 30), width=3)
    for i in range(1, 19):
        rr = int(r * (0.38 + 0.62 * i / 19))
        shade = 20 + (i % 3) * 4
        d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr),
                  outline=(shade + 8, shade + 10, shade + 15, 140), width=2)

    # label gradient
    label_r = 118
    grad = vertical_gradient(SIZE, (255, 190, 105), (255, 96, 165))
    mask = Image.new("L", (SIZE, SIZE), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse((cx - label_r, cy - label_r, cx + label_r, cy + label_r), fill=255)
    disc.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(disc)
    d.ellipse((cx - label_r, cy - label_r, cx + label_r, cy + label_r),
              outline=(10, 8, 12, 80), width=3)
    d.ellipse((cx - label_r + 14, cy - label_r + 14,
               cx + label_r - 14, cy + label_r - 14),
              outline=(10, 8, 12, 45), width=2)
    # play mark on label
    tri = [(cx - 36, cy - 54), (cx + 62, cy), (cx - 36, cy + 54)]
    d.polygon(tri, fill=(12, 10, 14, 225))

    base = Image.alpha_composite(base, disc)

    # neon rim
    rim = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim)
    rd.rounded_rectangle((6, 6, SIZE - 7, SIZE - 7), radius=218,
                         outline=(255, 255, 255, 38), width=3)
    base = Image.alpha_composite(base, rim)

    base.putalpha(rounded_mask(SIZE, 218))
    base.save(PNG)
    base.save(OUT, format="ICO", sizes=[(16, 16), (24, 24), (32, 32),
                                        (48, 48), (64, 64), (128, 128),
                                        (256, 256)])
    print(f"wrote {PNG}")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
