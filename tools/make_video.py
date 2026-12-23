#!/usr/bin/env python3
"""Turn a prepared data folder into a finished, checked video.

    python3 tools/make_video.py --data DIR --title "NAME in YEAR" --output "FILE.mp4"

Checks moments.csv and the bar colors, renders, adds the music, verifies the result and writes
"FILE - report.md" beside it. Missing artwork, silent music and dropped captions are
reported but do not stop the video. Existing videos are never replaced.
"""
import argparse
import contextlib
import csv
import io
import re
import shutil
import subprocess
import sys
from pathlib import Path

import colors
import moments
from bench import windows_path

ROOT = Path(__file__).resolve().parent.parent
VELVIZ = ROOT / "bin/Release/velviz"
VELVIZ_WINDOWS = ROOT / "bin/Windows/velviz.exe"  # draws and encodes on the graphics card
REQUIRED = ["entire_df.csv", "unique_songs_df.csv", "awards_export.csv", "moments.csv"]


def stop(message):
    raise SystemExit(f"STOPPED: {message}")


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def silent_cues(audio_dir):
    """Name every cue with no sound or almost none, awards included."""
    sys.path.insert(0, str(ROOT / "tests"))
    import timeline
    import wave
    silent = []
    quiet = io.StringIO()
    with wave.open(str(audio_dir / "temp_velviz_audio.wav")) as audio, contextlib.redirect_stdout(quiet):
        for cue in rows(audio_dir / "timing_info.csv"):
            try:
                timeline.check_audio(audio, [cue])
            except AssertionError:
                silent.append(f"No music at {float(cue['start_time']):.1f}s "
                              f"for {float(cue['duration']):.1f}s: {cue['song_id']}")
    return silent + quiet.getvalue().splitlines()


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--audio-dir", type=Path, help="defaults to the data folder")
    parser.add_argument("--title", required=True)
    parser.add_argument("--version", choices=moments.NOUNS, default="songs")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--linux", action="store_true", help="use the slower Linux build")
    args = parser.parse_args()
    data = args.data.resolve()
    audio_dir = (args.audio_dir or args.data).resolve()
    output = args.output.resolve()
    report = output.with_name(f"{output.stem} - report.md")

    if output.suffix != ".mp4":
        stop("--output must end in .mp4")
    if output.exists():
        stop(f"{output} already exists; choose another name")
    # The Windows build cannot read accented letters in its arguments.
    windows = (not args.linux and VELVIZ_WINDOWS.exists()
               and f"{args.title}{data}{output}".isascii())
    velviz = VELVIZ_WINDOWS if windows else VELVIZ
    build = "tools/build_windows.sh" if windows else "tools/build.sh"
    if not velviz.exists():
        stop(f"velviz is not built; run: sh {build}")
    if windows and any(source.stat().st_mtime > velviz.stat().st_mtime
                       for source in (ROOT / "src").glob("*.[ch]")):
        stop(f"the source is newer than {velviz}; run: sh {build}")
    missing = [data / name for name in REQUIRED if not (data / name).exists()]
    missing += [audio_dir / name for name in ("temp_velviz_audio.wav", "timing_info.csv")
                if not (audio_dir / name).exists()]
    if missing:
        stop("missing " + ", ".join(map(str, missing)))
    problems = moments.check_folder(data, args.version, audio_dir)
    if problems:
        stop("fix the captions or music, then run this again\n" + "\n".join(problems))

    problems = colors.check_folder(data)
    if problems:
        stop(f"bar colors do not match the covers; run: python3 tools/colors.py fix {data}\n"
             + "\n".join(problems[:10]))

    issues = [f"No artwork for {row['name']} by {row['artist']}"
              for i, row in enumerate(rows(data / "unique_songs_df.csv"))
              if not (data / f"export_images/{i}.jpg").exists()]
    issues += silent_cues(audio_dir)

    # The renderer and FFmpeg write here; the finished name appears only at the end.
    work = output.with_name(f".{output.stem}.partial")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    print(f"Rendering with {velviz.relative_to(ROOT)}. This takes several minutes.", flush=True)
    folders = [windows_path(data), windows_path(work)] if windows else [data, work]
    with (work / "render.log").open("w") as log:
        code = subprocess.run([velviz, "--title", args.title, "--data", folders[0], "--output", folders[1]],
                              cwd=ROOT, stderr=log).returncode
    log = (work / "render.log").read_text(errors="replace")
    if code:
        stop(f"velviz failed with code {code}; see {work / 'render.log'}\n{log[-500:]}")
    issues += re.findall(r"Moment (?:skipped|cut short)[^\r\n]*", log)

    print("Adding music.", flush=True)
    finished = work / "finished.mp4"
    code = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", work / "output.mp4",
                           "-i", audio_dir / "temp_velviz_audio.wav", "-map", "0:v:0", "-map", "1:a:0",
                           "-c:v", "copy", "-c:a", "aac", "-b:a", "320k", "-af", "apad", "-shortest",
                           "-movflags", "+faststart", finished]).returncode
    if code:
        stop(f"FFmpeg failed with code {code}")

    print("Verifying.", flush=True)
    check = subprocess.run([sys.executable, ROOT / "tests/timeline.py", "--data", data,
                            "--audio-dir", audio_dir, finished], cwd=ROOT, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if check.returncode:
        issues.insert(0, "Frame count, size or sync check failed: "
                      + check.stdout.strip().splitlines()[-1])

    chosen = rows(data / "moments.csv")
    samples = output.with_name(f"{output.stem} - frames")
    samples.mkdir(exist_ok=True)
    for row in chosen:
        frame = int(row["frame"]) + int(row["length"]) // 2
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(frame / 60), "-i", finished,
                        "-frames:v", "1", samples / f"{frame:05d}.png"], check=False)

    lines = [f"# {args.title}", "", f"Video: {output}", "", "## Important issues", ""]
    lines += [f"- {issue}" for issue in issues] or ["None found."]
    lines += ["", "## Awards", ""]
    lines += [f"- {a['category']}: {a['text']} ({a['stat']})" for a in rows(data / "awards_export.csv")]
    lines += ["", "## Moments", ""]
    lines += [f"- {int(row['frame']) / 60:.1f}s: {row['sentence']}" for row in chosen]
    lines += ["", "## Timing check", "", "```", check.stdout.strip(), "```", ""]
    report.write_text("\n".join(lines), encoding="utf-8")
    finished.rename(output)
    shutil.rmtree(work)
    print(f"Video: {output}\nReport: {report}\nCaption frames: {samples}")
    print("IMPORTANT ISSUES:\n" + "\n".join(issues) if issues else "No issues found.")
    return bool(check.returncode)


if __name__ == "__main__":
    sys.exit(main())
