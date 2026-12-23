#!/usr/bin/env python3
"""The one music database: checked artwork and previews, kept for every user and run.

    python3 tools/library.py get  KIND NAME [--artist ARTIST]
    python3 tools/library.py save KIND NAME [--artist ARTIST] --file FILE [--album ALBUM] [--url URL] [--replace]
    python3 tools/library.py status

KIND is cover (a song's), music (a song's preview), album (its cover) or portrait (an
artist's; NAME is the artist). `get` prints the file, or exits with code 1 if it is not saved.
Many images are saved as a link only. `get` downloads those once and keeps the file.
From Python: import library; library.get(kind, name, artist); library.save(...).

This is the producer's own music.db and cache folders. Rows are only added or updated.
A backup is made before the first change of each process.
"""
import argparse
import contextlib
import os
import shutil
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(os.environ.get("MUSIC_LIBRARY", "/home/human/song-timeline-visualization"))
KINDS = ("cover", "music", "album", "portrait")
IMAGES = "cache/album_images_by_id"
backed_up = set()


def connect():
    path = ROOT / "music.db"
    if not path.exists():       # sqlite would quietly start an empty one
        raise SystemExit(f"STOPPED: {path} is missing. Do not create a new one; restore it from db_backups")
    db = sqlite3.connect(path, timeout=60)
    db.execute("PRAGMA foreign_keys = ON")
    return contextlib.closing(db)


def back_up(db):
    if ROOT in backed_up:
        return
    folder = ROOT / "db_backups"
    folder.mkdir(exist_ok=True)
    with contextlib.closing(sqlite3.connect(folder / f"music_backup_{time.time_ns() // 1000}.db")) as copy:
        db.backup(copy)
    backed_up.add(ROOT)


def one(db, sql, *values):
    row = db.execute(sql + " LIMIT 1", values).fetchone()
    return row and row[0]


def artist_id(db, name):
    return one(db, "SELECT id FROM Artists WHERE name = ? COLLATE NOCASE ORDER BY name != ?, id", name, name)


def song_id(db, name, artist):
    return one(db, "SELECT id FROM Songs WHERE name = ? COLLATE NOCASE AND artist_id = ? ORDER BY name != ?, id",
               name, artist, name)


def usable(path):
    return path if path.is_file() and path.stat().st_size else None


def get(kind, name, artist=None):
    """The saved file, or None."""
    with connect() as db:
        owner = artist_id(db, name if kind == "portrait" else artist or "")
        if owner is None:
            return None
        if kind == "portrait":
            return image(db, "Artists", owner, "cache/artist_images_by_id")
        if kind == "album":
            albums = db.execute("SELECT id FROM Albums WHERE name = ? COLLATE NOCASE AND artist_id = ? ORDER BY id",
                                (name, owner))
        else:
            song = song_id(db, name, owner) or one(
                db, "SELECT song_id FROM SongAlias WHERE alias_name = ? COLLATE NOCASE AND alias_artist = ? "
                "COLLATE NOCASE ORDER BY similarity DESC, id", name, artist)
            if kind == "music":
                path = one(db, "SELECT local_audio_path FROM Songs WHERE id = ?", song)
                return usable(ROOT / path) if path else None
            # The producer takes the same one: earliest release first, then the first saved.
            albums = db.execute("SELECT Albums.id FROM Albums JOIN SongVersions ON album_id = Albums.id "
                                "WHERE song_id = ? ORDER BY release_date, Albums.id", (song,))
        return next((p for (i,) in albums if (p := image(db, "Albums", i, IMAGES))), None)


def image(db, table, row, folder):
    """The saved image of an artist or album, downloaded from its saved link if needed."""
    target = ROOT / folder / f"{row}.jpg"
    if usable(target):
        return target
    url = one(db, f"SELECT image_url FROM {table} WHERE id = ?", row) or ""
    if not url.startswith("https://"):
        return None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}),
                                        timeout=25) as reply:
                data = reply.read()
            break
        except OSError:
            time.sleep(attempt + 1)
    else:
        return None
    if not data.startswith((b"\xff\xd8", b"\x89PNG", b"RIFF")):       # an error page, not a picture
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{target.name}.{os.getpid()}.new")
    partial.write_bytes(data)
    os.replace(partial, target)
    return target


