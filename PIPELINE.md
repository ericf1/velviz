# Listening-history video pipeline

This file is for the lead agent (Opus). Read all of it, then run the stages in
order. You plan, start the workers, check their work and decide. Haiku workers
do the bounded jobs, using the briefs below.

## What the owner sends you

```
Read /home/human/github/velviz/PIPELINE.md and run it.
Username: LASTFM_USERNAME
Name: NAME
Start date: 2026-01-01
End date: 2026-12-21
Versions: Songs, Artists, Albums
```

`Versions` picks the videos. Use any of these, alone or together:

| Version | Each bar is | Picture on the bar |
|---|---|---|
| Songs | one song | its cover |
| Artists | one artist, all their songs added up | a portrait |
| Albums | one album, all its songs added up | its cover |

The title is `NAME in YEAR`. The year is the start date's year. If the username,
name or dates are missing, ask for them once, together. If Versions is missing,
make all three. Otherwise run to the end without asking questions.

## Where things are

Do not move, rename or copy either repository.

| What | Path |
|---|---|
| Producer: Last.fm history, rankings, artwork, music | `/home/human/song-timeline-visualization` |
| Renderer: velviz, captions, final video, checks | `/home/human/github/velviz` |
| Finished work and all intermediate files (WORKSPACE) | `/home/human/velviz/runs/USERNAME/YEAR` |
| Visual reference | the newest finished `.mp4` in `/home/human/github/velviz` |

Fixed settings: 7-day rolling window, one frame per 0.6 hours, 60 fps,
1920 x 1080, 12 visible positions, three awards of 9 seconds each, then a
4-frame final hold.

In the commands and briefs below, `VERSION` is `songs`, `artists` or `albums` in
lowercase. `LABEL` is the same word with a capital, for file names.

Create this layout. Never write one version's files into another's folder.

```
WORKSPACE/
  run.md                 progress, decisions and exact commands
  history/               raw Last.fm responses and the cleaned history
  assets/                artwork and music shared by the versions
  songs/data/            one complete velviz bundle per version
  artists/data/
  albums/data/
  Exports/               finished videos and reports
```

A complete bundle holds `entire_df.csv`, `unique_songs_df.csv`,
`awards_export.csv`, `timing_info.csv`, `temp_velviz_audio.wav` and
`export_images/`. Albums may add `album_versioning.csv` and
`export_version_images/`. Velviz uses those when they are present.

## Rules

1. **Never overwrite.** Another user's data, an existing export and the caches
   are not yours to replace. If a finished video exists, use a new name.
2. **`/home/human/github/velviz/data` is a shared drop folder.** The producer's
   part "a" writes there, and it holds someone's bundle now. See stage 2.
3. **Do not edit source code in either repository.** If a stage cannot finish
   without it, stop that version and report the exact error.
4. **Secrets.** Use the credentials the producer already has. Never print them,
   copy them into WORKSPACE or put them in a worker's brief.
5. **Do not trust a worker's word.** Run the stage's check yourself before you
   move on. A file that exists is not the same as a file that is right.
6. **Missing artwork or music never stops a video.** Retry, then record it as an
   important issue.
7. **Resume, do not restart.** Update `run.md` after every stage. On starting,
   read it and skip the stages whose checks still pass.
8. Do not commit, push, or delete anything outside WORKSPACE.

## Workers

The owner has chosen Claude Haiku for this pipeline. That overrides the general
rule in CLAUDE.md that sends subagents to Ollama Cloud.

- Use T3 `delegate_task` with `providerInstanceId: "claudeAgent"`,
  `model: "claude-haiku-5-5"`, `options: {"effort": "medium"}`. Call
  `orchestrator_capabilities` once first. If Haiku is unavailable, say so and do
  the job yourself. Do not switch to another model.
- Run at most 3 workers at once. Only stages 3 and 4 run in parallel.
- Workers know nothing about this file or this conversation. Send the whole
  brief with every CAPITAL placeholder filled in and full paths.
- If a check fails, send the worker the exact error once. If it fails again, fix
  it yourself or record it.
- Do not start a worker for something one command does.

## Stage 0: prepare (you)

1. Read `run.md` if it exists, and continue from there.
2. Read the producer's README and agent notes, then `generate_mp4/main.py`,
   `generate_mp4/velviz.py` and `generate_mp4/generate_audio.py`. Find out how to
   set the user, dates, version, window and interval, where the history and
   caches live, and which steps write to a database. Write the exact commands to
   `run.md`. Do not guess a command that you have not found in the code.
3. In velviz, read `RENDERING.md`. If `bin/Release/velviz` is missing or older
   than any file in `src/`, run `sh tools/build.sh`.
4. Confirm that you can reach Last.fm and the artwork and music sources, write
   to WORKSPACE, and open the display. To test the display, run this from the
   velviz folder and check that the PNG appears:
   `./bin/Release/velviz --data data --output WORKSPACE 0`
