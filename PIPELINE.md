# Listening-history video pipeline

For the agent that runs it. The work is done by `tools/run.py`. You run the commands,
decide the few items it asks about, look at the finished frames and reply.

## What the owner sends

```
Read /home/human/github/velviz/PIPELINE.md and run it.
Username: LASTFM_USERNAME
Name: NAME
Start date: 2026-01-01
End date: 2026-12-21
Versions: Songs, Artists, Albums
Captions: auto
```

Ask once if the username, name or dates are missing. `Versions` defaults to all three.
`Captions` defaults to `auto`: code writes them. `worker` has a Haiku worker rewrite them.
Otherwise run to the end without questions.

## Keep it cheap

Every call re-reads the whole thread, so few calls and short output matter most.

- Start in a new thread, on Sonnet. It does not need Opus. Use no helpers except for
  `Captions: worker`.
- If you are Opus, run the commands yourself, but give the pictures in steps 1 and 4 to one
  Sonnet worker (`claude-sonnet-5-5`, `effort: "medium"`) with that step's text and the
  file paths. Ask only for its decisions or the problems it sees.
- Do not read source code, either repository's README, logs, CSVs or old runs. If a command
  prints STOPPED, it shows the cause and names the log. Read only the end of that log.
- Do not write scripts. If the commands cannot do something, say so in the reply.
- Run `prepare` and `finish` in the background, and end your turn until they are done.

## 1. Prepare

```sh
cd /home/human/github/velviz
python3 tools/run.py prepare --user USERNAME --name NAME --start START --end END --versions songs artists albums
```

It gets the history and compares it with Last.fm's total, makes the rankings, awards,
artwork and music, checks each against its source, fixes colors and writes the captions.
In Artists, the music is the top song of the artist at #1 and changes with it. The song's
name is shown under the artist (`playing.csv`).
It prints `RUN` and the run's folder. Commands can be repeated: finished work is kept,
and changed data never replaces a run that has captions or a video.

If it lists items, look at `review.png` once (chart picture on the left, Last.fm's on the
right) and decide all of them, then run `prepare` again:

| Decision | Command |
|---|---|
| Right song, artist or album, even with another release's cover | `python3 tools/run.py accept RUN 1 2 5` (or `all`) |
| Wrong or missing, and you have a better file or link | `python3 tools/run.py use RUN 3 FILE_OR_URL` |
| "same album?" and it is a longer edition of it | `python3 tools/run.py merge RUN 4` |
| Missing, and one search did not find it | `accept` it. The report lists it |

Decisions are remembered for every later run. A single, a rerecording or a different album
that only shares its first words is not an edition: `accept` keeps the two bars apart.

## 2. Captions

With `auto` there is nothing to do.

With `worker`, start one T3 `delegate_task` per version, together, on
`providerInstanceId: "claudeAgent"`, `model: "claude-haiku-5-5"`,
`options: {"effort": "medium"}`.
Send only this:

> Read /home/human/github/velviz/tools/captions.md and follow it. Folder: RUN/VERSION.
> Check command: `python3 tools/run.py captions RUN VERSION`

Do not read the captions or send them back for style. If a worker fails, delete that
version's `captions.txt` and run `prepare` again for the automatic ones.

## 3. Finish

```sh
python3 tools/run.py finish RUN
```

About 5 minutes per version. It renders, adds the music, and checks length, frames,
silence, music cues, captions and awards. Then it writes the report and contact sheets.

## 4. Look and reply

Open the sheets it lists, once each. Look for wrong pictures, clipped text and captions
that touch bars. Fix a caption in `RUN/VERSION/captions.txt`, or a picture as in step 1
(only an item that `prepare` listed can be replaced; report any other). `finish`
then renders only that version, under a new name. Captions that are still true survive a new export.

Reply with:
1. Important issues, or "none".
2. Links to the videos.
3. The award winners.
4. A link to each video's ` - report.md`, which has its caption list.

Say that the sound was measured, not listened to.

## Rules

1. Never overwrite another user's data, a finished video or the caches.
2. Do not edit source code. If a stage cannot finish without it, stop that version and
   report the exact error. `merge` may change `tools/editions.json`.
3. Never print or copy credentials.
4. Every run uses `/home/human/song-timeline-visualization/music.db`. Never replace, reset
   or copy it. `run.py` adds checked files to it with `tools/library.py`.
5. Do not commit, push, or delete anything outside the run's folder.
