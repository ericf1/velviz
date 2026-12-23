"""Check the caption facts and the sentence checker. Run from the repo root."""
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from moments import FIRST_SLOT, GAP, LEAD_SHORTEST, LONGEST, ROWS, SHORTEST, check, check_music, find, numbers, repeats, scan, with_music, write_options  # noqa: E402

PER_DAY = 40


def chart(spells, artist=lambda song: f"Artist {song}"):
    """Build frames from [(leading song, plays, days)] over eleven steady rows."""
    frames = []
    for leader, plays, length in spells:
        for _ in range(length * PER_DAY):
            songs = [leader] + [f"filler{i}" for i in range(ROWS - 1)]
            rows = [{"placement": i + 1, "name": s, "artist": artist(s), "song_id": s,
                     "average_pc": plays, "cum_pc": len(frames),
                     "playcount": float(plays if i == 0 else 5)} for i, s in enumerate(songs)]
            frames.append((datetime(2026, 1, 1) + timedelta(minutes=36) * len(frames), rows))
    return frames


def facts(slots, name):
    return " | ".join(f for s in slots for o in s["options"] if o["name"] == name for f in o["facts"])


story = chart([("a", 20, 15), ("b", 30, 12), ("a", 20, 9), ("c", 50, 14)])
slots = find(story)
events = scan(story, "songs")
assert slots[0]["frame"] >= FIRST_SLOT
for s, after in zip(slots, slots[1:]):
    assert (LEAD_SHORTEST if s["lead"] else SHORTEST) <= s["length"] <= LONGEST and s["frame"] + s["length"] + GAP <= after["frame"]
    # A caption starts on its event and leaves before the event stops being true.
    assert any(e["frame"] == s["frame"] and e["held"] >= s["length"] for e in events)
said = " | ".join(f"{e['key']}: " + "; ".join(e["facts"]) for e in events)
assert "b: took #1 from a; a had been #1 for 15 days" in said
assert "a: took #1 from b; b had been #1 for 12 days; back at #1 after 12 days" in said
assert "b: 30 plays in 7 days, the most of any song so far this year" in said
assert "a: #1 for 10 days in a row" in said
assert "took #1 from a" in facts(slots, "b")
album = " | ".join(f for e in scan(story, "albums") for f in e["facts"])
assert "3rd different album at #1" in album and "song" not in album

# Every new #1 is captioned on its frame, and the slots between are about others.
changes = [15 * PER_DAY, 27 * PER_DAY, 36 * PER_DAY]
assert [s["frame"] for s in slots if s["lead"]] == [FIRST_SLOT] + changes
for s in slots:
    leader = story[s["frame"]][1][0]["name"]
    assert (leader in [o["name"] for o in s["options"]]) == s["lead"], s["frame"]
busy = chart([("a", 20, 10), ("b", 30, 12), ("c", 40, 3), ("d", 50, 12)])
for _, rows in busy[600:]:      # a song enters while b is #1
    rows[-1].update(name="x", song_id="x", artist="x")
planned = {s["frame"]: s for s in find(busy)}
assert [f for f, s in planned.items() if s["lead"]] == [FIRST_SLOT, 400, 880, 1000]
assert planned[880]["length"] == 3 * PER_DAY - GAP      # short, but its music plays
assert [o["name"] for o in planned[600]["options"]] == ["x"]
# The cue sheet must agree with the slots, song by song and frame by frame.
def cue(start, end, song):
    return {"start_time": start / 60, "end_time": end / 60, "duration": (end - start) / 60, "song_id": song}


cues = [cue(0, 400, "a+Artist a"), cue(400, 880, "b+Artist b"), cue(880, 1000, "c+Artist c"), cue(1000, 1480, "d+Artist d")]
assert not check_music(find(busy), cues, len(busy))
for wrong in (cue(400, 880, "z+Artist z"), cue(410, 880, "b+Artist b")):
    assert check_music(find(busy), [cues[0], wrong] + cues[2:], len(busy))
missed = [s for s in find(busy) if s["frame"] != 880]
assert check_music(missed, cues, len(busy)) == [
    "frame 880: the music changes to c+Artist c, but no NEW #1 slot starts there"]
