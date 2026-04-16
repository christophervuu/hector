#!/usr/bin/env python3
"""
generate_icons.py

Creates placeholder PNG icon files for the Field Mapper Chrome extension.
Uses only the Python standard library (no Pillow or other dependencies).

Run once from the chrome-extension/ directory:

    python generate_icons.py

Produces:
    icons/icon16.png   —  16x16  solid #2563eb square
    icons/icon48.png   —  48x48  solid #2563eb square
    icons/icon128.png  — 128x128 solid #2563eb square
"""

import os
import struct
import zlib


def make_png(width: int, height: int, r: int, g: int, b: int) -> bytes:
    """
    Build a minimal valid PNG containing a solid-color image.

    PNG structure:
        signature | IHDR chunk | IDAT chunk | IEND chunk

    Color type 2 = truecolor (RGB, 8 bits per channel).
    Each scanline is preceded by a filter byte of 0x00 (no filter).
    """

    def png_chunk(tag: bytes, data: bytes) -> bytes:
        """Pack one PNG chunk: length + tag + data + CRC."""
        payload = tag + data
        crc = zlib.crc32(payload) & 0xFFFFFFFF
        return struct.pack('>I', len(data)) + payload + struct.pack('>I', crc)

    # IHDR: width(4) height(4) bit_depth(1) color_type(1) compress(1) filter(1) interlace(1)
    ihdr_data = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)

    # Raw image: one filter byte (0x00) followed by RGB pixels per row
    row_bytes = bytes([r, g, b]) * width
    raw_image = b''.join(b'\x00' + row_bytes for _ in range(height))
    idat_data = zlib.compress(raw_image, level=9)

    return (
        b'\x89PNG\r\n\x1a\n'           # PNG signature
        + png_chunk(b'IHDR', ihdr_data)
        + png_chunk(b'IDAT', idat_data)
        + png_chunk(b'IEND', b'')
    )


def main() -> None:
    dest = os.path.join(os.path.dirname(__file__), 'icons')
    os.makedirs(dest, exist_ok=True)

    # Brand color: #2563eb  →  R=37  G=99  B=235
    R, G, B = 37, 99, 235

    for size in (16, 48, 128):
        path = os.path.join(dest, f'icon{size}.png')
        with open(path, 'wb') as fh:
            fh.write(make_png(size, size, R, G, B))
        print(f'  created  icons/icon{size}.png')

    print('Done.')


if __name__ == '__main__':
    main()
