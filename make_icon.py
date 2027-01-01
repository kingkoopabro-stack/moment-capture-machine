#!/usr/bin/env python3
"""Build app.ico from the embedded RCR logo. Run by CI before PyInstaller."""

import base64
import io

from PIL import Image

from logo_data import LOGO_PNG_B64


def main():
    raw = base64.b64decode(LOGO_PNG_B64)
    img = Image.open(io.BytesIO(raw)).convert("RGBA")
    w, h = img.size
    side = max(w, h)
    # Pad to a square using the logo's own corner colour so it looks framed.
    corner = img.getpixel((2, 2))
    canvas = Image.new("RGBA", (side, side), corner)
    canvas.alpha_composite(img, ((side - w) // 2, (side - h) // 2))
    sizes = [(s, s) for s in (16, 24, 32, 48, 64, 128, 256)]
    canvas.save("app.ico", format="ICO", sizes=sizes)
    print("app.ico written from logo", img.size, "-> square", canvas.size)


if __name__ == "__main__":
    main()
