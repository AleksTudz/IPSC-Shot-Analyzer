"""The GitHub page and the changelog have to say what is new in this version before it goes out."""
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
from ipsc import __version__, i18n  # noqa: E402

readme = (root / "README.md").read_text(encoding="utf-8")
log = (root / "CHANGELOG.md").read_text(encoding="utf-8")
new = re.search(r"^## What's new in (\S+)\n(.*?)^## ", readme, re.M | re.S)
assert new, "the README has no part about what is new"
assert new[1] == __version__, f"the README tells what is new in {new[1]}, but this is {__version__}"
assert len(new[2].strip()) > 80, "the README says too little about what is new"
top = re.search(r"^## \[([\d.]+)\]", log, re.M)
assert top and top[1] == __version__, f"the changelog starts with {top and top[1]}, but this is {__version__}"
gone = [p for p in re.findall(r'(?:src="|\]\()(docs/[^")]+)', readme) if not (root / p).exists()]
assert not gone, f"pictures missing: {gone}"
heads = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^#+ (.+)$", readme, re.M)}
dead = [a for a in re.findall(r"\]\(#([^)]+)\)", readme) if a not in heads]
assert not dead, f"links to parts that are not there: {dead}"
for name in ("English", "Swedish", "German", "Italian", "French", "Spanish"):
    assert name in readme, name
assert len(i18n.LANGUAGES) == 6, "a language was added: put it in the README too"
print("README and changelog are up to date for", __version__)
print("OK")
