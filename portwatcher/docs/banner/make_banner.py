"""Erzeugt das README-Logo als SVG (Deutsch/Englisch, hell/dunkel).

Das Logo im README war ein Codeblock: Am Handy bricht er nicht um und wird abgeschnitten.
Als SVG skaliert es mit der Bildschirmbreite. Logo, Kursverlauf und Kontrollleuchten kommen
aus ``portwatcher/banner.py`` und ``portwatcher/i18n.py``; die Buchstaben werden als Flächen
und Linien gezeichnet, nicht als Schrift, damit sie überall gleich aussehen.

    python docs/banner/make_banner.py        # im Ordner portwatcher/
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from portwatcher.banner import LAMPS, LOGO, SPARK  # noqa: E402
from portwatcher.i18n import T  # noqa: E402

CW, CH = 10.0, 20.0          # Zeichenzelle wie im Terminal (1:2)
D_H, D_V = 2.3, 1.9          # Abstand der Doppellinien ═ und ║ von der Zellmitte
SW = 1.25                    # Strichstärke der Schattenlinien
PAD = 6

THEMES = {
    "light": dict(fg="#1F2328", dim="#8C959F", spark="#3B8EEA", amber="#E69500"),
    "dark": dict(fg="#E6EDF3", dim="#6E7681", spark="#5FAFFF", amber="#FFAF00"),
}
FONT = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'DejaVu Sans Mono', 'Liberation Mono', monospace"
LEVEL = {c: i + 1 for i, c in enumerate("▁▂▃▄▅▆▇█")}


def _shadow(ch: str, x: float, y: float) -> list[str]:
    """Doppellinien der Box-Zeichen als Pfade."""
    cx, cy, a, b = x + CW / 2, y + CH / 2, D_H, D_V
    r, d = x + CW, y + CH
    return {
        "═": [f"M{x:.2f} {cy - a:.2f}H{r:.2f}", f"M{x:.2f} {cy + a:.2f}H{r:.2f}"],
        "║": [f"M{cx - b:.2f} {y:.2f}V{d:.2f}", f"M{cx + b:.2f} {y:.2f}V{d:.2f}"],
        "╔": [f"M{r:.2f} {cy - a:.2f}H{cx - b:.2f}V{d:.2f}", f"M{r:.2f} {cy + a:.2f}H{cx + b:.2f}V{d:.2f}"],
        "╗": [f"M{x:.2f} {cy - a:.2f}H{cx + b:.2f}V{d:.2f}", f"M{x:.2f} {cy + a:.2f}H{cx - b:.2f}V{d:.2f}"],
        "╚": [f"M{cx - b:.2f} {y:.2f}V{cy + a:.2f}H{r:.2f}", f"M{cx + b:.2f} {y:.2f}V{cy - a:.2f}H{r:.2f}"],
        "╝": [f"M{cx + b:.2f} {y:.2f}V{cy + a:.2f}H{x:.2f}", f"M{cx - b:.2f} {y:.2f}V{cy - a:.2f}H{x:.2f}"],
    }.get(ch, [])


def logo(lines: list[str], colour: str) -> str:
    fill, line = [], []
    for row, text in enumerate(lines):
        y = PAD + row * CH
        col = 0
        while col < len(text):
            if text[col] == "█":
                start = col
                while col < len(text) and text[col] == "█":
                    col += 1
                x0, x1 = PAD + start * CW, PAD + col * CW
                fill.append(f"M{x0:.2f} {y - 0.15:.2f}H{x1:.2f}V{y + CH + 0.15:.2f}H{x0:.2f}Z")
                continue
            line += _shadow(text[col], PAD + col * CW, y)
            col += 1
    return (f'<path d="{"".join(line)}" fill="none" stroke="{colour}" stroke-width="{SW}" '
            f'stroke-linecap="square" opacity="0.5"/>\n  <path d="{"".join(fill)}" fill="{colour}"/>')


def svg(lang: str, th: dict) -> str:
    lines = LOGO.splitlines()
    lw = max(len(line) for line in lines) * CW
    w = lw + 2 * PAD
    sp_top, sp_h = PAD + len(lines) * CH + 18, 30
    fs = 26
    lamp_y = sp_top + sp_h + 22 + fs * 0.8
    h = lamp_y + fs * 0.35 + PAD

    step = lw / len(SPARK)
    bars = []
    for i, ch in enumerate(SPARK):
        bh = sp_h * LEVEL[ch] / 8
        bars.append(f"M{PAD + i * step + 2:.1f} {sp_top + sp_h - bh:.1f}h{step - 4:.1f}v{bh:.1f}h{4 - step:.1f}Z")

    t = T(lang)
    items = [(t(f"lamp.{key}"), lit) for key, lit in LAMPS]
    cw = 0.6 * fs
    gap = 3 * cw
    widths = [(2 + len(name)) * cw for name, _ in items]
    x = PAD + (lw - sum(widths) - gap * (len(items) - 1)) / 2
    rad, cy = 0.36 * fs, lamp_y - 0.33 * fs
    lamps = []
    for (name, lit), wd in zip(items, widths):
        cx = x + cw / 2
        ring = th["amber"] if lit else th["dim"]
        lamps.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{rad:.1f}" fill="none" stroke="{ring}" stroke-width="2.2"/>')
        if lit:
            lamps.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{rad * 0.55:.1f}" fill="{th["amber"]}"/>')
        lamps.append(f'<text x="{x + 2 * cw:.1f}" y="{lamp_y:.1f}" fill="{th["fg"] if lit else th["dim"]}">{name}</text>')
        x += wd + gap

    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" width="{w:.0f}" '
            f'height="{h:.0f}" role="img" aria-label="PortWatcher">\n  <title>PortWatcher</title>\n'
            f'  {logo(lines, th["fg"])}\n'
            f'  <path d="{"".join(bars)}" fill="{th["spark"]}"/>\n'
            f'  <g font-family="{FONT}" font-size="{fs}">{"".join(lamps)}</g>\n</svg>\n')


if __name__ == "__main__":
    for lang in ("en", "de"):
        for theme, th in THEMES.items():
            out = HERE / f"banner-{lang}-{theme}.svg"
            out.write_text(svg(lang, th), encoding="utf-8")
            print(out.relative_to(HERE.parents[1]))
