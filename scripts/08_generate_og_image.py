"""08_generate_og_image.py — Auto-generate a 1200x630 Open Graph preview PNG using Python stdlib only.

Outputs:
  - public/og-card.png (1200x630 RGB PNG with live LFC rank, points, 5-match xGD, projections & GD bar chart)

Uses only Python standard library (`struct`, `zlib`, `pathlib`) per AGENTS.md dependency rules.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path
from typing import Any

from config import PUBLIC_DATA_DIR, ROOT_DIR, read_json

WIDTH = 1200
HEIGHT = 630

# Crisp 5x7 uppercase + digit + symbol bitmap font (each row is a 5-bit mask, MSB on left)
FONT_5X7: dict[str, list[str]] = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    "D": ["11100", "10010", "10001", "10001", "10001", "10010", "11100"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01110"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "I": ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
    "J": ["00111", "00010", "00010", "00010", "10010", "10010", "01100"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "Q": ["01110", "10001", "10001", "10001", "10101", "10010", "01101"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    "W": ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
    "X": ["10001", "10001", "01010", "00100", "01010", "10001", "10001"],
    "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00110", "01000", "10000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["01110", "10000", "11110", "10001", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00001", "01110"],
    "+": ["00000", "00100", "00100", "11111", "00100", "00100", "00000"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    ",": ["00000", "00000", "00000", "00000", "00100", "00100", "01000"],
    ":": ["00000", "01100", "01100", "00000", "01100", "01100", "00000"],
    "/": ["00001", "00010", "00010", "00100", "01000", "01000", "10000"],
    "%": ["11001", "11010", "00010", "00100", "01000", "01011", "10011"],
    "(": ["00010", "00100", "01000", "01000", "01000", "00100", "00010"],
    ")": ["01000", "00100", "00010", "00010", "00010", "00100", "01000"],
    "?": ["01110", "10001", "00001", "00110", "00100", "00000", "00100"],
    "|": ["00100", "00100", "00100", "00100", "00100", "00100", "00100"],
    " ": ["00000", "00000", "00000", "00000", "00000", "00000", "00000"],
}


class Canvas:
    def __init__(self, width: int, height: int, bg: tuple[int, int, int]) -> None:
        self.w = width
        self.h = height
        r, g, b = bg
        self.buf = bytearray([r, g, b] * (width * height))

    def fill_rect(self, x: int, y: int, w: int, h: int, color: tuple[int, int, int]) -> None:
        x0 = max(0, x)
        y0 = max(0, y)
        x1 = min(self.w, x + w)
        y1 = min(self.h, y + h)
        if x1 <= x0 or y1 <= y0:
            return
        row_bytes = bytes(color) * (x1 - x0)
        stride = self.w * 3
        for yy in range(y0, y1):
            start = yy * stride + x0 * 3
            self.buf[start : start + len(row_bytes)] = row_bytes

    def stroke_rect(self, x: int, y: int, w: int, h: int, color: tuple[int, int, int], t: int = 2) -> None:
        self.fill_rect(x, y, w, t, color)
        self.fill_rect(x, y + h - t, w, t, color)
        self.fill_rect(x, y, t, h, color)
        self.fill_rect(x + w - t, y, t, h, color)

    def fill_circle(self, cx: int, cy: int, radius: int, color: tuple[int, int, int]) -> None:
        r2 = radius * radius
        stride = self.w * 3
        r, g, b = color
        for dy in range(-radius, radius + 1):
            yy = cy + dy
            if yy < 0 or yy >= self.h:
                continue
            for dx in range(-radius, radius + 1):
                if dx * dx + dy * dy <= r2:
                    xx = cx + dx
                    if 0 <= xx < self.w:
                        idx = yy * stride + xx * 3
                        self.buf[idx] = r
                        self.buf[idx + 1] = g
                        self.buf[idx + 2] = b

    def draw_text(
        self,
        x: int,
        y: int,
        text: str,
        scale: int,
        color: tuple[int, int, int],
        bold: bool = False,
    ) -> int:
        cursor = x
        step = 6 * scale
        for ch in text.upper():
            glyph = FONT_5X7.get(ch, FONT_5X7[" "])
            for ry, row in enumerate(glyph):
                for rx, bit in enumerate(row):
                    if bit == "1":
                        self.fill_rect(cursor + rx * scale, y + ry * scale, scale, scale, color)
                        if bold:
                            self.fill_rect(cursor + rx * scale + 1, y + ry * scale, scale, scale, color)
            cursor += step
        return cursor

    def text_width(self, text: str, scale: int) -> int:
        if not text:
            return 0
        return len(text) * 6 * scale - scale

    def save_png(self, path: Path) -> None:
        raw = bytearray()
        stride = self.w * 3
        for y in range(self.h):
            raw.append(0)  # filter type 0 (None)
            raw.extend(self.buf[y * stride : (y + 1) * stride])

        def chunk(tag: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        ihdr = struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)
        idat = zlib.compress(bytes(raw), level=6)
        png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(png)


def run() -> Path:
    summary = read_json(PUBLIC_DATA_DIR / "summary.json", {}) or {}
    projection = read_json(PUBLIC_DATA_DIR / "projection.json", {}) or {}
    matches_data = read_json(PUBLIC_DATA_DIR / "matches.json", {}) or {}

    season = summary.get("season") or "2026-27"
    pos_ord = summary.get("position_ordinal") or "—"
    pts = summary.get("points", 0)
    record = summary.get("record_str") or "0-0-0"
    xgd5 = float(summary.get("rolling_5_xgd") or 0.0)
    proj_pts = projection.get("projected_points", 0)
    top4_pct = projection.get("top4_pct", 0)
    cl_top8 = projection.get("cl_top8_pct")
    cl_sim = projection.get("cl_simulated", False)
    updated_short = (summary.get("updated_at") or "")[:10]

    pl_played = [
        m for m in (matches_data.get("matches") or [])
        if m.get("competition_code") == "PL" and m.get("status") == "FINISHED"
    ]

    # Colors matching main.css editorial design system
    RED = (200, 16, 46)
    TEAL = (0, 178, 169)
    TEAL_DARK = (0, 133, 126)
    GREEN = (22, 163, 74)
    LOSS_RED = (220, 38, 38)
    WHITE = (255, 255, 255)
    BG_SUBTLE = (248, 249, 250)
    BORDER = (225, 229, 235)
    INK = (17, 24, 39)
    MUTED = (100, 116, 139)

    c = Canvas(WIDTH, HEIGHT, WHITE)

    # Top Liverpool Red masthead bar
    c.fill_rect(0, 0, WIDTH, 92, RED)
    c.fill_circle(58, 46, 10, TEAL)
    c.draw_text(84, 31, "LFC DATA BOT", 4, WHITE, bold=True)
    right_tag = f"{season} SEASON"
    rt_w = c.text_width(right_tag, 3)
    c.draw_text(WIDTH - 52 - rt_w, 35, right_tag, 3, (255, 228, 232))

    # Hero title & live subtitle
    c.draw_text(52, 124, "HOW ARE LIVERPOOL DOING?", 6, INK, bold=True)
    sub_line = f"PREMIER LEAGUE: {pos_ord} ({pts} PTS, {record})  |  UPDATED {updated_short}"
    c.draw_text(52, 184, sub_line, 3, MUTED)

    # 4 KPI Cards across the middle
    cards: list[tuple[str, str, tuple[int, int, int]]] = [
        ("PREMIER LEAGUE", f"{pos_ord} / {pts} PTS", RED),
        ("5-MATCH XGD", f"{xgd5:+.2f}", GREEN if xgd5 >= 0 else LOSS_RED),
        ("PROJECTED PTS", f"{proj_pts:.1f}", INK),
        (
            "TOP 4 / CL TOP 8" if (cl_sim and cl_top8 is not None) else "TOP 4 ODDS",
            f"{top4_pct:.0f}% / {cl_top8:.0f}%" if (cl_sim and cl_top8 is not None) else f"{top4_pct:.1f}%",
            TEAL_DARK,
        ),
    ]

    card_y = 236
    card_h = 136
    card_gap = 20
    card_w = (WIDTH - 104 - 3 * card_gap) // 4

    for idx, (label, val, accent) in enumerate(cards):
        cx = 52 + idx * (card_w + card_gap)
        c.fill_rect(cx, card_y, card_w, card_h, BG_SUBTLE)
        c.stroke_rect(cx, card_y, card_w, card_h, BORDER, t=2)
        c.fill_rect(cx, card_y, card_w, 6, accent)
        c.draw_text(cx + 18, card_y + 24, label, 2, MUTED)
        val_scale = 5 if len(val) <= 7 else (4 if len(val) <= 10 else 3)
        c.draw_text(cx + 18, card_y + 66, val, val_scale, accent, bold=True)

    # Bottom panel: Recent Premier League Goal Differential diverging bar chart
    panel_x, panel_y, panel_w, panel_h = 52, 404, WIDTH - 104, 162
    c.fill_rect(panel_x, panel_y, panel_w, panel_h, BG_SUBTLE)
    c.stroke_rect(panel_x, panel_y, panel_w, panel_h, BORDER, t=2)
    c.draw_text(panel_x + 20, panel_y + 16, "PREMIER LEAGUE MATCH-BY-MATCH GOAL DIFFERENTIAL", 2, MUTED)

    recent = pl_played[-20:]
    if recent:
        zero_y = panel_y + 104
        c.fill_rect(panel_x + 20, zero_y, panel_w - 40, 2, (148, 163, 184))
        max_gd = max(3, max(abs(int(m.get("gd") or 0)) for m in recent))
        slot_w = (panel_w - 48) // max(len(recent), 12)
        bar_w = max(14, min(36, slot_w - 10))
        scale_h = 44 / max_gd

        for idx, m in enumerate(recent):
            gd = int(m.get("gd") or 0)
            bx = panel_x + 26 + idx * slot_w
            if gd > 0:
                bh = max(6, int(round(gd * scale_h)))
                c.fill_rect(bx, zero_y - bh, bar_w, bh, GREEN)
            elif gd < 0:
                bh = max(6, int(round(abs(gd) * scale_h)))
                c.fill_rect(bx, zero_y + 2, bar_w, bh, LOSS_RED)
            else:
                c.fill_circle(bx + bar_w // 2, zero_y + 1, 7, (148, 163, 184))

    # Footer URL strip
    c.draw_text(52, 588, "SPANDALAI26.GITHUB.IO/LFCDATABOT", 2, RED, bold=True)
    footer_right = "OPTA XG  |  MONTE CARLO  |  REAL 1995-2026 HISTORY"
    fr_w = c.text_width(footer_right, 2)
    c.draw_text(WIDTH - 52 - fr_w, 588, footer_right, 2, MUTED)

    out_path = ROOT_DIR / "public" / "og-card.png"
    c.save_png(out_path)
    print(f"[08_generate_og_image] Generated {WIDTH}x{HEIGHT} Open Graph card at public/og-card.png ({out_path.stat().st_size} bytes)")
    return out_path


if __name__ == "__main__":
    run()
