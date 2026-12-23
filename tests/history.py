"""Check the saved-history step without the internet. Run from the repo root."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from history import CHART, DAY, PLAY, best_saved, merge, rolling, without_duplicates, write  # noqa: E402


def play(uts, artist, track):
    return (uts, artist, track, "album", "")


first = 100 * DAY
plays = [play(first - 7 * DAY, "B", "old"), play(first - 1, "a", "x"), play(first - 2, "a", "x"),
         play(first - 3, "É", "y"), play(first - 3, "E", "z"), play(first, "C", "late")]
charts = rolling(plays, first, first + DAY)
day = [dict(zip(CHART, row)) for row in charts if row[1] == first]
# Seven days up to midnight: the first second counts, midnight itself does not.
assert [(r["name"], r["playcount"], r["placement"]) for r in day] == [
    ("x", 2, 1), ("old", 1, 2), ("z", 1, 3), ("y", 1, 4)]
after = {r[2] for r in charts if r[1] == first + DAY}
assert "late" in after and "old" not in after
# Ties go by artist, then song, with punctuation first and case ignored.
ties = rolling([play(first - 1, "Zed", "b"), play(first - 2, "abe", "Two"), play(first - 3, "abe", "’98"),
                play(first - 4, "abe", "7")], first, first)
assert [r[2] for r in ties] == ["’98", "7", "Two", "b"]
assert rolling(plays, first, first) == rolling(plays[::-1], first, first)

assert without_duplicates([plays[1], plays[1], plays[2]]) == [plays[2], plays[1]]
assert merge([play(1, "a", "x"), play(5, "a", "gone")], [play(5, "a", "new")], 5) == [play(1, "a", "x"), play(5, "a", "new")]
with tempfile.TemporaryDirectory() as folder:
    runs = Path(folder)
    for year, kept in (("2025", plays[:2]), ("2026", plays)):
        (runs / year / "history").mkdir(parents=True)
        write(runs / year / "history/scrobbles.csv", PLAY, kept)
    found, source = best_saved(runs, first - 7 * DAY, first)
    assert source.parent.parent.name == "2026" and sorted(found) == sorted(plays[:-1])
    assert best_saved(runs / "nobody", 0, first) == ([], None)
print("History checks passed")