# In Artists the music may change song while the artist stays at #1.
same = [cue(0, 400, "a+Artist a"), cue(400, 640, "b+Artist b"), cue(640, 880, "b2+Artist b")] + cues[2:]
assert check_music(find(busy), same, len(busy)) and not check_music(find(busy), same, len(busy), "artists")
again = [{"frame": str(f), "sentence": f"**Song {f}** hit #1."} for f in range(4)]
assert len(repeats(again, [])) == 2 and not repeats(again[:1], [])

# A blip at #1 has no music, so it neither gets a caption nor restarts one.
assert with_music(["a"] * 20 + ["b"] * 8 + ["a"] * 20 + ["c"] * 9) == ["a"] * 48 + ["c"] * 9

# No slot may know anything about later frames.
for s in slots:
    cut = scan(story[:s["frame"] + s["length"] + 1], "songs", [(s["frame"], s["length"])])
    assert write_options(cut) == write_options([s]), s["frame"]
brief = scan(chart([("a", 20, 5), ("b", 30, 2), ("a", 20, 20)]), "songs")
assert [e["held"] for e in brief if e["kind"] == "new_1"] == [2 * PER_DAY]

solo = find(chart([("a", 20, 5), ("b", 20, 14)], lambda song: "Same" if song != "a" else "Other"))
assert "Same held 12 of the top 12 spots" in facts(solo, "b") or "Same holds 12" in facts(solo, "b")
assert not any("holds" in f for s in find(chart([("a", 20, 15)], lambda song: "")) for o in s["options"] for f in o["facts"])

assert numbers("held all twelve spots on its 5th try at #4 with 1,050 plays") == [
    ("spot", 12), ("nth", 5), ("rank", 4), ("play", 1050)]

slot = {"frame": 100, "length": 240, "lead": False, "limit": 80, "date": datetime(2026, 6, 18), "context": ["#1 is Next 2 You"],
        "options": [{"kind": "new_1", "name": "NX40 - Live 2009", "artist": "Ana Reyes",
                     "facts": ["now #1 with 61 plays in the last 7 days", "reached #1 3 days after entering",
                               "Ana Reyes's 5th song at #1 this year"]},
                    {"kind": "entry", "name": "Will", "artist": "Joe", "facts": ["now #9 with 12 plays"]}]}


def problems(sentence, frame="100"):
    for name in ("NX40", "Ana Reyes", "Will"):
        if name in sentence and "**" not in sentence:
            sentence = sentence.replace(name, f"**{name}**", 1)
    return check([{"frame": frame, "length": "240", "sentence": sentence}], [slot])


for good in ("NX40 needed just three days to grab #1.", "61 plays in 7 days: NX40 is on fire.",
             "On June 18, NX40 pushed Next 2 You off #1.", "A fifth #1 song for Ana Reyes!",
             "Will sneaks into the top 12 with 12 plays."):
    assert not problems(good), (good, problems(good))
for bad in ("NX40 has 62 plays.", "NX40 took 61 days.", "NX40 hit #2.", "NX40 has 12 plays.",
            "NX40 will rule the summer.", "NX40 had the biggest week of the year.", "NX40 won on June 19.",
            "What a week.", "", "NX40 " + "x" * 80):
    assert problems(bad), bad
slot["context"].append("just passed 5,000 plays of all songs together this year")
assert problems("NX40 has 5,000 plays.") and not problems("5,000 plays in total so far, **NX40** included!")
assert problems("NX40 is #1.", "101") and problems("NX40 is #1.", "x")
assert any("asterisks" in p for p in check([{"frame": "100", "length": "240", "sentence": "NX40 is #1."}], [slot]))
assert any("length" in p for p in check([{"frame": "100", "length": "9", "sentence": "x"}], [slot]))
assert any("no caption" in p for p in check([], [slot]))
slot["lead"] = True
assert not problems("**NX40** grabs #1.") and problems("**Ana Reyes** grabs #1 with NX40.")
assert problems("**Will** sneaks into the top 12.")
print("Moment checks passed")
