#!/usr/bin/env python3
"""Get a user's plays, reusing saved ones, and build the producer's 7-day charts from them.

    PRODUCER/.venv/bin/python tools/history.py --user NAME --start 2026-01-01 --end 2026-12-21

Reads the best history saved under runs/USER, asks Last.fm only for the plays since
then, and compares the total with Last.fm's. If the totals differ, or with --refresh,
it downloads the whole period again. Writes to runs/USER/YEAR/history:
  downloaded.csv            every play Last.fm returned
  scrobbles.csv             the same without exact duplicates
  USER_YEAR_7_rolling.csv   one chart per day, as generate_timeline/main.py writes it
  check.md                  totals, gaps and what was reused
"""
import argparse
import csv
import datetime as dt
import os
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path

PRODUCER = Path("/home/human/song-timeline-visualization/generate_timeline")
RUNS = Path("/home/human/velviz/runs")
DAY = 86400
WINDOW = 7 * DAY
OVERLAP = 3 * DAY      # plays from a phone that was offline can arrive late
PLAY = ["uts", "artist", "track", "album", "image"]
CHART = ["from", "to", "name", "artist", "playcount", "placement"]

# Last.fm lists equal playcounts in this order: punctuation, digits, letters,
# ignoring accents and case.
PUNCTUATION = "_-,;:!?.'\"()[]{}@*/\\&#%`^+<=>|~$"
SAME = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "ø": "o", "Ø": "o",
                      "ł": "l", "Ł": "l", "ß": "ss", "æ": "ae", "Æ": "ae"})


def alphabetical(text):
    text = unicodedata.normalize("NFKD", text.translate(SAME)).lower()
    order = [(0, 0) if c.isspace() else (1, PUNCTUATION.index(c)) if c in PUNCTUATION else (2, ord(c))
             for c in text if not unicodedata.combining(c)]
    return order, text


def rolling(plays, start, end):
    """One ranked chart for each midnight from start to end, counting the 7 days before it."""
    names = {p[1:3]: (alphabetical(p[1]), alphabetical(p[2]), p[1], p[2]) for p in plays}
    rows = []
    for to in range(start, end + 1, DAY):
        count = Counter(p[1:3] for p in plays if to - WINDOW <= p[0] < to)
        ranked = sorted(count, key=lambda song: (-count[song], names[song]))
        rows += [(to - WINDOW, to, track, artist, count[artist, track], place)
                 for place, (artist, track) in enumerate(ranked, 1)]
    return rows


def without_duplicates(plays):
    """Drop repeats of the same time, artist and track; oldest play first."""
    return sorted({p[:3]: p for p in reversed(plays)}.values())


def merge(saved, new, since):
    """Saved plays before `since`, and freshly downloaded ones from then on."""
    return [p for p in saved if p[0] < since] + [p for p in new if p[0] >= since]


def read_plays(path, start, end):
    with path.open(encoding="utf-8", newline="") as file:
        plays = [(int(r["uts"]), *(r[c] for c in PLAY[1:])) for r in csv.DictReader(file)]
    return [p for p in plays if start <= p[0] < end]


def best_saved(folder, start, end):
    """The saved history with the most plays in this period, and its path."""
    found = []
    for run in sorted(folder.glob("*/history")):
        for name in ("downloaded.csv", "scrobbles.csv"):
            if (run / name).exists():
                found.append((read_plays(run / name, start, end), run / name))
                break
    return max(found, key=lambda f: len(f[0]), default=([], None))


def write(path, header, rows):
    """Replace a file in one step, so a crash never leaves half of one."""
    partial = path.with_name(path.name + ".new")
    with partial.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    os.replace(partial, path)


