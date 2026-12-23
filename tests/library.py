"""Check the shared music database code on a small copy. Run from the repo root."""
import io
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import library  # noqa: E402

SCHEMA = """
CREATE TABLE Artists (id INTEGER PRIMARY KEY AUTOINCREMENT, spotify_id TEXT UNIQUE, name TEXT NOT NULL,
    image_url TEXT NOT NULL DEFAULT 'error_url');
CREATE TABLE Albums (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
    image_url TEXT NOT NULL DEFAULT 'error_url', spotify_id TEXT UNIQUE, release_date TEXT,
    artist_id INTEGER NOT NULL REFERENCES Artists(id), album_type TEXT);
CREATE TABLE Songs (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, audio_url TEXT, duration_ms INTEGER,
    artist_id INTEGER NOT NULL REFERENCES Artists(id), local_audio_path TEXT, UNIQUE(name, artist_id));
CREATE TABLE SongVersions (id INTEGER PRIMARY KEY AUTOINCREMENT, album_id INTEGER NOT NULL REFERENCES Albums(id),
    song_id INTEGER NOT NULL REFERENCES Songs(id), spotify_id TEXT UNIQUE, track_number INTEGER,
    UNIQUE(album_id, song_id));
CREATE TABLE SongAlias (id INTEGER PRIMARY KEY AUTOINCREMENT, alias_name TEXT NOT NULL, alias_artist TEXT,
    song_id INTEGER NOT NULL REFERENCES Songs(id), source TEXT NOT NULL, source_id TEXT, similarity REAL NOT NULL);
INSERT INTO Artists (name) VALUES ('Old Artist');
"""

with tempfile.TemporaryDirectory() as folder:
    root = library.ROOT = Path(folder)
    try:
        library.get("cover", "x", "y")
        raise AssertionError("a missing database must stop the run")
    except SystemExit:
        assert not (root / "music.db").exists()
    with sqlite3.connect(root / "music.db") as db:
        db.executescript(SCHEMA)
    red, blue, sound, empty = (root / n for n in ("red.jpg", "blue.jpg", "a.wav", "empty.jpg"))
    red.write_bytes(b"red"), blue.write_bytes(b"blue"), sound.write_bytes(b"sound"), empty.write_bytes(b"")

    assert library.get("cover", "Song", "Ana") is None
    library.save("cover", "Song", "Ana", red, album="First")
    library.save("music", "Song", "Ana", sound)
    library.save("portrait", "Ana", file=blue)
    assert library.get("cover", "Song", "Ana").read_bytes() == b"red"
    assert library.get("cover", "song", "ANA") and not library.get("cover", "Song", "Ben")
    assert library.get("album", "First", "Ana").read_bytes() == b"red"
    assert library.get("music", "Song", "Ana").read_bytes() == b"sound"
    assert library.get("portrait", "Ana").read_bytes() == b"blue"

    # Saving again changes nothing, unless a wrong file is being replaced.
    library.save("cover", "Song", "Ana", blue, album="First")
    assert library.get("cover", "Song", "Ana").read_bytes() == b"red"
    # Another song's cover never changes this one, even under the same album name.
    library.save("cover", "Other", "Ana", blue, album="First")
    assert library.get("cover", "Song", "Ana").read_bytes() == b"red"
    assert library.get("cover", "Other", "Ana").read_bytes() == b"blue"
    library.save("cover", "Song", "Ana", blue, album="First", replace=True)
    assert library.get("cover", "Song", "Ana").read_bytes() == b"blue"
    # A song that shares its cover shares its row.
    library.save("cover", "Third", "Ana", blue, album="First")
    for bad in (dict(file=empty), dict(file=root / "none.jpg")):
        try:
            library.save("cover", "Bad", "Ana", **bad)
            raise AssertionError("an unusable file must be refused")
        except ValueError:
            pass
    with sqlite3.connect(root / "music.db") as db:
        counts = [db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("Artists", "Songs", "Albums")]
    assert counts == [2, 3, 2], counts
    assert len(list((root / "db_backups").iterdir())) == 1
    # A saved link is downloaded once; an error page is not kept as a picture.
    class Reply(io.BytesIO):
        calls = 0
    replies = {"https://x/good": b"\xff\xd8picture", "https://x/bad": b"<html>gone"}

    def fake(request, timeout):
        Reply.calls += 1
        return Reply(replies[request.full_url])
    library.urllib.request.urlopen = fake
    with sqlite3.connect(root / "music.db") as db:
        for name in ("good", "bad"):
            db.execute("INSERT INTO Artists (name, image_url) VALUES (?, ?)", (name, f"https://x/{name}"))
        db.execute("INSERT INTO SongAlias (alias_name, alias_artist, song_id, source, similarity) "
                   "VALUES ('Song (Deluxe)', 'Ana', 1, 'test', 90)")
    assert library.get("portrait", "good").read_bytes().endswith(b"picture") and library.get("portrait", "good")
    assert library.get("portrait", "bad") is None and Reply.calls == 2
    assert library.get("cover", "Song (Deluxe)", "Ana") == library.get("cover", "Song", "Ana")

    library.get("music", "Song", "Ana").unlink()
    assert library.get("music", "Song", "Ana") is None      # a lost file is not reported as saved
    assert "3 songs" in library.status()
print("Library checks passed")
