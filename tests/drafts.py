"""Caption drafts, caption claims and title matching. Run: python3 tests/drafts.py"""
import datetime as dt
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import drafts
import moments

SLOT = {"frame": 200, "length": 200, "limit": 66, "lead": True, "date": dt.date(2026, 3, 1), "context": ["#1 is Paper Moon"],
        "options": [{"name": "Paper Moon", "artist": "Ana Reyes", "kind": "new_1",
                     "facts": ["took #1 from Blue Car", "reached #1 9 hours after entering", "14 days in the top 12 so far"]}]}

for slot in (SLOT, {**SLOT, "limit": 24}):
    (frame, line), = drafts.write([slot])
    assert frame == 200 and "**Paper Moon**" in line and not moments.problems_in(line, slot), line
    assert drafts.write([slot]) == [(frame, line)]

MINE = "**Paper Moon** paid 9 hours of dues."
assert drafts.write([SLOT], {"200": MINE}) == [(200, MINE)]                                     # an edited caption stays
assert drafts.write([SLOT], {"200": "**Paper Moon** is back."})[0][1] != "**Paper Moon** is back."   # unless untrue
TWO = {**SLOT, "options": [{"name": "Love", "artist": "A", "kind": "entry", "facts": ["just entered the top 12 for the first time this year"]},
                           {"name": "Love Me", "artist": "B", "kind": "comeback", "facts": ["back in the top 12 after 9 days away"]}]}
assert drafts.claims("**Love** is back.", TWO) and not drafts.claims("**Love Me** is back.", TWO)

for line, fine in [("**Paper Moon** took 9 hours.", True), ("**Paper Moon** is back on top.", False),
                   ("**Paper Moon** bows out.", False), ("14 days in the top 12 for **Paper Moon**.", True),
                   ("14 days at #1 for **Paper Moon**.", False), ("**Paper Moon** wins a photo finish.", False)]:
    assert (not drafts.claims(line, SLOT)) == fine, (line, drafts.claims(line, SLOT))

try:
    import numpy, PIL, requests  # noqa: F401  only in the producer's environment
except ImportError:
    print("title matching skipped: run with the producer's Python")
else:
    with tempfile.TemporaryDirectory() as run:
        (Path(run) / "history").mkdir()
        (Path(run) / "history/scrobbles.csv").write_text("uts,artist,track,album,image\n")
        os.environ["VELVIZ_RUN"] = run
        import assets
        assert assets.norm("With Heaven On Top") != assets.norm("With The Beatles")
        assert assets.norm("Stay With Me") != assets.norm("Stay")
        assert assets.norm("Stay (with Ana Reyes)") == assets.norm("Stay") == assets.norm("Stay feat. Ana Reyes")
        assert assets.edition("Paper Moon (Deluxe Edition)") == assets.edition("Paper Moon")
print("ok")
