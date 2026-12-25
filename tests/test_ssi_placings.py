"""Where a shooter came on a stage, worked out from the published rows."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ipsc.models import Shooter
from ipsc.ssi_public import PublicRow, apply_placings, placings

rows = [
    PublicRow("Aleks", "Tudzarovski", division="Optics", hit_factor=8.40),
    PublicRow("Jens", "Eriksson", division="Optics", hit_factor=9.10),
    PublicRow("Per", "Nilsson", division="Optics", hit_factor=6.20),
    PublicRow("Lars", "Berg", division="Production", hit_factor=9.90),
    PublicRow("Nina", "Holm", division="Production", hit_factor=7.00),
]

# --- division and combined are different questions ------------------------
d, d_of, c, c_of = placings(rows, rows[0])          # Aleks: 2nd of 3 Optics, 3rd of 5 overall
assert (d, d_of, c, c_of) == (2, 3, 3, 5), (d, d_of, c, c_of)
assert placings(rows, rows[1])[:2] == (1, 3), "top of his division"
assert placings(rows, rows[3])[2:] == (1, 5), "best hit factor on the stage"
assert placings(rows, rows[2]) == (3, 3, 5, 5), "last in both"

# --- ranked on hit factor, not on the order the page happened to list -----
shuffled = [rows[2], rows[0], rows[4], rows[1], rows[3]]
assert placings(shuffled, rows[0]) == (2, 3, 3, 5), "the order of the page must not matter"

# --- other ways a stage gets ranked ---------------------------------------
pct = [PublicRow("A", "A", division="Open", stage_pct=100.0),
       PublicRow("B", "B", division="Open", stage_pct=72.5)]
assert placings(pct, pct[1])[:2] == (2, 2)
pts = [PublicRow("A", "A", division="Open", points=120.0),
       PublicRow("B", "B", division="Open", points=140.0)]
assert placings(pts, pts[0])[:2] == (2, 2)

# --- a row with no division has no division placing, only a combined one ----
nodiv = [PublicRow("A", "A", hit_factor=5.0), PublicRow("B", "B", hit_factor=6.0)]
assert placings(nodiv, nodiv[0]) == (0, 0, 2, 2)

# --- one shooter on the stage -------------------------------------------
solo = [PublicRow("A", "A", division="Open", hit_factor=5.0)]
assert placings(solo, solo[0]) == (1, 1, 1, 1)

# --- and it lands on the shooter --------------------------------------
sh = Shooter("Aleks", "Tudzarovski")
assert (sh.stage_place, sh.combined_place) == (0, 0), "nothing is known by default"
apply_placings(sh, rows, rows[0])
assert (sh.stage_place, sh.stage_place_of) == (2, 3)
assert (sh.combined_place, sh.combined_place_of) == (3, 5)
print("OK")