5. Check that at least 10 GB of disk space is free.

**Check:** every later stage has its real command in `run.md`. If access is
missing, stop here and tell the owner exactly what to allow.

## Stage 1: listening history (one worker)

> Fetch the complete Last.fm history for user USERNAME from START minus 7 days
> to the end of END, UTC. Work in /home/human/song-timeline-visualization and use
> this existing command: COMMAND. Do not edit source code and do not print
> credentials. Save the raw responses and the cleaned history in
> WORKSPACE/history. Then write WORKSPACE/history/check.md with: the total Last.fm
> reports for the period and the total you saved; the first and last scrobble
> time; every day with no scrobbles; how many exact duplicates (same time, artist
> and track) you removed; and how many scrobbles have no album. Retry a failed
> page up to 5 times. Reply with the contents of check.md and any page that
> still failed.

**Check:** the saved total matches Last.fm's total minus the duplicates. Days
without scrobbles are real gaps, not failed pages.

## Stage 2: rankings (you, one version at a time)

The producer writes each version to the same shared folder, so never run two at
once. For each version:

1. Before the first export, copy `/home/human/github/velviz/data` to
   `WORKSPACE/shared-data-backup`, and confirm that the copy is complete. Skip
   this if the producer's code lets you choose another output folder. In that
   case, export straight to `WORKSPACE/VERSION/data`.
2. Run the producer's existing export for this version. Keep its ranking,
   interpolation and award calculations as they are.
3. Copy the result to `WORKSPACE/VERSION/data`.
4. After the last version, restore the backup and confirm that it matches.

**Check:** in each `entire_df.csv`, the dates cover START to END, every time has
one row at placement 1, and `awards_export.csv` has 3 rows. Songs, Artists and
Albums must not contain the same names.

## Stage 3: artwork and music (one worker per version, in parallel)

> You are checking artwork and music for one version of a listening-history
> video. Version: VERSION. Data folder: WORKSPACE/VERSION/data. Do not edit source
> code or any file outside that folder and WORKSPACE/assets/VERSION. Do not print
> credentials. Reuse cached files before you download anything. Use the
> producer's existing fetch and fallback methods: COMMANDS.
>
> ARTWORK. Row N of unique_songs_df.csv, counting from 0 after the header, uses
> export_images/N.jpg. Songs need their cover, artists need a portrait, albums
> need their album cover. For every row, record where the image came from and the
> artist and title of the source's own record. The image is wrong if that artist
> or title does not match the row, even when the file exists. This has
> happened: a song once got another artist's album cover. Then open contact
> sheets of the images and look for blanks, placeholders and odd ones out.
>
> MUSIC. Every row of timing_info.csv needs a playable preview of the right
> recording. Compare artist, title and length with the source. Reject covers,
> karaoke, live and remix versions unless the row says so. Retry each failure
> with every fallback.
>
> Write WORKSPACE/VERSION/assets.csv with the header
> `type,item,status,source,source_artist,source_title,note`. Status is ok, fixed,
> doubtful or missing. Never mark something ok that you did not compare. Reply
> with the number of each status and every doubtful or missing item.

**Check:** `assets.csv` covers every row. Compare 10 random "ok" rows and all of
the doubtful ones yourself. If music changed, rebuild `temp_velviz_audio.wav`
with the producer. Then, from the velviz folder, run these for every version, in
this order and after the last artwork change:

```sh
python3 tools/colors.py fix WORKSPACE/VERSION/data
python3 tools/colors.py check WORKSPACE/VERSION/data
python3 tests/timeline.py --data WORKSPACE/VERSION/data --require-audio
```

Always run the color step. The producer's own color picking often returns a stock
gray, (93, 93, 93), for colorful covers. `fix` replaces bar colors that do not
match the cover and gives songs with the same cover the same color. Velviz takes
the chart and award backgrounds from the bars, so they follow. The render stops
if a color is still wrong.

## Stage 4: captions (one worker per version, in parallel)

First run this for each version, from the velviz folder:
`python3 tools/moments.py find WORKSPACE/VERSION/data --version VERSION`
It writes `moment_options.md`, a list of caption slots. Each slot starts on the
frame where something happens and lasts only while that stays true on screen,
between 2.7 and 4.8 seconds. It lists up to 5 songs, artists or albums with facts.
Never move a slot or reuse a caption from another slot: that is what makes
captions look out of step with the bars.

