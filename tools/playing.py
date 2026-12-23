"""Which song plays for each artist in the Artists version.

export.py writes the result to data/playing.csv (frame, name): one row for every change of music.
Velviz shows that name under the artist at #1, and tests/timeline.py checks it against the music."""
import csv
import itertools
from collections import Counter

SHORTEST = 60       # frames (1 second). A new top song that lasts less does not change the music


def follow(songs, shortest=SHORTEST):
    """The song to play on each frame of one artist's time at #1, given their top song on each frame.

    A song on top only briefly does not interrupt the one before it."""
    songs = list(songs)
    runs = [(song, len(list(run))) for song, run in itertools.groupby(songs)]
    long = [song for song, length in runs if length >= shortest]
    now = long[0] if long else Counter(songs).most_common(1)[0][0]
    playing = []
    for song, length in runs:
        if length >= shortest:
            now = song
        playing += [now] * length
    return playing


def award_songs(awards, plays):
    """The song for each award: (artist, song or None) pairs in, songs out.

    None becomes the artist's most played song that no other award of theirs uses, so that two
    awards in a row do not play the same clip. plays is {artist: Counter of songs}."""
    used = {(artist, song) for artist, song in awards if song}
    chosen = []
    for artist, song in awards:
        if not song:
            ranked = [name for name, _ in plays[artist].most_common()]
            song = next((name for name in ranked if (artist, name) not in used), ranked[0])
            used.add((artist, song))
        chosen.append(song)
    return chosen


def distinct(playing):
    """Names that differ whenever the artist does, for (artist, song) pairs, one for each frame.

    The producer starts new music only when the name changes. If two artists in a row have songs
    of the same name, the second gets an invisible mark."""
    names, before, mark = [], None, ""
    for artist, song in playing:
        if before and before != (artist, song):
            mark = "\u200b" if song == before[1] and not mark else ""
        names.append(song + mark)
        before = artist, song
    return names


def write(path, playing):
    """playing: one (artist, song) pair for each frame."""
    with open(path, "w", encoding="utf-8", newline="") as file:
        out = csv.writer(file)
        out.writerow(["frame", "name"])
        frame = 0
        for (_, song), run in itertools.groupby(playing):
            out.writerow([frame, song])
            frame += len(list(run))
