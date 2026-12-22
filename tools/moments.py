#!/usr/bin/env python3
"""Prepare facts for near-constant captions, and check the captions written.

    python3 tools/moments.py find  DATA [--version albums]   writes DATA/moment_options.md
    python3 tools/moments.py check DATA [--version albums]   checks DATA/moments.csv

Each caption slot starts on the frame where something happens, and lasts only
while that stays true on screen. `find` picks the slots and lists facts for them.
Facts are computed only from the data up to the slot, so a caption cannot give
away the future. Later frames only decide which facts hold long enough to show.

moments.csv has three columns, frame, length and sentence, with one row per slot.
The song or artist in **double asterisks** stands out on screen.
"""
import argparse
import csv
import itertools
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROWS = 12
FIRST_SLOT = 120
SHORTEST, LONGEST = 160, 290   # frames a caption stays up
IDEAL = 235                    # frames between the starts of two captions
GAP = 8                        # frames for one caption to clear before the next
FRESH = 30                     # frames an event stays news
MAX_SENTENCE = 80
READING = 3                    # frames a viewer needs per character
OPTIONS = 5
NOUNS = {"songs": "song", "artists": "artist", "albums": "album"}
FUTURE = re.compile(r"\b(will|won't|would|soon|later|eventually|ever|about to|going to|gonna|next|"
                    r"until|for now|yet to|of the year|of all|all year|spoiler|remember this|"
                    r"wait for|stay tuned)\b", re.I)


def load(data):
    """Return [(time, rows by rank)] without the trailing all-zero sample."""
    with (data / "entire_df.csv").open(encoding="utf-8-sig", newline="") as file:
        frames = []
        for time, group in itertools.groupby(csv.DictReader(file), key=lambda r: r["time"]):
            rows = sorted((r for r in group if int(r["placement"]) <= ROWS),
                          key=lambda r: int(r["placement"]))
            for row in rows:
                row["playcount"] = float(row["playcount"] or 0)
            frames.append((datetime.fromisoformat(time), rows))
    while frames and not any(r["playcount"] > 0 for r in frames[-1][1]):
        frames.pop()
    if len(frames) < 2:
        raise SystemExit(f"{data}/entire_df.csv has no chart data")
    return frames


def short(name):
    """Drop credits such as '(feat. X)' and ' - Remastered 2009'."""
    trimmed = re.split(r" - | \((?:feat|with|from|live)\b", name, maxsplit=1, flags=re.I)[0]
    return trimmed.strip() or name


def count(n, word):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def ordinal(n):
    ending = "th" if n % 100 in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{ending}"


class Entry:
    """What is known so far about one row of the chart."""

    def __init__(self, row, frame, number, artist_number, artist_gap):
        self.name, self.artist = row["name"], row["artist"]
        self.entered = frame
        self.number = number                  # nth different entry on the chart
        self.artist_number = artist_number    # nth entry by this artist
        self.artist_gap = artist_gap          # frames since the artist's last new entry
        self.frames = self.led = self.runs = 0
        self.last_seen = self.last_led = None
        self.first_led = None
        self.peak = 0
        self.history = {}                     # frame -> (rank, plays), for the last days


def held(frame, still, limit=LONGEST):
    """For how many frames a claim made at this frame stays true."""
    length = 1
    while length < limit and still(frame + length):
        length += 1
    return length