def place(source, target):
    """Copy a file in one step, so another run never sees half of it."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{target.name}.{os.getpid()}.new")
    shutil.copyfile(source, partial)
    os.replace(partial, target)


def save(kind, name, artist=None, file=None, album=None, url=None, replace=False):
    """Add a checked file and return where it is kept. A saved one stays unless replace is set."""
    file = Path(file)
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind}")
    if not usable(file):
        raise ValueError(f"{file} is missing or empty")
    if kind != "portrait" and not artist:
        raise ValueError("an artist is needed")
    kept = get(kind, name, artist)
    if kept and not replace:
        return kept
    with connect() as db:
        back_up(db)
        with db:        # everything below is kept, or none of it
            db.execute("BEGIN IMMEDIATE")
            person = name if kind == "portrait" else artist
            owner = artist_id(db, person)
            if owner is None:
                owner = db.execute("INSERT INTO Artists (name) VALUES (?)", (person,)).lastrowid
            if kind == "portrait":
                target = ROOT / f"cache/artist_images_by_id/{owner}.jpg"
                if url:
                    db.execute("UPDATE Artists SET image_url = ? WHERE id = ?", (url, owner))
            else:
                song = None
                if kind != "album":
                    song = song_id(db, name, owner)
                    if song is None:
                        song = db.execute("INSERT INTO Songs (name, artist_id) VALUES (?, ?)", (name, owner)).lastrowid
                if kind == "music":
                    relative = f"cache/song_audios_by_id/{song}{file.suffix.lower()}"
                    target = ROOT / relative
                    db.execute("UPDATE Songs SET local_audio_path = ?, audio_url = COALESCE(?, audio_url) WHERE id = ?",
                               (relative, url, song))
                elif kept:
                    target = kept
                else:
                    title = name if kind == "album" else album or name
                    release = one(db, "SELECT id FROM Albums WHERE name = ? COLLATE NOCASE AND artist_id = ? ORDER BY id",
                                  title, owner)
                    if release is None or usable(ROOT / IMAGES / f"{release}.jpg") and kind == "cover" and \
                            (ROOT / IMAGES / f"{release}.jpg").read_bytes() != file.read_bytes():
                        release = db.execute("INSERT INTO Albums (name, artist_id, album_type) VALUES (?, ?, 'album')",
                                             (title, owner)).lastrowid
                    if song:
                        db.execute("INSERT OR IGNORE INTO SongVersions (album_id, song_id) VALUES (?, ?)", (release, song))
                    target = ROOT / IMAGES / f"{release}.jpg"
                    if url:
                        db.execute("UPDATE Albums SET image_url = ? WHERE id = ?", (url, release))
            place(file, target)
    return target


def status():
    with connect() as db:
        rows = {t: one(db, f"SELECT count(*) FROM {t}") for t in ("Artists", "Albums", "Songs")}
        paths = [p for (p,) in db.execute("SELECT local_audio_path FROM Songs WHERE local_audio_path IS NOT NULL")]
        sound = db.execute("PRAGMA integrity_check").fetchone()[0]
    images = sum(1 for _ in (ROOT / IMAGES).glob("*.jpg"))
    portraits = sum(1 for _ in (ROOT / "cache/artist_images_by_id").glob("*.jpg"))
    return (f"{ROOT / 'music.db'} ({sound}): {rows['Songs']} songs, {rows['Albums']} albums, {rows['Artists']} artists; "
            f"files: {images} covers, {portraits} portraits, {sum(bool(usable(ROOT / p)) for p in paths)} previews")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("get", "save"):
        command = commands.add_parser(action)
        command.add_argument("kind", choices=KINDS)
        command.add_argument("name")
        command.add_argument("--artist")
        if action == "save":
            command.add_argument("--file", type=Path, required=True)
            command.add_argument("--album")
            command.add_argument("--url")
            command.add_argument("--replace", action="store_true")
    commands.add_parser("status")
    args = vars(parser.parse_args())
    action = args.pop("action")
    result = {"get": get, "save": save, "status": status}[action](**args)
    if result is None:
        return 1
    print(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
