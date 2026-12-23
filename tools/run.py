#!/usr/bin/env python3
"""The whole video pipeline. Prints only what needs a decision; details go to logs in the run's folder.

    run.py prepare --user U --name N --start D --end D [--versions songs artists albums]
    run.py accept RUN ID... | use RUN ID FILE_OR_URL | merge RUN ID      (then run prepare again)
    run.py captions RUN VERSION
    run.py finish RUN

RUN is the folder that prepare prints. Every command can be repeated: finished work is kept.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
PRODUCER = Path("/home/human/song-timeline-visualization")
PYTHON = PRODUCER / ".venv/bin/python"
RUNS = Path("/home/human/velviz/runs")
REVIEWED = RUNS / "reviewed.json"      # decisions about doubtful items, kept for every later run
VERSIONS = ("songs", "artists", "albums")
KIND = {"songs": "cover", "artists": "portrait", "albums": "album"}
DIFFERENT = 22                         # mean color distance at which a cover is not Last.fm's
FPS, AWARD = 60, 540


def stop(message):
    raise SystemExit(f"STOPPED: {message}")


def rows(path):
    with open(path, encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def load(path, default=None):
    return json.loads(path.read_text()) if path.exists() else {} if default is None else default


def dump(path, value):
    partial = path.with_name(path.name + ".new")
    partial.write_text(json.dumps(value, ensure_ascii=False, indent=1))
    os.replace(partial, path)


def command(log, *words, env=None, ok=(0,)):
    """Run a program with its output in a log. Show the end of the log only if it fails."""
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w") as file:
        code = subprocess.run([str(w) for w in words], cwd=ROOT, stdout=file, stderr=subprocess.STDOUT,
                              env={**os.environ, **(env or {})}).returncode
    text = log.read_text(errors="replace").replace("\r", "\n")
    if code not in ok:
        stop(f"{Path(str(words[1])).name} failed with code {code}; full log: {log}\n{text[-1200:]}")
    return text


def digest(*parts):
    h = hashlib.sha1()
    for part in parts:
        h.update(part.read_bytes() if isinstance(part, Path) else str(part).encode())
    return h.hexdigest()


def open_run(folder):
    run = Path(folder).resolve()
    if not (run / "run.json").exists():
        stop(f"{run} was not made by run.py prepare")
    os.environ["VELVIZ_RUN"] = str(run)
    return run, load(run / "run.json")


# ---------------------------------------------------------------- prepare

def prepare(args):
    if args.end < args.start:
        stop("the end date is before the start date")
    run = (args.workspace or RUNS / args.user / str(args.start.year)).resolve()
    run.mkdir(parents=True, exist_ok=True)
    os.environ["VELVIZ_RUN"] = str(run)
    if shutil.disk_usage(run).free < 10e9:
        stop("less than 10 GB of disk space is free")
    config = load(run / "run.json")
    config.update(user=args.user, name=args.name, start=str(args.start), end=str(args.end),
                  title=f"{args.name} in {args.start.year}", versions=args.versions)
    dump(run / "run.json", config)
    print("RUN", run)

    newest = max(f.stat().st_mtime for f in (ROOT / "src").glob("*.[ch]"))
    for binary, script in (("Release/velviz", "build.sh"), ("Windows/velviz.exe", "build_windows.sh")):
        file = ROOT / "bin" / binary
        if not file.exists() or file.stat().st_mtime < newest:
            command(run / f"logs/{script}.log", "sh", TOOLS / script, ok=(0,) if "Release" in binary else range(-64, 256))

    history = run / "history"
    text = command(run / "logs/history.log", PYTHON, TOOLS / "history.py", "--user", args.user,
                   "--start", args.start, "--end", args.end, "--output", history)
    print(next(l for l in text.splitlines() if "Last.fm total" in l))
    rolling = history / f"{args.user}_{args.start.year}_7_rolling.csv"
    artists = {r["artist"].strip().lower() for r in rows(history / "scrobbles.csv")}

    for version in args.versions:
        folder = run / version
        # Only what changes this version: a merge matters to Albums, and only for artists in this history.
        merged = {a: e for a, e in load(TOOLS / "editions.json").items() if a in artists} if version == "albums" else ""
        key = digest(rolling, history / "scrobbles.csv", merged, TOOLS / "assets.py", TOOLS / "export.py",
                     *([TOOLS / "playing.py"] if version == "artists" else []),
                     args.start, args.end, config.get("replaced", {}).get(version, 0))
        if load(folder / "ready.json").get("key") == key:
            continue
        written = folder / "captions.txt"
        written = written.read_text(encoding="utf-8") if written.exists() else ""
        set_aside(folder)
        command(run / f"logs/export_{version}.log", PYTHON, TOOLS / "export.py", version, args.start, args.end, rolling,
                env={"VELVIZ_ROOT": str(folder)})
        check_bundle(folder / "data", args.start, args.end)
        dump(folder / "ready.json", {"key": key})
        (folder / "earlier_captions.txt").write_text(written, encoding="utf-8")

    review = check_assets(run, args.versions, save=not args.no_save)
    if review:
        print(f"\n{len(review)} items need a decision. Pictures (chart | Last.fm): {run / 'review.png'}")
        for item in review:
            print(f"{item['id']}. {item['text']}")
        print("Decide each with accept, use or merge, then run prepare again.")
        return 1

    for version in args.versions:
        data = run / version / "data"
        log = run / f"logs/check_{version}"
        command(log.with_suffix(".colors.log"), PYTHON, TOOLS / "colors.py", "fix", data)
        command(log.with_suffix(".color_check.log"), PYTHON, TOOLS / "colors.py", "check", data)
        silent = any(r["status"] == "missing" and r["type"] == "music" for r in rows(run / version / "assets.csv"))
        command(log.with_suffix(".timeline.log"), PYTHON, ROOT / "tests/timeline.py", "--data", data,
                *([] if silent else ["--require-audio"]))
        write_slots(run / version, version)
        problems = check_captions(run / version, version)
        print(f"{version}: ready, {len(rows(data / 'moments.csv'))} captions" + "".join(f"\n  {p}" for p in problems))
    return 0


def set_aside(folder):
    """Make room for a new export. Anything with captions in it is kept under another name."""
    if not folder.exists():
        return
    if (folder / "data/moments.csv").exists() or (folder / "captions.txt").exists():
        n = 1
        while (kept := folder.with_name(f"{folder.name}.old{n}")).exists():
            n += 1
        folder.rename(kept)
        print(f"The data changed, so the earlier {folder.name} are now in {kept}")
    else:
        shutil.rmtree(folder)


def check_bundle(data, start, end):
    import pandas as pd
    chart = pd.read_csv(data / "entire_df.csv", keep_default_na=False, low_memory=False)
    time = pd.to_datetime(chart["time"])
    if str(time.min())[:10] > str(start) or str(time.max())[:10] < str(end):
        stop(f"{data} covers {time.min()} to {time.max()}")
    if (chart[chart.placement == 1].groupby("time").size() != 1).any() or \
            chart[chart.placement == 1].time.nunique() != chart.time.nunique():
        stop(f"{data}: some times do not have exactly one #1")
    if len(rows(data / "awards_export.csv")) != 3:
        stop(f"{data} does not have 3 awards")


# ---------------------------------------------------------------- artwork and music

def check_assets(run, versions, save):
    """Compare every picture and preview with its source. Save good ones, return the rest."""
    from concurrent.futures import ThreadPoolExecutor
    import assets
    reviewed, review, pictures = load(REVIEWED), [], []
    before = assets.library.status()

    def judge(item):
        """item: version, kind, name, artist, file. Adds status, info and the reason for a doubt."""
        file, kind = Path(item["file"]), item["kind"]
        info = load(file.with_suffix(".json"))
        item.update(info=info, theirs=None, status="ok", why="")
        source = info.get("source", "")
        if not source or not file.exists():
            item.update(status="missing", why="nothing found")
        elif source not in ("music.db", "manual"):
            same = assets.edition if kind == "album" else assets.norm
            if same(info["title"]) != same(item["name"]) or assets.norm(info["artist"]) != assets.norm(item["artist"]):
                item.update(status="doubtful", why=f"the source calls it {info['title']} by {info['artist']}")
            elif kind == "music":
                if assets.BAD.search(info["title"]) and not assets.BAD.search(item["name"]):
                    item.update(status="doubtful", why=f"maybe another recording: {info['title']}")
            elif kind != "portrait":
                compare(item)
        item["seen"] = "|".join(str(info.get(k, "")) for k in ("source", "artist", "title", "album"))
        item["key"] = f"{kind}|{item['name']}|{item['artist']}"
        if item["status"] != "ok" and reviewed.get(item["key"]) == item["seen"]:
            item["status"] = "missing" if item["status"] == "missing" else "accepted"
            item["decided"] = True
        return item

    def compare(item):
        artist = item["artist"].lower()
        titles = (assets._titles[assets.edition(item["name"]), artist] if item["kind"] == "album"
                  else assets.albums[item["name"].lower(), artist])
        near = [(distance(item["file"], p), p) for t in list(titles) if (t, artist) in assets.images
                if (p := lastfm_picture(assets, assets.images[t, artist]))]
        if not near:
            item.update(status="doubtful", why="Last.fm has no picture to compare with")
        elif min(near)[0] >= DIFFERENT:
            item.update(status="doubtful", why="the cover differs from Last.fm's", theirs=min(near)[1])

    for version in versions:
        folder, data = run / version, run / version / "data"
        items = [dict(version=version, kind=KIND[version], name=r["name"], artist=r["artist"] or r["name"], file=r["url"])
                 for r in rows(data / "unique_songs_df.csv")]
        songs = [(r["name"], r["artist"]) for r in rows(folder / "work/leaders.csv")]
        songs += [(r["audio_name"], r["audio_artist"]) for r in rows(data / "awards_export.csv")]
        items += [dict(version=version, kind="music", name=n, artist=a, file=str(assets.cached("music", assets.key(n, a), "wav")[0]))
                  for n, a in dict.fromkeys(songs)]
        for item in items:           # looked up here because the threads below share these tables
            assets._titles[assets.edition(item["name"]), item["artist"].lower()]
            assets.albums[item["name"].lower(), item["artist"].lower()]
        with ThreadPoolExecutor(8) as pool:
            items = list(pool.map(judge, items))
        with open(folder / "assets.csv", "w", newline="") as file:
            out = csv.writer(file)
            out.writerow("type,item,status,source,source_artist,source_title,note".split(","))
            for i in items:
                out.writerow(["music" if i["kind"] == "music" else "artwork", f"{i['name']} by {i['artist']}", i["status"],
                              *(i["info"].get(k, "") for k in ("source", "artist", "title")), i["why"]])
        if save:
            for i in items:
                # A cover from another release is fine for one video, but must not become everyone's.
                if i["info"].get("source") != "music.db" and (i["status"] == "ok" or i["status"] == "accepted" and i["kind"] == "music"):
                    keep(assets, i)
        review += [i for i in items if i["status"] != "ok" and not i.get("decided")]
        if version == "albums":
            review += split_editions(assets, items, reviewed)

    unique = {i["key"]: i for i in review}
    review = [dict(i, id=n) for n, i in enumerate(unique.values(), 1)]
    for i in review:
        if i["kind"] == "edition":
            i["text"] = f"same album? merge counts '{i['name']}' ({i['plays']} plays) as '{i['into']}' by {i['artist']}"
        else:
            i["text"] = f"{i['status']} {i['kind']}: {i['name']} by {i['artist']} - {i['why']}"
            if i["kind"] != "music" and i["status"] != "missing":
                pictures.append(i)
    dump(run / "review.json", [{k: i.get(k) for k in ("id", "kind", "name", "artist", "file", "key", "seen", "into")} for i in review])
    contact_sheet(run / "review.png", pictures)
    after = assets.library.status()
    count = lambda text: [int(n) for n in re.findall(r"(\d+) (?:songs|albums|artists|covers|portraits|previews)", text)]
    if any(b < a for a, b in zip(count(before), count(after))) or "(ok)" not in after:
        stop(f"the music database lost something.\nbefore: {before}\nafter: {after}")
    with (run / "logs/library.log").open("a") as log:
        log.write(f"{dt.datetime.now():%Y-%m-%d %H:%M}\nbefore: {before}\nafter:  {after}\n")
    return review


def keep(assets, item):
    file = Path(item["file"])
    if assets.library.get(item["kind"], item["name"], None if item["kind"] == "portrait" else item["artist"]):
        return
    if item["kind"] == "music":
        small = file.with_suffix(".flac")
        if not small.exists():
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", file, small], check=True)
        file = small
    album = assets.album_of(item["name"], item["artist"]) if item["kind"] == "cover" else None
    assets.library.save(item["kind"], item["name"], None if item["kind"] == "portrait" else item["artist"], file, album=album)


def split_editions(assets, items, reviewed):
    """An album whose title begins with the whole title of a bar by the same artist is often the same album."""
    from collections import Counter
    plays = Counter()
    for (track, artist), titles in assets.albums.items():
        for title in titles:
            plays[assets.album_of(track, artist), artist] += titles[title]
    found = []
    for bar in (i for i in items if i["kind"] == "album"):
        short, artist = bar["name"], bar["artist"].lower()
        for (title, by), count in plays.items():
            if by != artist or count < 10 or title == short:
                continue
            a, b = assets.norm(title), assets.norm(short)
            if a != b and a.startswith(b) and not title[len(short):][:1].isalnum():
                key = f"edition|{title}|{bar['artist']}"
                if reviewed.get(key) != short:
                    found.append(dict(kind="edition", name=title, artist=bar["artist"], into=short, plays=count,
                                      key=key, seen=short, status="doubtful"))
    return found


def small(path):
    import numpy as np
    from PIL import Image
    return np.asarray(Image.open(path).convert("RGB").resize((16, 16), Image.LANCZOS)).astype(float)


def distance(a, b):
    return float(abs(small(a) - small(b)).mean())


def lastfm_picture(assets, url):
    import io
    import threading
    from PIL import Image
    folder = assets.A / "lastfm"
    folder.mkdir(exist_ok=True)
    target = folder / (hashlib.sha1(url.encode()).hexdigest() + ".png")
    if not target.exists():
        partial = target.with_name(f"{target.stem}.{threading.get_ident()}.tmp")
        try:
            Image.open(io.BytesIO(assets.S.get(url, timeout=20).content)).convert("RGB").resize((64, 64)).save(partial, "PNG")
        except Exception:
            return None
        partial.replace(target)
    return target


def contact_sheet(path, items):
    from PIL import Image, ImageDraw, ImageFont
    path.unlink(missing_ok=True)
    if not items:
        return
    across = 5
    sheet = Image.new("RGB", (across * 250, -(-len(items) // across) * 145), "white")
    draw, font = ImageDraw.Draw(sheet), ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 12)
    for n, i in enumerate(items):
        x, y = n % across * 250, n // across * 145
        for k, file in enumerate((i["file"], i["theirs"])):
            if file:
                sheet.paste(Image.open(file).convert("RGB").resize((118, 118)), (x + k * 121, y))
        draw.text((x + 2, y + 121), f"{i['id']}. {i['name']}"[:34], "black", font)
    sheet.save(path)


def decide(args):
    run, config = open_run(args.run)
    items = {str(i["id"]): i for i in load(run / "review.json")}
    ids = list(items) if args.ids == ["all"] else args.ids
    if unknown := [i for i in ids if i not in items]:
        stop(f"not in the last review: {', '.join(unknown)}")
    if args.action == "accept":
        reviewed = load(REVIEWED)
        reviewed.update({items[i]["key"]: items[i]["seen"] for i in ids})
        dump(REVIEWED, reviewed)
    elif args.action == "merge":
        editions = load(TOOLS / "editions.json")
        for i in (items[i] for i in ids):
            if i["kind"] != "edition":
                stop(f"{i['id']} is not a pair of albums")
            editions.setdefault(i["artist"].lower(), {})[i["name"]] = i["into"]
        dump(TOOLS / "editions.json", editions)
    else:
        import assets
        item = items[ids[0]]
        target = Path(item["file"])
        if item["kind"] == "edition":
            stop("use is for artwork and music; choose merge or accept")
        if item["kind"] == "music":
            done = not subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", args.file, "-t", "30", "-ac", "2", "-ar", "44100",
                                       target]).returncode
        else:
            done = assets.save_image(args.file if args.file.startswith("http") else Path(args.file), target)
        if not done:
            stop(f"{args.file} could not be read as {item['kind']}")
        assets.note(target, source="manual", artist=item["artist"], title=item["name"], album="", note=args.file)
        kind, label = "music" if item["kind"] == "music" else "artwork", f"{item['name']} by {item['artist']}"
        count = config.setdefault("replaced", {})
        for version in config["versions"]:
            if any(r["type"] == kind and r["item"] == label for r in rows(run / version / "assets.csv")) and \
                    (kind == "music" or KIND[version] == item["kind"]):
                count[version] = count.get(version, 0) + 1
        dump(run / "run.json", config)
    print("Saved. Run prepare again when every item has a decision.")
    return 0


# ---------------------------------------------------------------- captions

def write_slots(folder, version):
    import drafts
    import moments
    slots = moments.find(moments.load(folder / "data"), version)
    (folder / "data/moment_options.md").write_text(moments.write_options(slots), encoding="utf-8")
    lines = []
    for s in slots:
        choices = []
        for o in s["options"][:3]:
            who = moments.short(o["name"]) + (f" by {o['artist']}" if o["artist"] else "")
            facts = [f for f in o["facts"] if f != "now #1" and "different" not in f]
            choices.append(f"{who}: " + "; ".join((facts or o["facts"])[:5]))
        lines.append(f"{s['frame']} | {s['limit']} | " + ("NEW #1 " if s["lead"] else "") + " || ".join(choices))
    (folder / "captions_todo.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if not (folder / "captions.txt").exists():         # never replace captions someone has written
        # After a new export, keep every earlier caption that is still true in the same slot.
        earlier = folder / "earlier_captions.txt"
        earlier = dict(line.split("|", 1) for line in earlier.read_text(encoding="utf-8").splitlines() if "|" in line) \
            if earlier.exists() else {}
        (folder / "captions.txt").write_text(
            "".join(f"{f}|{t}\n" for f, t in drafts.write(slots, earlier)), encoding="utf-8")


def captions(args):
    run, _ = open_run(args.run)
    problems = check_captions(run / args.version, args.version)
    print("\n".join(problems) or "passed")
    return bool(problems)


def check_captions(folder, version):
    """Turn captions.txt into moments.csv, and check it against the chart and the music."""
    import drafts
    import moments
    source = folder / "captions.txt"
    if not source.exists():
        return [f"{source} is missing"]
    slots = moments.find(moments.load(folder / "data"), version)
    length = {str(s["frame"]): s["length"] for s in slots}
    texts, problems = {}, []
    for line in source.read_text(encoding="utf-8").splitlines():
        if line.strip():
            frame, bar, text = line.partition("|")
            frame = frame.strip()
            if not bar or frame not in length:
                problems.append(f"not a line from captions_todo.txt: {line[:60]}")
            elif frame in texts:
                problems.append(f"frame {frame} is there twice")
            texts[frame] = text.strip()
    if problems:
        return problems
    with open(folder / "data/moments.csv", "w", encoding="utf-8", newline="") as file:
        out = csv.writer(file)
        out.writerow(["frame", "length", "sentence"])
        out.writerows((f, length[f], texts[f]) for f in length if f in texts)
    found = [f"frame {s['frame']}: {p}" for s in slots for p in drafts.claims(texts.get(str(s["frame"]), ""), s)]
    return found + moments.check_folder(folder / "data", version)


# ---------------------------------------------------------------- finish

def finish(args):
    run, config = open_run(args.run)
    for version in config["versions"]:
        if problems := check_captions(run / version, version):
            stop(f"{version} captions:\n" + "\n".join(problems[:20]))
    exports = run / "Exports"
    exports.mkdir(exist_ok=True)
    bad = 0
    for version in config["versions"]:
        folder = run / version
        key = digest(folder / "data/moments.csv", folder / "data/entire_df.csv", folder / "data/unique_songs_df.csv",
                     folder / "data/temp_velviz_audio.wav", config["title"], *(folder / "data").glob("playing.csv"))
        done = load(folder / "video.json")
        video = Path(done.get("video", "none"))
        if done.get("key") != key or not video.exists():
            video, n = exports / f"{config['title']} - {version.title()}.mp4", 2
            while video.exists():
                video, n = exports / f"{config['title']} - {version.title()} ({n}).mp4", n + 1
            command(run / f"logs/render_{version}.log", PYTHON, TOOLS / "make_video.py", "--data", folder / "data",
                    "--title", config["title"], "--version", version, "--output", video)
            dump(folder / "video.json", {"key": key, "video": str(video)})
        issues = verify(folder, version, video)
        bad += len(issues)
        awards = [f"- {a['category']}: {a['text']} ({a['stat']})" for a in rows(folder / "data/awards_export.csv")]
        sheets = contact_frames(folder, video)
        section = [f"## {version.title()}", f"Video: {video}", "Issues: " + ("; ".join(issues) or "none"), *awards, ""]
        dump(folder / "video.json", {"key": key, "video": str(video), "report": section})
        print(f"\n{version}: {video}\nissues: " + ("\n  ".join(issues) or "none"))
        print("\n".join(awards) + "\nlook at: " + " ".join(map(str, sheets)))
    report = [f"# {config['title']}: verification report", "", (run / "history/check.md").read_text()]
    for version in VERSIONS:                 # versions finished earlier keep their section
        report += load(run / version / "video.json").get("report", [])
    report.append("Checked by code: length, frames, silence, music cues, award sources, captions. Sound was not listened to.")
    (exports / "verification-report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"\nreport: {exports / 'verification-report.md'}")
    return bool(bad)


def verify(folder, version, video):
    """Everything about a finished video that code can judge."""
    import assets
    import moments
    data = folder / "data"
    text = video.with_name(f"{video.stem} - report.md").read_text()
    found = re.findall(r"^- (.*)", text.split("## Important issues")[1].split("## Awards")[0], re.M)
    sound = subprocess.run(["ffmpeg", "-hide_banner", "-i", video, "-vn", "-af", "silencedetect=n=-60dB:d=0.15",
                            "-f", "null", "-"], capture_output=True, text=True)
    if sound.returncode:
        found.append("the sound could not be read")
    found += [f"silence from {float(s):.1f}s" for s in re.findall(r"silence_start: (-?[\d.]+)", sound.stderr)]
    cues = rows(data / "timing_info.csv")
    slots = moments.find(moments.load(data), version)
    for s in slots:                          # for songs the caption checker has compared these already
        if version == "songs" or not s["lead"]:
            continue
        cue = next((c["song_id"] for c in cues
                    if round(float(c["start_time"]) * FPS) <= s["frame"] < round(float(c["end_time"]) * FPS)), "nothing")
        who = s["options"][0]
        artist = who["name"] if version == "artists" else who["artist"]
        song = cue[:-len(artist) - 1]
        if not cue.endswith("+" + artist) or version == "albums" and (assets.album_of(song, artist) or song) != who["name"]:
            found.append(f"at {s['frame'] / FPS:.1f}s the caption is about {who['name']}, but the music is {cue}")
    unique = rows(data / "unique_songs_df.csv")
    for a in rows(data / "awards_export.csv"):
        bar = unique[int(a["index"])]
        name = f"{bar['name']} by {bar['artist']}" if bar["artist"] else bar["name"]
        artist = bar["artist"] or bar["name"]
        if name != a["text"] or a["audio_artist"] != artist or \
                version == "songs" and a["audio_name"] != bar["name"] or \
                version == "albums" and (assets.album_of(a["audio_name"], artist) or a["audio_name"]) != bar["name"]:
            found.append(f"award '{a['category']}' shows {a['text']}, picture {name}, music {a['audio_name']} by {a['audio_artist']}")
    found += [f"missing {r['type']}: {r['item']}" for r in rows(folder / "assets.csv") if r["status"] == "missing"]
    return list(dict.fromkeys(found))


def contact_frames(folder, video):
    """Every caption frame, 24 to a sheet, and one sheet with the awards and the last frame."""
    out = folder / "review"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-pattern_type", "glob", "-i",
                    str(video.with_name(f"{video.stem} - frames")).replace("[", "\\[") + "/*.png",
                    "-vf", "scale=480:-1,tile=4x6:padding=4", out / "captions%d.png"], check=True)
    total = int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=nb_frames",
                                "-of", "csv=p=0", video], capture_output=True, text=True, check=True).stdout.strip(", \n"))
    picks = [total - 4 - AWARD * n + AWARD * 2 // 3 for n in (3, 2, 1)] + [total - 1]
    first = (picks[0] - 60) // FPS
    chosen = "+".join(f"eq(n\\,{p - first * FPS})" for p in picks)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(first), "-i", video, "-vf",
                    f"select={chosen},scale=960:-1,tile=2x2:padding=4", "-frames:v", "1", out / "awards.png"], check=True)
    return sorted(out.glob("*.png"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    actions = parser.add_subparsers(dest="action", required=True)
    p = actions.add_parser("prepare")
    p.add_argument("--user", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--start", type=dt.date.fromisoformat, required=True)
    p.add_argument("--end", type=dt.date.fromisoformat, required=True, help="the last day, included")
    p.add_argument("--versions", nargs="+", type=str.lower, choices=VERSIONS, default=list(VERSIONS))
    p.add_argument("--workspace", type=Path, help="defaults to runs/USER/YEAR")
    p.add_argument("--no-save", action="store_true", help="add nothing to the music database")
    for name in ("accept", "merge", "use"):
        p = actions.add_parser(name)
        p.add_argument("run")
        p.add_argument("ids", nargs=1 if name == "use" else "+")
        if name == "use":
            p.add_argument("file")
    p = actions.add_parser("captions")
    p.add_argument("run")
    p.add_argument("version", choices=VERSIONS)
    actions.add_parser("finish").add_argument("run")
    args = parser.parse_args()
    return {"prepare": prepare, "captions": captions, "finish": finish}.get(args.action, decide)(args)


if __name__ == "__main__":
    if Path(sys.prefix) != PYTHON.parent.parent:         # pandas and Pillow are in the producer's environment
        os.execv(PYTHON, [str(PYTHON), *sys.argv])
    sys.exit(main())
