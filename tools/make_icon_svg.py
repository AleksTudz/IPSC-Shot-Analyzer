"""Write assets/icon.svg from the very polygons the end screen draws.

The icon is the IPSC target the app puts on its result screen, so it is generated from
`ipsc.targets` and `ipsc.theme` rather than traced by hand: change the target or the zone
colours and the icon follows, instead of slowly drifting away from the thing it depicts.

    python tools/make_icon_svg.py [--brackets]

Then run tools/make_icons.py to render the png, ico and icns the builds need.
"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from ipsc.targets import IPSC_RATIO, _T_A, _T_C, _T_OUTER  # noqa: E402
from ipsc.theme import DEFAULT_COLORS  # noqa: E402

S = 512                      # the icon is square; the target is not, so it is fitted inside
MARGIN_Y = 34                # room for the rounded corners to breathe
H = S - 2 * MARGIN_Y
W = H / IPSC_RATIO
CX, TOP = S / 2, MARGIN_Y

BRACKETS = "--brackets" in sys.argv


def zone(name: str, fallback: str) -> str:
    return str(DEFAULT_COLORS.get(name, fallback))


D, C, A = zone("zone_d", "#C9824A"), zone("zone_c", "#D9B85C"), zone("zone_a", "#6FA35A")


def pts(poly):
    return " ".join(f"{CX + x * W:.1f},{TOP + y * H:.1f}" for x, y in poly)


def hole(x, y, r):
    """A hit, drawn as the result screen draws one: dark, with a torn pale rim."""
    cx, cy = CX + x * W, TOP + y * H
    return (f'    <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r * W:.1f}" fill="#120f0e"/>\n'
            f'    <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r * W:.1f}" fill="none" '
            f'stroke="#ffecbe" stroke-opacity="0.45" stroke-width="{r * W * 0.42:.1f}"/>\n')


brackets = ""
if BRACKETS:
    brackets = '''
  <g stroke="#ffc766" stroke-width="14" stroke-linecap="square" fill="none" opacity="0.85">
    <path d="M78 136 L78 90 L124 90"/>
    <path d="M434 136 L434 90 L388 90"/>
    <path d="M78 376 L78 422 L124 422"/>
    <path d="M434 376 L434 422 L388 422"/>
  </g>
'''

svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {S} {S}" width="{S}" height="{S}">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#1b2430"/>
      <stop offset="1" stop-color="#0c1117"/>
    </linearGradient>
  </defs>

  <rect x="0" y="0" width="{S}" height="{S}" rx="114" fill="url(#bg)"/>
  <rect x="7" y="7" width="{S - 14}" height="{S - 14}" rx="108" fill="none" stroke="#2a3542" stroke-width="6"/>
{brackets}
  <!-- the IPSC target of the result screen: D, C and A, in the same colours -->
  <g stroke="#0a0a0a" stroke-opacity="0.8" stroke-width="7" stroke-linejoin="round">
    <polygon points="{pts(_T_OUTER)}" fill="{D}"/>
    <polygon points="{pts(_T_C)}" fill="{C}"/>
    <polygon points="{pts(_T_A)}" fill="{A}"/>
  </g>

  <!-- a group in the A zone, as the end screen punches them. Three on a diagonal, not two
       side by side: a symmetric pair inside a narrow zone reads as a pair of eyes. -->
  <g>
{hole(-0.040, 0.250, 0.052)}{hole(0.042, 0.315, 0.052)}{hole(-0.018, 0.390, 0.052)}  </g>
</svg>
'''
out = os.path.join(HERE, "assets", "icon.svg")
with open(out, "w", encoding="utf-8") as fh:
    fh.write(svg)
print(f"wrote {out}  (zones D={D} C={C} A={A}, brackets={BRACKETS})")