def schedule(events, total):
    """Choose events to caption: strong, lasting, and about four seconds apart."""
    best = {}
    for e in events:
        if e["held"] < SHORTEST or not FIRST_SLOT <= e["frame"] <= total - SHORTEST:
            continue
        value = e["score"] + 0.15 * min(e["held"], IDEAL) - 90
        if e["frame"] not in best or value > best[e["frame"]][0]:
            best[e["frame"]] = (value, e)
    nodes = [best[f] for f in sorted(best)]
    paths = []
    for i, (value, e) in enumerate(nodes):
        # A long wait is allowed but costly, so quiet stretches still connect.
        total_value, before = value - 0.6 * (e["frame"] - FIRST_SLOT), None
        for j in range(i - 1, -1, -1):
            other = nodes[j][1]
            gap = e["frame"] - other["frame"]
            if gap > 800:
                break
            if gap < SHORTEST + GAP:
                continue
            silence = max(0, gap - GAP - min(other["held"], LONGEST))
            candidate = (paths[j][0] + value - 0.25 * abs(gap - IDEAL) - 0.6 * silence
                         - 40 * (other["key"] == e["key"]) - 15 * (other["kind"] == e["kind"]))
            if candidate > total_value:
                total_value, before = candidate, j
        paths.append((total_value, before))
    if not nodes:
        return []
    i = max(range(len(nodes)), key=lambda k: paths[k][0] - 0.6 * (total - nodes[k][1]["frame"]))
    chosen = []
    while i is not None:
        chosen.append(nodes[i][1])
        i = paths[i][1]
    chosen.reverse()
    starts = [e["frame"] for e in chosen] + [total + GAP]
    return [(e["frame"], min(e["held"], LONGEST, after - GAP - e["frame"]))
            for e, after in zip(chosen, starts[1:])]


def find(frames, version="songs"):
    """Return the caption slots, each with its facts."""
    return scan(frames, version, schedule(scan(frames, version), len(frames)))