> You write the fun facts for a listening-history video. This is a writing job.
> All the research is done: do not analyse data, write scripts that compute
> facts, or start other agents.
>
> The video is an animated bar chart of one person's 12 most-played VERSION over
> the last 7 days. A short caption sits in the bottom right corner and changes
> about every 4 seconds, at the moment something happens on the chart. The owner
> wants the captions to be interesting, creative and about what is happening on
> screen right now.
>
> Work in /home/human/github/velviz. Write only WORKSPACE/VERSION/data/moments.csv.
> Do not edit or open anything else except the file in step 1.
>
> 1. Read WORKSPACE/VERSION/data/moment_options.md completely, in parts. The first
>    option in a slot is usually the biggest story, but choose the one that makes
>    the best caption.
> 2. Write moments.csv with the header `frame,length,sentence` and exactly one row
>    for every slot, in order. Copy each frame and length number. Put each sentence in "double
>    quotes". Put ** on both sides of exactly one name, the one the caption is
>    about: `180,235,"**Paper Moon** stormed to #1 in 9 hours."` It is shown in bold,
>    in the color of its bar. The ** marks do not count toward the length.
>
> How to write them:
> - Introduce a song, artist or album and give the most interesting thing about
>   it. One or two short sentences, within the character limit in
>   the slot's heading. Viewers are also watching the bars, so aim for 40 to 65.
> - Lead with what just happened: the first facts of the first option. That is
>   what the viewer sees at that moment. Older facts can only be the punchline.
> - Find the story: a takeover, a rivalry, a first-timer, a comeback, a song that
>   refuses to leave, an artist flooding the chart.
> - Playful and dramatic wording is welcome. Examples (invented songs):
>   "Paper Moon stormed to #1 in 9 hours. Blue Car never saw it coming."
>   "40 days in, and Paper Moon still won't leave the top 12."
>   "Ana Reyes brought friends: 5 new songs in 4 days."
> - Treat the songs like characters in a race. Most captions need a playful angle:
>   personality, drama, wordplay on the title, or a surprising contrast.
> - It must not read like a stats feed. At most 1 caption in 5 may say "took #1",
>   "hit #1" or "reached #1". Usually use one number, the most striking one.
>   Before: "Deep Water hit #1 45 days after entering, 1 play ahead of Blue Car."
>   After: "45 days under, and Deep Water finally comes up for air at #1."
> - Use all kinds of stories: first-timers, comebacks, long stays, exits, close
>   races, big climbs, and total plays (those count all songs together).
> - Vary the sentences. Do not start more than 3 captions the same way, and do
>   not feature one song more than 3 times.
> - Only this moment. Never hint at or mention what happens later, and never talk
>   about the whole year as if it were over. "So far this year" is fine.
> - Everything must come from that slot's facts for the name you use. Use numbers
>   exactly as given, with the same meaning. No outside knowledge, and no guesses
>   about the listener.
>
> 3. Run `python3 tools/moments.py check WORKSPACE/VERSION/data --version VERSION`
>    and fix the lines it names until it prints `moments.csv passed`. Then read
>    your captions once more: the checker cannot tell whether a caption is fun, or
>    whether its wording claims something that the facts do not say.
>
> Reply with every caption and its time in seconds (frame divided by 60).

**Check:** run the check command yourself. Then read every caption beside its
slot. The checker covers numbers, names, length and words that hint at the
future. You must catch claims without numbers that the facts do not support, and
repetitive wording. If more than 1 in 5 say "took #1", or it reads like a stats
feed, send it back once with three before-and-after examples from its own
captions.

## Stage 5: render (you, one version at a time)

From the velviz folder:

```sh
python3 tools/make_video.py --data WORKSPACE/VERSION/data \
  --title "NAME in YEAR" --version VERSION --output "WORKSPACE/Exports/NAME in YEAR - LABEL.mp4"
```

Run it in the background. It took 7 to 11 minutes per video before, and longer
on a busy machine, so never render two at once. It renders, adds the music, runs
the timing checks and writes `NAME in YEAR - LABEL - report.md`. If it prints
STOPPED, fix the cause it names and run it again.

**Check:** it exits with code 0, and you have read the "Important issues".

## Stage 6: look and listen (you)

For each video:

1. Look at every image in its `- frames` folder, plus a frame from each award and
   the last frame. Look for wrong or missing artwork, clipped text, captions
   touching bars, and a wrong name or title.
2. Run
   `ffmpeg -hide_banner -i VIDEO -vn -af silencedetect=n=-60dB:d=0.15 -f null -`.
   Explain every silence. The three awards must be audible for all 9 seconds.
3. Confirm that each award's winner in `awards_export.csv` matches the picture and
   the music source in `assets.csv`.

Fix what you can, then render only that version again under a new name.

## Stage 7: hand over

Write `WORKSPACE/Exports/verification-report.md`: one section per version with
the length, frame count, award winners, checks and unresolved issues. Only call
something checked if you checked it.

Reply to the owner with:
1. Important issues first, or "none".
2. Links to the finished videos.
3. The award winners.
4. The caption list for each version.
