#!/usr/bin/env python3
"""Time the renderer and compare with earlier runs.

    python3 tools/bench.py "before"
    python3 tools/bench.py "gpu" --gpu
    python3 tools/bench.py "windows" --windows

Each run times the opening frames twice: "draw" throws the frames away, "full"
encodes them as a real render does. If the two are close, drawing is the slow
part; if full is much lower, encoding is. --gpu (AMD card, through the Windows
ffmpeg.exe) and --preset NAME (x264) try another encoder without rebuilding.
--windows times bin/Windows/velviz.exe from tools/build_windows.sh, encoding only.
Nothing in output/ is replaced except the history file.
"""
import argparse
import csv
import os
import re
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HISTORY = ROOT / "output/bench.csv"
COLUMNS = ["label", "data", "frames", "draw_fps", "full_fps"]
FULL_VIDEO = 15786
PROGRESS = re.compile(rb"Frame (\d+) \| elapsed ([\d.]+)s")

# Stands in for ffmpeg on velviz's PATH.
DISCARD = "#!/bin/sh\nexec cat >/dev/null\n"
SWAP_PRESET = """#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
args[args.index("-preset") + 1] = {preset!r}
os.execv({ffmpeg!r}, [{ffmpeg!r}] + args)
"""
# Same encoder settings as src/ffmpeg_windows.c.
USE_GPU = """#!/usr/bin/env python3
import os, subprocess, sys
args = sys.argv[1:]
folder, name = os.path.split(args[-1])
folder = subprocess.check_output(["wslpath", "-w", folder or "."], text=True).strip()
args = args[:args.index("-c:v")] + (
    "-c:v h264_amf -quality balanced -usage transcoding -rc vbr_peak -qmin 20 -qmax 28 "
    "-b:v 12M -maxrate 15M -bf 3 -refs 2 -pix_fmt yuv420p -an").split() + [folder + chr(92) + name]
os.execv({ffmpeg!r}, [{ffmpeg!r}] + args)
"""


def windows_path(path):
    return subprocess.check_output(["wslpath", "-w", path], text=True).strip()


def measure(velviz, data, frames, shim, windows=False, keep=None):
    """Return frames per second between velviz's first progress line and `frames`."""
    with tempfile.TemporaryDirectory() as work:
        env = dict(os.environ)
        if shim:
            fake = Path(work) / "bin/ffmpeg"
            fake.parent.mkdir()
            fake.write_text(shim)
            fake.chmod(0o755)
            env["PATH"] = f"{fake.parent}{os.pathsep}{env['PATH']}"
        command = [velviz, "--data", data, "--output", work]
        if windows:
            # Killing a Windows program from WSL can leave it running, so it
            # gets a frame limit just past the last progress line we need.
            command = [velviz, "--data", windows_path(data), "--output", windows_path(work),
                       "--frames", str(frames + 145)]
        process = subprocess.Popen(command, cwd=ROOT, env=env,
                                   stderr=subprocess.PIPE, start_new_session=True)
        first = last = None
        text = b""
        try:
            while chunk := os.read(process.stderr.fileno(), 4096):
                text += chunk
                for match in PROGRESS.finditer(text):
                    last = int(match[1]), float(match[2])
                    first = first or last
                if not windows and last and last[0] >= frames:
                    break
        finally:
            # velviz and the ffmpeg it started share this new process group.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            process.stderr.close()
        if not last or last[0] < frames:
            raise SystemExit(f"velviz stopped before frame {frames}:\n"
                             + text.decode(errors="replace")[-500:])
        if keep:
            shutil.copyfile(Path(work) / "output.mp4", keep)
        return (last[0] - first[0]) / (last[1] - first[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("label", help="what is being timed, such as 'before'")
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--frames", type=int, default=1500)
    encoder = parser.add_mutually_exclusive_group()
    encoder.add_argument("--preset", help="x264 preset to try instead of the built-in one")
    encoder.add_argument("--gpu", action="store_true", help="encode on the AMD card")
    encoder.add_argument("--windows", action="store_true", help="time the Windows build")
    parser.add_argument("--velviz", type=Path, help="defaults to the build being timed")
    parser.add_argument("--keep", type=Path, help="with --windows, save the timed video here")
    args = parser.parse_args()
    if args.keep and (not args.windows or args.keep.exists()):
        parser.error("--keep needs --windows and a new file name")
    if args.frames < 600:
        parser.error("--frames must be at least 600 for a steady number")
    program = "ffmpeg.exe" if args.gpu else "ffmpeg"
    ffmpeg = shutil.which(program)
    if not ffmpeg:
        parser.error(f"{program} is not on PATH")
    data = args.data.resolve()
    shim = None
    if args.gpu:
        shim = USE_GPU.format(ffmpeg=ffmpeg)
    elif args.preset:
        shim = SWAP_PRESET.format(preset=args.preset, ffmpeg=ffmpeg)

    build = "bin/Windows/velviz.exe" if args.windows else "bin/Release/velviz"
    velviz = (args.velviz or ROOT / build).resolve()
    if not velviz.exists():
        parser.error(f"{velviz} is not built")

    draw = "-"
    if not args.windows:
        print(f"Timing {args.frames} frames without encoding...", flush=True)
        draw = f"{measure(velviz, data, args.frames, DISCARD):.1f}"
    print(f"Timing {args.frames} frames with encoding...", flush=True)
    full = measure(velviz, data, args.frames, shim, args.windows, args.keep)

    new = not HISTORY.exists()
    HISTORY.parent.mkdir(exist_ok=True)
    with HISTORY.open("a", newline="") as file:
        writer = csv.writer(file)
        if new:
            writer.writerow(COLUMNS)
        writer.writerow([args.label, data, args.frames, draw, f"{full:.1f}"])
    with HISTORY.open(newline="") as file:
        runs = [run for run in csv.DictReader(file)
                if run["data"] == str(data) and run["frames"] == str(args.frames)]
    base = float(runs[0]["full_fps"])
    print(f"\n{'run':<24}{'draw fps':>10}{'full fps':>10}{'full video':>12}{'speedup':>9}")
    for run in runs:
        fps = float(run["full_fps"])
        print(f"{run['label'][:23]:<24}{run['draw_fps']:>10}{run['full_fps']:>10}"
              f"{FULL_VIDEO / fps / 60:>8.1f} min{fps / base:>8.2f}x")


if __name__ == "__main__":
    main()
