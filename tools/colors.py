#!/usr/bin/env python3
"""Make every bar color match its cover art.

    python3 tools/colors.py check DATA   lists colors that do not match
    python3 tools/colors.py fix   DATA   repairs them in the bundle's CSV files

A color is wrong if it is gray and the cover is not, if its hue is not on the
cover, or if another entry with the same cover has a different color.
Colors that already match are left alone.
"""
import argparse
import colorsys
import csv
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SIZE = 32
HUES = 24                # bins of 15 degrees
VIVID = 0.08             # share of colorful pixels that makes a cover colorful
SAME_COVER = 6           # mean difference per channel, from 0 to 255


def pixels(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf", f"scale={SIZE}:{SIZE}:flags=area",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-frames:v", "1", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    return raw if len(raw) == SIZE * SIZE * 3 else None


def triples(raw):
    return [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)]


def hue_bin(color):
    return int(colorsys.rgb_to_hsv(*(c / 255 for c in color))[0] * HUES) % HUES


def chroma(color):
    return max(color) - min(color)


def main_hues(raw):
    """Weight of each hue, or nothing for a black-and-white cover."""
    vivid = [p for p in triples(raw) if chroma(p) >= 32]
    if len(vivid) < VIVID * SIZE * SIZE:
        return {}
    weight = Counter()
    for p in vivid:
        weight[hue_bin(p)] += chroma(p)
    total = sum(weight.values())
    return {hue: w / total for hue, w in weight.items()}


def near(hue, other):
    return min((hue - other) % HUES, (other - hue) % HUES) <= 1


def matches(color, raw):
    hues = main_hues(raw)
    if chroma(color) <= 12:
        return not hues
    if not hues:
        return True
    # A small accent, such as red on a black-and-white cover, is a fair choice.
    accent = [p for p in triples(raw) if chroma(p) >= 24 and near(hue_bin(p), hue_bin(color))]
    return len(accent) >= 0.01 * SIZE * SIZE


def from_cover(raw):
    """The cover's main color, kept readable as a flat bar on a pale chart."""
    hues = main_hues(raw)
    if not hues:
        level = sum(raw) / len(raw)
        return (round(min(150, max(93, level))),) * 3
    best = max(hues, key=lambda h: sum(w for other, w in hues.items() if near(h, other)))
    chosen = [p for p in triples(raw) if chroma(p) >= 32 and near(best, hue_bin(p))]
    weight = sum(chroma(p) for p in chosen)
    mean = [sum(p[i] * chroma(p) for p in chosen) / weight / 255 for i in range(3)]
    hue, light, sat = colorsys.rgb_to_hls(*mean)
    light, sat = min(0.62, max(0.40, light)), min(0.70, max(0.25, sat))
    return tuple(round(c * 255) for c in colorsys.hls_to_rgb(hue, light, sat))


def same_cover(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a) < SAME_COVER


def repair(colors, covers):
    """Return the right color for each entry. Entries without a cover keep theirs."""
    groups = []
    for i, raw in enumerate(covers):
        if raw is None:
            continue
        group = next((g for g in groups if same_cover(covers[g[0]], raw)), None)
        if group is None:
            groups.append([i])
        else:
            group.append(i)
    fixed = list(colors)
    for group in groups:
        cover = covers[group[0]]
        good = Counter(colors[i] for i in group if matches(colors[i], cover))
        color = max(good, key=lambda c: (chroma(c) > 12, good[c])) if good else from_cover(cover)
        for i in group:
            fixed[i] = color
    return fixed


class Table:
    """One CSV file with colors, and the folder with its covers."""

    def __init__(self, path, images):
        self.path = path
        with path.open(encoding="utf-8-sig", newline="") as file:
            text = file.read()
        self.newline = "\r\n" if "\r\n" in text else "\n"
        self.header, *self.rows = list(csv.reader(text.splitlines()))
        with ThreadPoolExecutor() as pool:
            self.covers = list(pool.map(pixels, [images / f"{i}.jpg" for i in range(len(self.rows))]))
        self.colors = [self.color(row) for row in self.rows]
        self.fixed = repair(self.colors, self.covers)

    def wrong(self):
        return [i for i, color in enumerate(self.colors) if color != self.fixed[i]]

    def save(self):
        for row, color in zip(self.rows, self.fixed):
            self.set_color(row, color)
        with self.path.open("w", encoding="utf-8", newline="") as file:
            csv.writer(file, lineterminator=self.newline).writerows([self.header] + self.rows)


class Songs(Table):
    def color(self, row):
        return tuple(int(value) for value in row[2:5])

    def set_color(self, row, color):
        row[2:5] = [str(value) for value in color]

    def label(self, row):
        return f"{row[6]} by {row[7]}"


class AlbumVersions(Table):
    """The renderer reads the color from column 9 as '(r, g, b, a)' from 0 to 1."""

    def color(self, row):
        return tuple(round(float(value) * 255) for value in re.findall(r"[\d.]+", row[8])[:3])

    def set_color(self, row, color):
        if color != self.color(row):
            row[8] = "({}, {}, {}, 1.0)".format(*(value / 255 for value in color))

    def label(self, row):
        return row[1]


def tables(data):
    found = [Songs(data / "unique_songs_df.csv", data / "export_images")]
    if (data / "album_versioning.csv").exists():
        found.append(AlbumVersions(data / "album_versioning.csv", data / "export_version_images"))
    return found


def check_folder(data):
    return [f"{t.label(t.rows[i])}: {t.colors[i]} should be {t.fixed[i]}"
            for t in tables(data) for i in t.wrong()]


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["check", "fix"])
    parser.add_argument("data", type=Path)
    args = parser.parse_args()
    if args.action == "check":
        problems = check_folder(args.data)
        print("\n".join(problems) or "Bar colors passed")
        return bool(problems)
    for table in tables(args.data):
        count = len(table.wrong())
        table.save()
        print(f"Changed {count} of {len(table.rows)} colors in {table.path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