def scan(frames, version, plan=None):
    """List every event, or with a plan of (frame, length), the slots' facts."""
    noun = NOUNS[version]
    by_artist = version != "artists"
    per_day = round(86400 / (frames[1][0] - frames[0][0]).total_seconds())
    entries, artist_entries = {}, defaultdict(list)
    leaders, leader, run_start = [], None, 0
    events, slots = [], []
    lengths = dict(plan or [])
    chart = [{r["song_id"]: (int(r["placement"]), r["playcount"]) for r in rows if r["playcount"] > 0}
             for _, rows in frames]
    artists = {r["song_id"]: r["artist"] for _, rows in frames for r in rows}

    def rank(key, frame):
        return chart[frame].get(key, (99, 0))[0] if frame < len(chart) else 99

    def plays_of(key, frame):
        return chart[frame].get(key, (99, 0))[1] if frame < len(chart) else 0

    def close(key, value):
        return lambda f: abs(plays_of(key, f) - value) <= max(2, 0.08 * value)

    def songs_by(artist, frame):
        return sum(artists[k] == artist for k in chart[frame]) if frame < len(chart) else 0
    record, artist_best = 0, Counter()
    total_seen = busiest = 0.0
    quietest = float("inf")

    def ago(length):
        """A length of time in whole days, or hours below one day."""
        if length >= per_day:
            return count(length // per_day, "day")
        return count(max(1, round(length * 24 / per_day)), "hour")

    def about(key, now):
        """Facts about one entry that hold at this frame."""
        entry, facts = entries[key], []
        length = lengths[now]

        def lasts(still):
            return held(now, still, length) >= length

        if now in entry.history:
            place, plays = entry.history[now]
            if lasts(lambda f: rank(key, f) == place):
                facts.append(f"now #{place}")
            if lasts(close(key, plays)):
                facts.append(f"{count(int(plays), 'play')} in the last 7 days")
            before = entry.history.get(now - per_day)
            if before and before[0] - place >= 3:
                facts.append(f"up {count(before[0] - place, 'place')} in 1 day (from #{before[0]})")
            if before and int(plays) - int(before[1]) >= 8:
                facts.append(f"gained {count(int(plays) - int(before[1]), 'play')} in 1 day")
        if entry.entered == now and now:
            facts.append(f"just entered the top {ROWS} for the first time this year")
        elif entry.entered:
            facts.append(f"first entered the top {ROWS} {ago(now - entry.entered)} ago")
        if entry.frames >= 5 * per_day:
            facts.append(f"{count(entry.frames // per_day, 'day')} in the top {ROWS} so far")
        if entry.led >= per_day and entry.first_led is not None:
            facts.append(f"{count(entry.led // per_day, 'day')} at #1 so far")
        if by_artist and entry.artist:
            on_chart = sum(r["artist"] == entry.artist and r["playcount"] > 0 for r in frames[now][1])
            if on_chart >= 2 and lasts(lambda f: songs_by(entry.artist, f) == on_chart):
                facts.append(f"{entry.artist} has {count(on_chart, noun)} in the top {ROWS} right now")
            if entry.artist_number == 1:
                facts.append(f"{entry.artist}'s first {noun} in the top {ROWS} this year")
            else:
                facts.append(f"{entry.artist}'s {ordinal(entry.artist_number)} {noun} in the top {ROWS} this year")
                if entry.artist_gap >= 14 * per_day and now - entry.entered <= 6 * per_day:
                    facts.append(f"{entry.artist}'s first new {noun} here in {ago(entry.artist_gap)}")
        if entry.number % 25 == 0:
            facts.append(f"the {ordinal(entry.number)} different {noun} in the top {ROWS} this year")
        return facts

    def event(frame, kind, score, key, *facts, still=None):
        if still is None:
            still = lambda f: rank(key, f) <= ROWS  # noqa: E731
        events.append({"frame": frame, "kind": kind, "score": score, "key": key, "facts": list(facts),
                       "held": held(frame, still)})

    def leads(key):
        return lambda f: rank(key, f) == 1

    for i, (time, rows) in enumerate(frames):
        rows = [r for r in rows if r["playcount"] > 0]
        present = {r["song_id"] for r in rows}
        for row in rows:
            key, plays = row["song_id"], row["playcount"]
            if key not in entries:
                same = artist_entries[row["artist"]]
                gap = i - entries[same[-1]].entered if same else 0
                same.append(key)
                entries[key] = Entry(row, i, len(entries) + 1, len(same), gap)
                if i:
                    event(i, "entry", 50 + 12 * (len(same) == 1) + 8 * (gap >= 30 * per_day), key)
                    recent = [k for k in same if i - entries[k].entered <= 4 * per_day and entries[k].entered]
                    if by_artist and row["artist"] and len(recent) >= 3:
                        names = ", ".join(short(entries[k].name) for k in recent)
                        event(i, "arrivals", 62 + 6 * len(recent), key,
                              f"{len(recent)} new {noun}s by {row['artist']} entered in the last "
                              f"{ago(i - entries[recent[0]].entered)}: {names}",
                              still=lambda f, a=row["artist"], n=songs_by(row["artist"], i):
                              abs(songs_by(a, f) - n) <= 1)
            entry = entries[key]
            if entry.last_seen is not None and i - entry.last_seen >= 14 * per_day:
                event(i, "comeback", 74, key, f"back in the top {ROWS} after {ago(i - entry.last_seen)} away")
            entry.last_seen = i
            entry.frames += 1
            entry.peak = max(entry.peak, plays)
            entry.history[i] = (int(row["placement"]), plays)
            entry.history.pop(i - 2 * per_day, None)
            days = entry.frames // per_day
            if entry.frames % per_day == 0 and days in (14, 21, 30, 40, 50, 60, 75, 100, 150, 200, 300):
                event(i, "long_stay", 40 + min(days, 30), key, f"just reached {days} days in the top {ROWS}")

        # Leaving is only a story for something that mattered.
        if i:
            for row in frames[i - 1][1]:
                key = row["song_id"]
                if key in entries and key not in present and entries[key].last_seen == i - 1:
                    entry = entries[key]
                    if entry.led >= 2 * per_day or entry.frames >= 20 * per_day:
                        event(i, "exit", 25, key, f"just dropped out of the top {ROWS}",
                              still=lambda f, k=key: f < len(chart) and k not in chart[f])

        top = rows[0]
        key = top["song_id"]
        entry = entries[key]
        if key != leader:
            if leader is not None and i - run_start >= 0:
                old = entries[leader]
                facts = [f"took #1 from {short(old.name)}"]
                if i - run_start >= 3 * per_day:
                    facts.append(f"{short(old.name)} had been #1 for {ago(i - run_start)}")
                if entry.first_led is None:
                    leaders.append(key)
                    if entry.entered:
                        facts.append(f"reached #1 {ago(max(1, i - entry.entered))} after entering")
                    facts.append(f"the {ordinal(len(leaders))} different {noun} at #1 this year")
                    mine = sum(entries[k].artist == entry.artist for k in leaders)
                    if by_artist and entry.artist and mine > 1:
                        facts.append(f"{entry.artist}'s {ordinal(mine)} {noun} at #1 this year")
                    event(i, "new_1", 100, key, *facts, still=leads(key))
                elif i - entry.last_led >= 5 * per_day:
                    facts.append(f"back at #1 after {ago(i - entry.last_led)}")
                    event(i, "return_1", 96, key, *facts, still=leads(key))
            elif leader is None:
                leaders.append(key)
            leader, run_start = key, i
        if entry.first_led is None:
            entry.first_led = i
        entry.led += 1
        entry.last_led = i
        run = i - run_start + 1
        if run % per_day == 0 and run // per_day in (5, 7, 10, 14, 21, 28, 42, 56):
            event(i, "reign", 78 + run // per_day, key, f"#1 for {run // per_day} days in a row", still=leads(key))
        plays = int(top["playcount"])
        if plays > record:
            if i >= 14 * per_day:
                event(i, "record", 98, key, f"{count(plays, 'play')} in 7 days, the most of any {noun} so far this year",
                      still=close(key, plays))
            record = plays
        if len(rows) > 1:
            gap = plays - int(rows[1]["playcount"])
            second = rows[1]["song_id"]
            other = short(rows[1]["name"])

            def lead(f, key=key, second=second):
                return int(plays_of(key, f)) - int(plays_of(second, f)) if rank(second, f) == 2 else -99

            if gap <= 1 and plays >= 10 and i % 20 == 0:
                event(i, "close_race", 57, key, f"tied with {other} at {count(plays, 'play')}" if gap == 0
                      else f"only 1 play ahead of {other}", still=lambda f, lead=lead: 0 <= lead(f) <= 2)
            if gap >= 15 and i % 20 == 0:
                event(i, "runaway", 64, key, f"{count(gap, 'play')} ahead of #2, {other}",
                      still=lambda f, lead=lead, gap=gap: abs(lead(f) - gap) <= max(2, 0.1 * gap))
        if by_artist:
            for artist, spots in Counter(r["artist"] for r in rows).items():
                if artist and spots >= 4 and spots > artist_best[artist]:
                    artist_best[artist] = spots
                    mine = next(r["song_id"] for r in rows if r["artist"] == artist)
                    event(i, "takeover", 66 + 3 * spots, mine, f"{artist} holds {spots} of the top {ROWS} spots",
                          f"the most {artist} has held at once so far this year",
                          still=lambda f, a=artist, n=spots: songs_by(a, f) == n)
        total = float(rows[0]["cum_pc"] or 0)
        step = 2500 if float(frames[-1][1][0]["cum_pc"] or 0) >= 10000 else 500
        if total // step > total_seen // step:
            event(i, "milestone", 82, key, f"just passed {int(total // step * step):,} plays of all {noun}s together this year",
                  still=leads(key))
        total_seen = total
        pace = float(rows[0]["average_pc"] or 0)
        if i >= 28 * per_day and i % 20 == 0:
            if pace > busiest:
                event(i, "busy", 70, key, f"the busiest week so far this year: {round(pace)} plays a day",
                      still=leads(key))
            if pace < quietest:
                event(i, "quiet", 70, key, f"the quietest week so far this year: {round(pace)} plays a day",
                      still=leads(key))
        if i >= 7 * per_day:
            busiest, quietest = max(busiest, pace), min(quietest, pace)

        if i in lengths:
            recent = [e for e in events if i - e["frame"] <= FRESH and e["frame"] + e["held"] >= i + lengths[i]]
            if held(i, leads(leader), lengths[i]) >= lengths[i]:
                recent.append({"kind": "leader", "key": leader, "score": 0, "facts": []})
            slots.append(slot(i, lengths[i], recent, entries, about, frames, by_artist))
    return slots if plan is not None else events


def slot(now, length, events, entries, about, frames, by_artist):
    """Turn what just happened into options, best first."""
    latest = {(e["kind"], e["key"]): e for e in events}
    # These describe the whole chart, so they must not sit under one entry.
    whole = {e["kind"]: e["facts"][0] for e in events if e["kind"] in ("milestone", "busy", "quiet")}
    best = {}
    for e in sorted(latest.values(), key=lambda e: -e["score"]):
        option = best.setdefault(e["key"], {"kind": e["kind"], "facts": []})
        if e["kind"] not in whole:
            option["facts"] += [f for f in e["facts"] if f not in option["facts"]]
    options = []
    for key, option in list(best.items())[:OPTIONS]:
        facts = list(dict.fromkeys(option["facts"] + about(key, now)))
        options.append({"kind": option["kind"], "name": entries[key].name,
                        "artist": entries[key].artist, "facts": facts})
    rows = [r for r in frames[now][1] if r["playcount"] > 0]
    context = [f"#1 is {short(rows[0]['name'])}"]
    if by_artist:
        context.append(f"{len({r['artist'] for r in rows})} different artists in the top {ROWS}")
    context += whole.values()
    return {"frame": now, "length": length, "limit": min(MAX_SENTENCE, length // READING),
            "date": frames[now][0], "context": context, "options": options}


UNITS = {"play": "play", "stream": "play", "listen": "play", "day": "day", "hour": "hour", "place": "spot",
         "spot": "spot", "position": "spot", "song": "entry", "track": "entry", "album": "entry",
         "artist": "artist"}
WORDS = {word: str(n) for n, word in enumerate(
    "two three four five six seven eight nine ten eleven twelve".split(), 2)}
WORDS.update({word: ordinal(n) for n, word in enumerate(
    "second third fourth fifth sixth seventh eighth ninth tenth".split(), 2)})


def numbers(text):
    """List each number with its unit: ('play', 105), ('rank', 4), ('nth', 5)."""
    text = re.sub(r"[a-z]+", lambda m: WORDS.get(m[0].lower(), m[0]), text, flags=re.I)
    found = []
    for match in re.finditer(r"(#|\btop )?(\d[\d,]*)(st|nd|rd|th)?\b", text):
        value = int(match[2].replace(",", ""))
        if match[1]:
            unit = "rank" if match[1] == "#" else "top"
        elif match[3]:
            unit = "nth"
        else:
            after = re.findall(r"[a-z]+|\d+", text[match.end():].lower())[:4]
            unit = next((UNITS[w.rstrip("s")] for w in after if w.rstrip("s") in UNITS), "")
        found.append((unit, value))
    return found


def problems_in(sentence, slot):
    marked = re.findall(r"\*\*(.+?)\*\*", sentence)
    sentence = sentence.replace("**", "")
    names = set()
    for option in slot["options"]:
        names |= {option["name"], short(option["name"]), option["artist"]} - {""}
    found = []
    if not sentence:
        return ["the sentence is empty"]
    if len(marked) != 1 or "*" in "".join(marked):
        found.append("put **double asterisks** around one song or artist name")
    if len(sentence) > slot["limit"]:
        found.append(f"it has {len(sentence)} characters; the limit is {slot['limit']}")
    used = [o for o in slot["options"]
            if any(n and n.lower() in sentence.lower() for n in (o["name"], short(o["name"]), o["artist"]))]
    if not used and not re.search(r"plays of all|week so far", " ".join(slot["context"])):
        found.append("name a song or artist from this slot's options")
    facts = " ; ".join(slot["context"] + [f for o in (used or slot["options"]) for f in o["facts"]])
    rest = sentence
    # Titles can hold numbers and words like "Next". They are not claims. Match
    # case, or a song called "Will" would hide the word "will".
    for text in sorted(names | {n for n in re.findall(r"#1 is (.+)", slot["context"][0])}, key=len, reverse=True):
        rest = rest.replace(text, "_")
    date = slot["date"]
    rest = re.sub(rf"\b{date:%B} {date.day}\b", " ", rest)
    allowed = set(numbers(facts)) | {("top", ROWS), ("rank", 1), ("spot", ROWS)}
    allowed |= {("nth", n) for unit, n in allowed if unit == "entry"}
    for unit, value in numbers(rest):
        if (unit, value) not in allowed:
            found.append(f"{value}{' ' + unit if unit else ''} is not in the facts for the song or artist named")
        elif unit == "play" and value >= 1000 and not re.search(r"\b(all|total|together|combined)\b", rest, re.I):
            found.append(f"{value:,} counts every play on the whole chart; say so")
    hint = FUTURE.search(rest)
    if hint:
        found.append(f"'{hint[0]}' hints at the future or the whole year; write about this moment")
    return found


def check(rows, slots):
    by_frame = {s["frame"]: s for s in slots}
    problems, seen = [], []
    for line, row in enumerate(rows, 2):
        try:
            frame = int(row.get("frame") or "")
        except ValueError:
            problems.append(f"line {line}: frame must be a number copied from moment_options.md")
            continue
        if None in row:
            problems.append(f'line {line}: put the sentence in "double quotes" because it contains a comma')
        elif frame not in by_frame:
            problems.append(f"line {line}: frame {frame} is not a slot in moment_options.md")
        elif seen and frame <= seen[-1]:
            problems.append(f"line {line}: frame {frame} is repeated or out of order")
        elif row.get("length") != str(by_frame[frame]["length"]):
            problems.append(f"line {line}: the length for frame {frame} is {by_frame[frame]['length']}")
        else:
            problems += [f"line {line} (frame {frame}): {p}"
                         for p in problems_in((row.get("sentence") or "").strip(), by_frame[frame])]
        seen.append(frame)
    missing = [str(f) for f in by_frame if f not in seen]
    if missing:
        problems.append("no caption for frames " + ", ".join(missing))
    return problems


def read(path):
    if not path.exists():
        raise SystemExit(f"Missing {path}")
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def check_folder(data, version="songs"):
    return check(read(data / "moments.csv"), find(load(data), version))


def write_options(slots):
    lines = [f"# {len(slots)} caption slots", ""]
    for s in slots:
        lines += [f"## Frame {s['frame']} length {s['length']} ({s['date']:%B} {s['date'].day}, "
                  f"at most {s['limit']} characters)", "",
                  "Chart now: " + "; ".join(s["context"]), ""]
        for option in s["options"]:
            who = f"{option['name']} by {option['artist']}" if option["artist"] else option["name"]
            lines.append(f"- **{who}** ({option['kind']}): " + "; ".join(option["facts"]))
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["find", "check"])
    parser.add_argument("data", type=Path)
    parser.add_argument("--version", choices=NOUNS, default="songs",
                        help="what the rows of this chart are")
    args = parser.parse_args()
    if args.action == "find":
        slots = find(load(args.data), args.version)
        path = args.data / "moment_options.md"
        path.write_text(write_options(slots), encoding="utf-8")
        print(f"Wrote {len(slots)} caption slots to {path}")
        return 0
    problems = check_folder(args.data, args.version)
    print("\n".join(problems) or "moments.csv passed")
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
