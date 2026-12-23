# Velviz music timeline

The timeline creator owns listening history, ranks, artwork, awards and music.
Velviz presents each timestamp in `data/entire_df.csv` for one frame at 60 fps.
It uses the first twelve ranks. A track can leave and re-enter during a fade.
Ties retain their previous order below first place.

## Make a video

```sh
sh tools/build.sh                      # once, or after changing src/
python3 tools/colors.py fix DATA       # makes bar colors match the covers
python3 tools/moments.py find DATA     # writes DATA/moment_options.md
# write one caption per slot in DATA/moments.csv
python3 tools/moments.py check DATA
python3 tools/make_video.py --data DATA --title "NAME in YEAR" --output "FILE.mp4"
```

For album or artist charts, add `--version albums` or `--version artists` to the
`moments.py` and `make_video.py` commands.

[PIPELINE.md](PIPELINE.md) runs the whole process, from a Last.fm username to
finished videos, with a lead agent and Haiku workers.
`moments.csv` has the columns `frame`, `length` and `sentence`, one row per slot.
A slot starts on the frame of an event, such as a new #1, and ends before the
event stops being true on screen. Each new #1 gets a slot about that song when its
music starts, unless it leads for under 1.5 seconds. The slots after it are about
other songs. Facts use only the data up to the slot. Later
frames only decide the timing and which facts hold long enough to show. A caption
waits up to half a second for long bars to clear, then is skipped and reported.
Without `moments.csv`, velviz draws no captions. Put `**` around the one name
that should stand out. It is drawn bold, in the color of its bar. While a caption is up, long titles beside it
are shortened.

`tools/colors.py fix` changes only bar colors that do not match their cover, in
the bundle's CSV files. `make_video.py` stops if any are left. The chart and
award backgrounds are pale versions of the leading or winning bar's color.
Velviz ignores the background colors in the export.

`tests/moments.py` and `tests/colors.py` check the rules. `velviz` itself takes `--title`, `--data`
and `--output`, all optional, followed by any frame numbers to export as PNGs.

## Build and preview on Linux

Run from the repository root with the Raylib sources in
`build/external/raylib-master`, a C toolchain, FFmpeg, Premake 5 and a working
display. Regenerate the Makefiles when the source list changes.

```sh
(cd build && premake5 gmake)
make config=release_x64
mkdir -p output
sh tests/chart.sh
python3 tests/timeline.py
./bin/Release/velviz FRAME FRAME ...
```

Passing zero-based frame numbers writes PNGs to `output/` without opening a
video encoder. The simulation still runs from frame zero.
Compare the last two chart frames with
`cmp`. The zero-count export
row should hold the previous picture.

## Faster renders with the graphics card

On WSL, `sh tools/build_windows.sh` builds `bin/Windows/velviz.exe` with the gcc
in `C:\msys64`. `make_video.py` uses it when it exists; `--linux` forces the
Linux build. Rebuild both after changing the source. Time either one with
`python3 tools/bench.py LABEL`, adding `--windows` for the Windows build.

## Render with music

The renderer replaces `output/output.mp4` when run without arguments.
Use a separate filename for each finished cut.

```sh
./bin/Release/velviz
ffmpeg -n -i output/output.mp4 -i data/temp_velviz_audio.wav \
  -map 0:v:0 -map 1:a:0 -c:v copy -c:a aac -b:a 320k \
  -af apad -shortest -movflags +faststart "NAME in YEAR.mp4"
python3 tests/timeline.py "NAME in YEAR.mp4"
```

Three nine-second awards follow the last chart frame. The final picture stays on
screen for four extra frames, which keeps the original render length. The
audio filter adds silence at the end without moving any music. The timeline
creator deliberately folds leader changes shorter than 150 ms into the
preceding song. The timing test checks the remaining cue starts, award
boundaries, WAV duration and optional movie metadata.

## Awards

The legacy award labels assume the producer's seven-day window and its Top 10
filter. The cumulative result estimates streams from rolling counts. Days
in the Top 10 are accumulated time rounded down to whole days. The first
number-one date is the first chart timestamp at rank one for the winning
track ID in this year's export.
