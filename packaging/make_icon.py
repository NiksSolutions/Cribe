"""Draws Cribe's icon and writes Cribe.icns next to this file.

    python packaging/make_icon.py

A rounded blue square with a white sound wave. Drawn in code so the icon needs
no design tool and no binary source file.
"""

import subprocess
import tempfile
from pathlib import Path

import AppKit
from Foundation import NSMakeRect

SIZE = 1024
BARS = [0.22, 0.42, 0.70, 0.48, 0.86, 0.58, 0.34, 0.18]  # heights, as a share of the square


def draw(path: Path) -> None:
    image = AppKit.NSImage.alloc().initWithSize_((SIZE, SIZE))
    image.lockFocus()
    # macOS icons leave a margin around the rounded square.
    inset = SIZE * 0.1
    side = SIZE - 2 * inset
    square = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
        NSMakeRect(inset, inset, side, side), side * 0.225, side * 0.225
    )
    gradient = AppKit.NSGradient.alloc().initWithStartingColor_endingColor_(
        AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.29, 0.50, 0.93, 1),
        AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.13, 0.27, 0.66, 1),
    )
    gradient.drawInBezierPath_angle_(square, -90)

    AppKit.NSColor.whiteColor().setFill()
    width = side * 0.058
    gap = (side * 0.64 - width * len(BARS)) / (len(BARS) - 1)
    left = inset + side * 0.18
    for number, share in enumerate(BARS):
        height = side * share * 0.62
        bar = NSMakeRect(left + number * (width + gap), SIZE / 2 - height / 2, width, height)
        AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            bar, width / 2, width / 2
        ).fill()
    image.unlockFocus()

    bitmap = AppKit.NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
    png = bitmap.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG, None)
    png.writeToFile_atomically_(str(path), True)


def main() -> None:
    here = Path(__file__).parent
    with tempfile.TemporaryDirectory() as folder:
        master = Path(folder) / "icon.png"
        draw(master)
        iconset = Path(folder) / "Cribe.iconset"
        iconset.mkdir()
        for points in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                pixels = points * scale
                name = f"icon_{points}x{points}{'@2x' if scale == 2 else ''}.png"
                out = iconset / name
                resize = ["sips", "-z", str(pixels), str(pixels), str(master), "--out", str(out)]
                subprocess.run(resize, check=True, capture_output=True)
        icns = here / "Cribe.icns"
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(icns)], check=True)


if __name__ == "__main__":
    main()
