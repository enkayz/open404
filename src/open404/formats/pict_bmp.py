"""128x64 1-bit monochrome OLED BMP generator with Atkinson dithering."""

from __future__ import annotations

from pathlib import Path
import struct
from typing import Sequence

from open404.core.constants import OLED_BPP, OLED_HEIGHT, OLED_WIDTH
from open404.formats.padconf import create_timestamped_backup

BMP_ROW_BYTES: int = OLED_WIDTH // 8  # 16 bytes/row (already 4-byte aligned)
BMP_PIXEL_DATA_BYTES: int = BMP_ROW_BYTES * OLED_HEIGHT  # 1024 bytes
BMP_TOTAL_BYTES: int = 14 + 40 + 8 + BMP_PIXEL_DATA_BYTES  # 1,086 bytes

# Compact 5x7 uppercase/ASCII bitmap glyphs (each tuple holds 7 rows of 5-bit masks)
_FONT_5X7: dict[str, tuple[int, ...]] = {
    " ": (0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00),
    "!": (0x04, 0x04, 0x04, 0x04, 0x04, 0x00, 0x04),
    "#": (0x0A, 0x0A, 0x1F, 0x0A, 0x1F, 0x0A, 0x0A),
    "%": (0x18, 0x19, 0x02, 0x04, 0x08, 0x13, 0x03),
    "&": (0x0C, 0x12, 0x14, 0x08, 0x15, 0x12, 0x0D),
    "(": (0x02, 0x04, 0x08, 0x08, 0x08, 0x04, 0x02),
    ")": (0x08, 0x04, 0x02, 0x02, 0x02, 0x04, 0x08),
    "+": (0x00, 0x04, 0x04, 0x1F, 0x04, 0x04, 0x00),
    ",": (0x00, 0x00, 0x00, 0x00, 0x04, 0x04, 0x08),
    "-": (0x00, 0x00, 0x00, 0x1F, 0x00, 0x00, 0x00),
    ".": (0x00, 0x00, 0x00, 0x00, 0x00, 0x0C, 0x0C),
    "/": (0x01, 0x02, 0x02, 0x04, 0x08, 0x08, 0x10),
    "0": (0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E),
    "1": (0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "2": (0x0E, 0x11, 0x01, 0x06, 0x08, 0x10, 0x1F),
    "3": (0x1F, 0x02, 0x04, 0x02, 0x01, 0x11, 0x0E),
    "4": (0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02),
    "5": (0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E),
    "6": (0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E),
    "7": (0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08),
    "8": (0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E),
    "9": (0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C),
    ":": (0x00, 0x0C, 0x0C, 0x00, 0x0C, 0x0C, 0x00),
    "_": (0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x1F),
    "A": (0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11),
    "B": (0x1E, 0x11, 0x11, 0x1E, 0x11, 0x11, 0x1E),
    "C": (0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E),
    "D": (0x1C, 0x12, 0x11, 0x11, 0x11, 0x12, 0x1C),
    "E": (0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F),
    "F": (0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10),
    "G": (0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0F),
    "H": (0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11),
    "I": (0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "J": (0x07, 0x02, 0x02, 0x02, 0x02, 0x12, 0x0C),
    "K": (0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11),
    "L": (0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F),
    "M": (0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11),
    "N": (0x11, 0x19, 0x15, 0x13, 0x11, 0x11, 0x11),
    "O": (0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E),
    "P": (0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10),
    "Q": (0x0E, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0D),
    "R": (0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11),
    "S": (0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E),
    "T": (0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04),
    "U": (0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E),
    "V": (0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04),
    "W": (0x11, 0x11, 0x11, 0x15, 0x15, 0x1B, 0x11),
    "X": (0x11, 0x11, 0x0A, 0x04, 0x0A, 0x11, 0x11),
    "Y": (0x11, 0x11, 0x0A, 0x04, 0x04, 0x04, 0x04),
    "Z": (0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F),
    "[": (0x0E, 0x08, 0x08, 0x08, 0x08, 0x08, 0x0E),
    "]": (0x0E, 0x02, 0x02, 0x02, 0x02, 0x02, 0x0E),
    "?": (0x0E, 0x11, 0x01, 0x02, 0x04, 0x00, 0x04),
}


def atkinson_dither(
    grayscale_grid: Sequence[Sequence[float]],
    *,
    threshold: float = 128.0,
) -> list[list[int]]:
    """Apply classic Atkinson error-diffusion dithering (6/8 error spread)."""
    height = len(grayscale_grid)
    width = len(grayscale_grid[0]) if height > 0 else 0
    work = [[float(px) for px in row] for row in grayscale_grid]
    out = [[0] * width for _ in range(height)]
    offsets = ((1, 0), (2, 0), (-1, 1), (0, 1), (1, 1), (0, 2))

    for y in range(height):
        for x in range(width):
            old_px = work[y][x]
            new_px = 255.0 if old_px >= threshold else 0.0
            out[y][x] = 1 if new_px > 0.0 else 0
            err = (old_px - new_px) / 8.0
            for dx, dy in offsets:
                nx = x + dx
                ny = y + dy
                if 0 <= nx < width and 0 <= ny < height:
                    work[ny][nx] += err
    return out


class Canvas128x64:
    """Minimal grayscale drawing canvas targeting the 128x64 OLED boot display."""

    def __init__(self, fill: float = 0.0) -> None:
        self.grid: list[list[float]] = [
            [fill for _ in range(OLED_WIDTH)] for _ in range(OLED_HEIGHT)
        ]

    def set_pixel(self, x: int, y: int, value: float = 255.0) -> None:
        if 0 <= x < OLED_WIDTH and 0 <= y < OLED_HEIGHT:
            self.grid[y][x] = max(0.0, min(255.0, value))

    def draw_hline(self, x: int, y: int, width: int, value: float = 255.0) -> None:
        for dx in range(width):
            self.set_pixel(x + dx, y, value)

    def draw_rect(self, x: int, y: int, width: int, height: int, value: float = 255.0) -> None:
        for dx in range(width):
            self.set_pixel(x + dx, y, value)
            self.set_pixel(x + dx, y + height - 1, value)
        for dy in range(height):
            self.set_pixel(x, y + dy, value)
            self.set_pixel(x + width - 1, y + dy, value)

    def fill_rect(self, x: int, y: int, width: int, height: int, value: float = 255.0) -> None:
        for dy in range(height):
            for dx in range(width):
                self.set_pixel(x + dx, y + dy, value)

    def draw_text(
        self,
        x: int,
        y: int,
        text: str,
        *,
        value: float = 255.0,
        spacing: int = 1,
    ) -> None:
        cursor_x = x
        for ch in text.upper():
            glyph = _FONT_5X7.get(ch, _FONT_5X7["?"])
            for row_idx, row_bits in enumerate(glyph):
                for col_idx in range(5):
                    if row_bits & (1 << (4 - col_idx)):
                        self.set_pixel(cursor_x + col_idx, y + row_idx, value)
            cursor_x += 5 + spacing

    def to_dithered_bitmap(self, *, threshold: float = 128.0) -> list[list[int]]:
        return atkinson_dither(self.grid, threshold=threshold)


def encode_monochrome_bmp_128x64(bitmap_rows: Sequence[Sequence[int]]) -> bytes:
    """Encode a 64x128 binary grid (0/1) into an exact 1,086-byte 1-bit Windows BMP."""
    if len(bitmap_rows) != OLED_HEIGHT or any(len(r) != OLED_WIDTH for r in bitmap_rows):
        raise ValueError(f"Expected {OLED_HEIGHT}x{OLED_WIDTH} bitmap grid")

    pixel_bytes = bytearray()
    # Windows BMP stores rows bottom-up (y = 63 .. 0)
    for y in range(OLED_HEIGHT - 1, -1, -1):
        row = bitmap_rows[y]
        for byte_idx in range(BMP_ROW_BYTES):
            packed = 0
            base_x = byte_idx * 8
            for bit in range(8):
                if row[base_x + bit]:
                    packed |= 1 << (7 - bit)
            pixel_bytes.append(packed)

    data_offset = 14 + 40 + 8
    file_header = struct.pack("<2sIHHI", b"BM", BMP_TOTAL_BYTES, 0, 0, data_offset)
    info_header = struct.pack(
        "<IIIHHIIIIII",
        40,  # BITMAPINFOHEADER size
        OLED_WIDTH,
        OLED_HEIGHT,
        1,  # planes
        OLED_BPP,  # 1-bit monochrome
        0,  # BI_RGB (uncompressed)
        BMP_PIXEL_DATA_BYTES,
        2835,  # 72 DPI X
        2835,  # 72 DPI Y
        2,  # colors used
        2,  # important colors
    )
    palette = struct.pack("<4B4B", 0, 0, 0, 0, 255, 255, 255, 0)
    return file_header + info_header + palette + bytes(pixel_bytes)


def decode_monochrome_bmp_128x64(data: bytes) -> list[list[int]]:
    """Decode a 128x64 1-bit uncompressed Windows BMP back into a 64x128 0/1 grid."""
    if len(data) < 62 or data[0:2] != b"BM":
        raise ValueError("Invalid BMP signature")
    data_offset = struct.unpack_from("<I", data, 10)[0]
    width, height, planes, bpp, compression = struct.unpack_from("<IIHHI", data, 18)
    if (width, height, planes, bpp, compression) != (OLED_WIDTH, OLED_HEIGHT, 1, OLED_BPP, 0):
        raise ValueError(
            f"Unsupported BMP spec: {width}x{height} planes={planes} bpp={bpp} comp={compression}"
        )
    if len(data) < data_offset + BMP_PIXEL_DATA_BYTES:
        raise ValueError("Truncated BMP pixel payload")

    rows: list[list[int]] = [[0] * OLED_WIDTH for _ in range(OLED_HEIGHT)]
    for file_row in range(OLED_HEIGHT):
        y = OLED_HEIGHT - 1 - file_row
        off = data_offset + file_row * BMP_ROW_BYTES
        for byte_idx in range(BMP_ROW_BYTES):
            val = data[off + byte_idx]
            base_x = byte_idx * 8
            for bit in range(8):
                rows[y][base_x + bit] = 1 if (val & (1 << (7 - bit))) else 0
    return rows


def render_project_boot_bmp(
    set_name: str,
    bpm: float,
    date_str: str,
    populated_banks: Sequence[str],
) -> bytes:
    """Render a stylized 128x64 1-bit startup BMP with Atkinson-dithered banner."""
    canvas = Canvas128x64(fill=0.0)
    # Subtle gradient header bar rendered smoothly through Atkinson dithering
    for y in range(15):
        shade = 190.0 - y * 4.5
        canvas.draw_hline(1, 1 + y, OLED_WIDTH - 2, value=shade)
    canvas.draw_rect(0, 0, OLED_WIDTH, OLED_HEIGHT, value=255.0)
    canvas.draw_text(6, 5, "OPEN404-LIVE", value=0.0)
    canvas.draw_hline(0, 17, OLED_WIDTH, value=255.0)

    clean_name = set_name.strip()[:19] or "UNTITLED SET"
    canvas.draw_text(5, 22, clean_name, value=255.0)
    canvas.draw_text(5, 33, f"BPM:{bpm:6.2f}", value=255.0)
    canvas.draw_text(74, 33, date_str[:8], value=175.0)

    bank_str = "".join(b.upper() for b in populated_banks if len(b) == 1)
    canvas.draw_text(5, 44, "BANKS:", value=220.0)
    for idx, ch in enumerate("ABCDEFGHIJ"):
        bx = 44 + idx * 8
        if ch in bank_str:
            canvas.fill_rect(bx, 43, 7, 9, value=255.0)
            canvas.draw_text(bx + 1, 44, ch, value=0.0)
        else:
            canvas.draw_rect(bx, 43, 7, 9, value=110.0)

    # Bottom decorative halftone stripe
    for x in range(2, OLED_WIDTH - 2):
        intensity = 60.0 + 140.0 * (x / float(OLED_WIDTH))
        canvas.set_pixel(x, 57, intensity)
        canvas.set_pixel(x, 58, intensity * 0.7)
        canvas.set_pixel(x, 59, intensity * 0.4)

    bitmap = canvas.to_dithered_bitmap()
    return encode_monochrome_bmp_128x64(bitmap)


def write_boot_bmp(
    output_path: Path,
    bmp_bytes: bytes,
    *,
    dry_run: bool = True,
    confirm: bool = False,
) -> Path | None:
    """Safely write a 128x64 1-bit startup BMP with dry_run=True and .bak guard."""
    if dry_run or not confirm:
        return None
    output_path.parent.mkdir(parents=True, exist_ok=True)
    backup = create_timestamped_backup(output_path)
    output_path.write_bytes(bmp_bytes)
    return backup
