"""Derive the application icons and the UI mascot from the logo supplied by the author.

    python scripts/make_icons.py

Reads ``assets/branding/sardiping.webp`` (the supplied logo, already compressed with Shrimp'It) and writes next to it:
``mascot.webp`` (512 px, square, for the interface), ``icon-{16..256}.png`` and ``icon.ico`` (window, taskbar, executable),
``tray-{16,24,32}.png`` (notification area). The logo is cropped to its silhouette, centred on a square canvas and
reduced with Lanczos; its proportions are kept.
"""

from pathlib import Path

from PIL import Image

BRANDING = Path(__file__).resolve().parent.parent / "src" / "sardiping" / "assets" / "branding"
ICON_SIZES = (16, 20, 24, 32, 48, 64, 128, 256)
TRAY_SIZES = (16, 24, 32)
MARGIN = 0.03  # transparent border around the silhouette, as a share of its largest side


def square_logo(source: Path) -> Image.Image:
    with Image.open(source) as logo:
        logo = logo.convert("RGBA")
    box = logo.getchannel("A").getbbox()
    if box is None:
        raise SystemExit(f"{source.name} is fully transparent")
    cropped = logo.crop(box)
    side = round(max(cropped.size) * (1 + 2 * MARGIN))
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(cropped, ((side - cropped.width) // 2, (side - cropped.height) // 2))
    return canvas


def main() -> None:
    square = square_logo(BRANDING / "sardiping.webp")
    square.resize((512, 512), Image.Resampling.LANCZOS).save(BRANDING / "mascot.webp", quality=80, method=6)
    icons = {size: square.resize((size, size), Image.Resampling.LANCZOS) for size in {*ICON_SIZES, *TRAY_SIZES}}
    for size in ICON_SIZES:
        icons[size].save(BRANDING / f"icon-{size}.png", optimize=True)
    for size in TRAY_SIZES:
        icons[size].save(BRANDING / f"tray-{size}.png", optimize=True)
    icons[256].save(BRANDING / "icon.ico", sizes=[(size, size) for size in ICON_SIZES])
    print("written:", ", ".join(sorted(path.name for path in BRANDING.iterdir())))


if __name__ == "__main__":
    main()
