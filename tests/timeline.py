"""Check a prepared 60 fps Velviz bundle and, optionally, its finished movie."""

import argparse
from array import array
import sys
import csv
import itertools
import json
import subprocess
import wave
from pathlib import Path

FPS = 60
DATA = Path("data")


def records(name, folder=DATA):
    with (folder / name).open(encoding="utf-8-sig", newline="") as file:
        yield from csv.DictReader(file)


def letters(name):
    """Cue names have the characters that files cannot have replaced."""
    return "".join(c for c in name if c.isalnum())


def check_audio(audio, cues):
    """Check the interior of each scheduled cue, excluding splice boundaries."""
    assert audio.getsampwidth() == 2, "Expected 16-bit PCM"
    rate = audio.getframerate()
    for cue in cues:
        duration = float(cue["duration"])
        if duration == 0:
            continue
        guard = min(0.010, duration / 4)
        audio.setpos(round((float(cue["start_time"]) + guard) * rate))
        samples = array("h", audio.readframes(round((duration - 2 * guard) * rate)))
        if sys.byteorder != "little":
            samples.byteswap()
        peak = max(map(abs, samples), default=0)
        assert peak, f"Silent audio: {cue['song_id']}"
        if peak <= 32:
            print(f"Near-silent cue at {float(cue['start_time']):.3f}s: {cue['song_id']} (peak {peak}/32768)")


def check_bundle(data=DATA, audio_dir=None, require_audio=False):
    audio_dir = audio_dir or data
    frames = 0
    previous = None
    changes = []
    # In Artists the music also changes while the same artist leads.
    songs = {}
    if (data / "playing.csv").exists():
        songs = {int(row["frame"]): row["name"] for row in records("playing.csv", data)}
    for _, group in itertools.groupby(records("entire_df.csv", data), key=lambda row: row["time"]):
        rows = list(group)
        leader = next(row for row in rows if int(row["placement"]) == 1)
        if leader["song_id"] != previous:
            assert not songs or frames in songs, f"playing.csv has no song for the new #1 at frame {frames}"
        if leader["song_id"] != previous or frames in songs:
            changes.append(frames)
            previous = leader["song_id"]
        frames += 1

    cues = list(records("timing_info.csv", audio_dir))
    awards = list(records("awards_export.csv", data))
    assert len(cues) == len(changes) + len(awards), "Unexpected number of audio segments"
    absorbed = 0
    silent = 0
    for start, end, cue in zip(changes, changes[1:] + [frames], cues):
        # The timeline creator absorbs snippets shorter than 150 ms into
        # the preceding song. These have no audible start to compare.
        if float(cue["duration"]) == 0:
            assert (end - start) / FPS < 0.150, (start, cue)
            absorbed += 1
        else:
            if songs:
                name = cue["song_id"].rsplit("+", 1)[0]
                assert letters(name) == letters(songs[start]), (songs[start], cue)
            assert round(float(cue["start_time"]) * FPS) == start, (start, cue)
            if not float(cue["actual_segment_duration"]):
                silent += 1
                print(f'Silent source at frame {start} ({round(float(cue["duration"]) * FPS)} frames): {cue["song_id"]}')
    print(f"{frames} chart frames, {len(changes) - absorbed - silent} audible cues, "
          f"{silent} silent, {absorbed} absorbed")
    for award, cue in zip(awards, cues[len(changes):]):
        assert round(float(cue["start_time"]) * FPS) == frames, (award, cue)
        assert round(float(cue["duration"]) * FPS) == 9 * FPS, cue
        print(f'{award["category"]} starts at frame {frames}')
        frames += 9 * FPS
    with wave.open(str(audio_dir / "temp_velviz_audio.wav")) as audio:
        if require_audio:
            check_audio(audio, cues)
        assert round(audio.getnframes() * FPS / audio.getframerate()) == frames
    return frames + 4


def check_movie(path, expected):
    info = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", path]
    )
    streams = {s["codec_type"]: s for s in json.loads(info)["streams"]}
    video = streams["video"]
    assert (video["width"], video["height"]) == (1920, 1080)
    assert video["avg_frame_rate"] == f"{FPS}/1"
    assert int(video["nb_frames"]) == expected
    audio = streams["audio"]
    assert abs(float(audio["start_time"]) - float(video["start_time"])) < 1 / FPS
    assert abs(float(audio["duration"]) - expected / FPS) < 0.03
    print(f"{path} passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--audio-dir", type=Path, help="defaults to the data folder")
    parser.add_argument("--require-audio", action="store_true")
    parser.add_argument("movies", nargs="*")
    args = parser.parse_args()
    expected_frames = check_bundle(args.data, args.audio_dir, args.require_audio)
    print(f"Expected {expected_frames} frames including the last award hold")
    for movie in args.movies:
        check_movie(movie, expected_frames)
