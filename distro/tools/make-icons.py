#!/usr/bin/env python3
"""Generates Nour's 3D icon set (SVG): a glossy tile with thickness, a soft shadow and an extruded
glyph. Only gradients, paths and opacity are used, so the icons render the same in the Hub
(WebEngine) and on the desktop (Qt SVG, which ignores SVG filters).

    python3 distro/tools/make-icons.py   # writes the Hub's icons and the desktop icons"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HUB = ROOT / "ai-core/nour_ai/hub/static/icons"
DESKTOP = ROOT / "distro/config/includes.chroot/usr/share/icons/hicolor/scalable/apps"

# name: (top colour, bottom colour, side colour, glyph)
GLYPHS = {
    "home": '<path d="M72 124 128 78l56 46M88 112v58h28v-34h24v34h28v-58"/>',
    "assistant": ('<circle cx="128" cy="122" r="22" class="fill"/>'
                  '<path d="M128 66v14M128 164v14M72 122h14M170 122h14M88 82l10 10M158 152l10 10M88 162l10-10M158 92l10-10"/>'),
    "archive": '<path d="M70 82h116v30H70zM80 112v62h96v-62M112 138h32"/>',
    "office": '<path d="M90 66h52l26 26v86H90zM142 66v26h26M106 120h46M106 144h46"/>',
    "mail": '<path d="M68 86h120v76H68zM70 90l58 44 58-44"/>',
    "meet": '<path d="M62 92h86v64H62zM148 112l42-22v68l-42-22"/>',
    "settings": ('<path d="M70 90h116M70 124h116M70 158h116"/>'
                 '<circle cx="104" cy="90" r="13" class="fill"/><circle cx="154" cy="124" r="13" class="fill"/>'
                 '<circle cx="118" cy="158" r="13" class="fill"/>'),
    "join": '<path d="M118 70h50v116h-50M70 128h74M120 102l26 26-26 26"/>',
    "minutes": '<path d="M90 66h76v112H90zM106 92h44M106 114h44M106 136h28M146 150l10 10 18-22"/>',
}
COLORS = {
    "home": ("#9D8CFA", "#5B47D6", "#3A2A9E"),
    "assistant": ("#FFD36E", "#E0870F", "#9E5A04"),
    "archive": ("#4FD6CD", "#138A83", "#0A5C57"),
    "office": ("#6CB4FF", "#2560D4", "#18419A"),
    "mail": ("#FF9A7A", "#E2493A", "#A32F27"),
    "meet": ("#66E097", "#1C9C58", "#116B3B"),
    "settings": ("#AEB9C8", "#5E6C80", "#3D4858"),
    "join": ("#5BC8F5", "#1479C9", "#0D5290"),
    "minutes": ("#C49BFF", "#7E46D8", "#55289E"),
}


def icon(name: str) -> str:
    top, bottom, side = COLORS[name]
    g = GLYPHS[name]
    glyph = lambda stroke, fill, extra="": (
        f'<g fill="none" stroke="{stroke}" stroke-width="15" stroke-linecap="round" stroke-linejoin="round" {extra}>'
        + g.replace('class="fill"', f'fill="{fill}" stroke="none"') + "</g>")
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
<defs>
  <linearGradient id="face" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient>
  <linearGradient id="gloss" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
  <linearGradient id="rim" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".7"/><stop offset=".35" stop-color="#fff" stop-opacity="0"/></linearGradient>
  <linearGradient id="glyph" gradientUnits="userSpaceOnUse" x1="0" y1="60" x2="0" y2="190"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#EEF2F8"/></linearGradient>
  <radialGradient id="shadow" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#0B1220" stop-opacity=".38"/><stop offset="1" stop-color="#0B1220" stop-opacity="0"/></radialGradient>
</defs>
<ellipse cx="128" cy="236" rx="100" ry="14" fill="url(#shadow)"/>
<rect x="22" y="30" width="212" height="200" rx="54" fill="{side}"/>
<rect x="22" y="18" width="212" height="200" rx="54" fill="url(#face)"/>
<rect x="23.5" y="19.5" width="209" height="197" rx="52.5" fill="none" stroke="url(#rim)" stroke-width="3"/>
<path d="M76 20h104a54 54 0 0 1 54 54v8c-40 18-170 18-212 0v-8a54 54 0 0 1 54-54z" fill="url(#gloss)"/>
{glyph(side, side, 'opacity=".55" transform="translate(0 8)"')}
{glyph(side, side, 'opacity=".35" transform="translate(0 4)"')}
{glyph("url(#glyph)", "url(#glyph)")}
</svg>
'''


def app_icon() -> str:
    """The Nour mark: a 3D sun on a deep night tile."""
    rays = "".join(f'<rect x="122" y="46" width="12" height="30" rx="6" transform="rotate({a} 128 124)"/>' for a in range(0, 360, 45))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
<defs>
  <linearGradient id="face" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#24324A"/><stop offset="1" stop-color="#0E1522"/></linearGradient>
  <linearGradient id="gloss" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".28"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
  <linearGradient id="rim" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".45"/><stop offset=".35" stop-color="#fff" stop-opacity="0"/></linearGradient>
  <radialGradient id="sun" cx=".38" cy=".32" r=".75"><stop offset="0" stop-color="#FFF3C4"/><stop offset=".45" stop-color="#FFC24A"/><stop offset="1" stop-color="#D97706"/></radialGradient>
  <radialGradient id="glow" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#FFC24A" stop-opacity=".55"/><stop offset="1" stop-color="#FFC24A" stop-opacity="0"/></radialGradient>
  <linearGradient id="ray" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFE08A"/><stop offset="1" stop-color="#F59E0B"/></linearGradient>
  <radialGradient id="shadow" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#000" stop-opacity=".4"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>
</defs>
<ellipse cx="128" cy="236" rx="100" ry="14" fill="url(#shadow)"/>
<rect x="22" y="30" width="212" height="200" rx="54" fill="#070B12"/>
<rect x="22" y="18" width="212" height="200" rx="54" fill="url(#face)"/>
<rect x="23.5" y="19.5" width="209" height="197" rx="52.5" fill="none" stroke="url(#rim)" stroke-width="3"/>
<circle cx="128" cy="124" r="86" fill="url(#glow)"/>
<g fill="#9E5A04" opacity=".6" transform="translate(0 5)">{rays}</g>
<g fill="url(#ray)">{rays}</g>
<circle cx="128" cy="130" r="34" fill="#9E5A04" opacity=".6"/>
<circle cx="128" cy="124" r="34" fill="url(#sun)"/>
<ellipse cx="118" cy="110" rx="14" ry="8" fill="#fff" opacity=".55"/>
<path d="M76 20h104a54 54 0 0 1 54 54v8c-40 18-170 18-212 0v-8a54 54 0 0 1 54-54z" fill="url(#gloss)"/>
</svg>
'''


def main() -> None:
    HUB.mkdir(parents=True, exist_ok=True)
    DESKTOP.mkdir(parents=True, exist_ok=True)
    for name in GLYPHS:
        svg = icon(name)
        (HUB / f"{name}.svg").write_text(svg)
        if name in ("assistant", "archive", "office", "mail", "meet", "minutes"):
            (DESKTOP / f"nour-{name}.svg").write_text(svg)
    (HUB / "nour.svg").write_text(app_icon())
    (DESKTOP / "nour.svg").write_text(app_icon())
    print(f"icons written to {HUB} and {DESKTOP}")


if __name__ == "__main__":
    main()