class LastFm:
    def __init__(self, user):
        import requests
        sys.path.insert(0, str(PRODUCER))
        import main as producer     # loads the key; it is never printed or saved
        self.get, self.key, self.user = requests.get, producer.last_fm_key, user

    def page(self, number, start, end):
        for attempt in range(6):
            try:
                reply = self.get("https://ws.audioscrobbler.com/2.0/", timeout=30, params={
                    "method": "user.getRecentTracks", "user": self.user, "api_key": self.key,
                    "format": "json", "limit": 200, "page": number, "from": start - 1, "to": end}).json()
                return reply["recenttracks"]
            except Exception as error:      # its text can hold the URL, and so the key
                print(f"Retrying page {number}: {type(error).__name__}", flush=True)
                time.sleep(2 * (attempt + 1))
        raise SystemExit(f"STOPPED: Last.fm page {number} failed 6 times")

    def total(self, start, end):
        return int(self.page(1, start, end)["@attr"]["total"])

    def plays(self, start, end):
        plays, number, pages = [], 1, 1
        while number <= pages:
            reply = self.page(number, start, end)
            pages = int(reply["@attr"]["totalPages"])
            tracks = reply["track"] if isinstance(reply["track"], list) else [reply["track"]]
            plays += [(int(t["date"]["uts"]), t["artist"]["#text"], t["name"], t["album"]["#text"],
                       t["image"][-1]["#text"]) for t in tracks if "date" in t]    # no date: playing now
            number += 1
            time.sleep(0.2)
        return [p for p in plays if start <= p[0] < end]


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--user", required=True)
    parser.add_argument("--start", type=dt.date.fromisoformat, required=True)
    parser.add_argument("--end", type=dt.date.fromisoformat, required=True, help="the last day, included")
    parser.add_argument("--refresh", action="store_true", help="ignore the saved plays")
    parser.add_argument("--output", type=Path, help="defaults to runs/USER/YEAR/history")
    args = parser.parse_args()
    began = time.time()

    def midnight(day):
        return int(dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc).timestamp())
    first, last = midnight(args.start), midnight(args.end) + DAY
    start, end = first - WINDOW, min(last, int(began))
    output = args.output or RUNS / args.user / str(args.start.year) / "history"
    output.mkdir(parents=True, exist_ok=True)

    lastfm = LastFm(args.user)
    saved, source = ([], None) if args.refresh else best_saved(RUNS / args.user, start, end)
    since = max(start, max(p[0] for p in saved) - OVERLAP) if saved else start
    plays = merge(saved, lastfm.plays(since, end), since)
    total = lastfm.total(start, end)
    reused = sum(p[0] < since for p in saved)
    if len(plays) != total and reused:
        print(f"The saved plays do not match Last.fm ({len(plays)} and {total}). Downloading everything.", flush=True)
        reused, source = 0, None
        plays = lastfm.plays(start, end)
        total = lastfm.total(start, end)
    clean = without_duplicates(plays)
    if not clean:
        raise SystemExit("STOPPED: no plays in this period")
    charts = rolling(clean, first, last)
    write(output / "downloaded.csv", PLAY, sorted(plays))
    write(output / "scrobbles.csv", PLAY, clean)
    write(output / f"{args.user}_{args.start.year}_7_rolling.csv", CHART, charts)

    def when(uts):
        return dt.datetime.fromtimestamp(uts, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    days = {p[0] // DAY for p in clean}
    gaps = [when(d * DAY)[:10] for d in range(start // DAY, (end - 1) // DAY + 1) if d not in days]
    report = "\n".join([
        "# History check",
        f"- Last.fm total: {total}; plays here: {len(plays)}; {'match' if total == len(plays) else 'DO NOT MATCH'}",
        f"- Reused {reused} saved plays from {source}" if reused else "- Downloaded every play",
        f"- Exact duplicates removed: {len(plays) - len(clean)}",
        f"- First: {when(clean[0][0])} UTC; last: {when(clean[-1][0])} UTC; fetched up to {when(end)} UTC",
        f"- Days without scrobbles: {', '.join(gaps) or 'none'}",
        f"- Scrobbles without an album: {sum(not p[3] for p in clean)}",
        f"- Charts: {len({c[1] for c in charts})}", ""])
    (output / "check.md").write_text(report, encoding="utf-8")
    print(report + f"Took {time.time() - began:.0f} seconds. Files: {output}")
    return total != len(plays)


if __name__ == "__main__":
    sys.exit(main())
