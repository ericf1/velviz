"""Check the choice of music for the Artists version."""
import csv
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import playing
from playing import award_songs, distinct, write


def follow(songs):
    return playing.follow(songs, shortest=120)


# The music follows the artist's top song, but not a brief one.
assert follow("a" * 200 + "b" * 120) == list("a" * 200 + "b" * 120)
assert follow("a" * 200 + "b" * 119 + "a" * 10) == list("a" * 329)
assert follow("a" * 200 + "b" * 50 + "c" * 150) == list("a" * 250 + "c" * 150)
# A brief song at the start gives way to the first long one; a short time at #1 has one song.
assert follow("a" * 36 + "b" * 400) == list("b" * 436)
assert follow("a" * 10 + "b" * 30 + "a" * 5) == list("b" * 45)

plays = {"X": Counter(a=9, b=7, c=5), "Y": Counter(d=1)}
assert award_songs([("X", "a"), ("X", None), ("X", None)], plays) == ["a", "b", "c"]
assert award_songs([("X", None), ("X", "a"), ("Y", None)], plays) == ["b", "a", "d"]
assert award_songs([("Y", "d"), ("Y", None)], plays) == ["d", "d"]

z = "\u200b"
assert distinct([("X", "Home")] * 2 + [("Y", "Home")] * 2 + [("Z", "Home"), ("Z", "a")]) == [
    "Home", "Home", "Home" + z, "Home" + z, "Home", "a"]

with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "playing.csv"
    write(path, [("X", "Home")] * 3 + [("Y", "Home")] * 2 + [("Y", "d, e")])
    with path.open(encoding="utf-8", newline="") as file:
        assert list(csv.reader(file)) == [["frame", "name"], ["0", "Home"], ["3", "Home"], ["5", "d, e"]]
print("Playing checks passed")
