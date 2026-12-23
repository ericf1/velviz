"""Artwork and previews, matched on artist and title. Each file has a .json naming its source record.

Used by export.py and run.py, which name the run's folder in VELVIZ_RUN."""
import collections, csv, hashlib, io, json, os, re, subprocess, time, unicodedata
from pathlib import Path
import numpy as np, requests
from PIL import Image
import library
W = Path(os.environ['VELVIZ_RUN'])
A = W / 'assets'
for d in ('cover', 'portrait', 'music'): (A / d).mkdir(parents=True, exist_ok=True)
S = requests.Session()

def norm(t):
    t = unicodedata.normalize('NFKD', t.casefold()).replace('&', 'and')
    # "with" is a credit only in brackets: "Stay With Me" and "With Heaven On Top" are titles
    t = re.sub(r"\s*[\(\[](feat\.?|ft\.?|with)\s[^\)\]]*[\)\]]|(?<=\S)\s+(feat|ft)\.?\s[^\)\]]*", '', t)
    t = re.sub(r'\s*-?\s*[\(\[]?\b(\d{4} )?remaster(ed)?( \d{4})?( version)?[\)\]]?', '', t)
    k = ''.join(c for c in t if c.isalnum())
    return k or t.strip()
def edition(t):
    return norm(re.sub(r'\s*[\(\[][^\)\]]*(deluxe|edition|version|expanded|bonus|remaster)[^\)\]]*[\)\]]', '', t, flags=re.I))
def key(*p): return hashlib.sha1('___'.join(p).encode()).hexdigest()[:20]

def get(url, **params):
    for n in range(4):
        try:
            r = S.get(url, params=params, timeout=20)
            if r.status_code == 200:
                d = r.json()
                if 'error' not in d: return d
        except (requests.RequestException, ValueError): pass
        time.sleep(1.5 * (n + 1) * (3 if 'itunes' in url else 1))
    return {}

# What Last.fm says each track's album is, and that album's image
albums, images = collections.defaultdict(collections.Counter), {}
size = collections.defaultdict(set)
with open(W / 'history/scrobbles.csv') as f:
    for r in csv.DictReader(f):
        a = r['artist'].strip().lower()
        albums[r['track'].strip().lower(), a][r['album']] += 1
        size[r['album'], a].add(r['track'])
        if r['image'] and '2a96cbd8b46e442fc41c2b86b821562f' not in r['image']: images[r['album'], a] = r['image']
_titles = collections.defaultdict(collections.Counter)
for (t, a), c in albums.items():
    for al, n in c.items(): _titles[edition(al), a][al] += n
# Extended releases whose names have no bracket: {artist: {extended title: original title}}
EDITIONS = json.loads(Path(__file__).with_name('editions.json').read_text())
def album_of(name, artist):
    """The most played real album holding the track; its single only if there is no album. Editions share one title."""
    a = artist.lower(); c = albums.get((name.lower(), a))
    if not c: return None
    total = sum(c.values())
    full = {al: n for al, n in c.items() if len(size[al, a]) >= 4 and n >= .05 * total}
    best = max(full or c, key=(full or c).get)
    title = _titles[edition(best), a].most_common(1)[0][0]
    return EDITIONS.get(a, {}).get(title, title)

def tracks(name, artist):
    """Exact artist and title matches from Deezer, then iTunes."""
    bare = re.sub(r'\s*[\(\[]?\b(feat|ft)\.? .*', '', name)
    out = []
    def add(src, items):
        for t, ar, al, dur, prev, art, id in items:
            if norm(t) == norm(name) and norm(ar) == norm(artist):
                out.append(dict(source=src, title=t, artist=ar, album=al, seconds=dur, preview=prev, art=art, id=id))
    for q in (f'artist:"{artist}" track:"{bare}"', f'{artist} {bare}'):
        d = get('https://api.deezer.com/search', q=q, limit=50).get('data', [])
        add('deezer', [(j['title'], j['artist']['name'], j['album']['title'], j['duration'], j['preview'], j['album'].get('cover_xl'), j['id']) for j in d])
        if out: break
    yield from out
    al = album_of(name, artist)
    if al and any(edition(t['album']) == edition(al) and t['preview'] for t in out): return
    out.clear()
    d = get('https://itunes.apple.com/search', term=f'{bare} {artist}', entity='song', limit=50, country='US').get('results', [])
    time.sleep(2)
    add('itunes', [(j.get('trackName', ''), j.get('artistName', ''), j.get('collectionName', ''), j.get('trackTimeMillis', 0) // 1000,
                    j.get('previewUrl'), j.get('artworkUrl100', '').replace('100x100', '1000x1000'), j.get('trackId')) for j in d])
    yield from out

def save_image(url, path):
    try: im = Image.open(url if isinstance(url, Path) else io.BytesIO(S.get(url, timeout=25).content)).convert('RGB')
    except Exception: return False
    if min(im.size) < 150 or np.asarray(im.resize((32, 32))).std() < 4: return False
    s = min(im.size); x, y = (im.width - s) // 2, (im.height - s) // 2
    im.crop((x, y, x + s, y + s)).resize((800, 800), Image.LANCZOS).save(path, quality=93)
    return True

def cached(kind, k, ext):
    f = A / kind / f'{k}.{ext}'
    return f, f.exists() and f.with_suffix('.json').exists()
def note(f, **info): f.with_suffix('.json').write_text(json.dumps(info, ensure_ascii=False))

def from_library(kind, name, artist, f):
    saved = library.get(kind, name, artist)
    if not saved or not save_image(Path(saved), f): return False
    note(f, source='music.db', artist=artist or name, title=name, album='', note=''); return True

def lastfm_image(album, artist):
    u = images.get((album, artist.lower()))
    return u and re.sub(r'/i/u/[^/]+/', '/i/u/770x0/', u)

def song_cover(name, artist):
    f, ok = cached('cover', key('song', name, artist), 'jpg')
    if ok: return str(f)
    al = album_of(name, artist) or ''
    if from_library('cover', name, artist, f): return str(f)
    found = [t for t in tracks(name, artist) if t['art']]
    good = [t for t in found if edition(t['album']) == edition(al)]
    for t in good[:3]:
        if save_image(t['art'], f):
            note(f, source=t['source'], artist=t['artist'], title=t['title'], album=t['album'], lastfm_album=al, note=''); return str(f)
    u = lastfm_image(al, artist)
    if u and save_image(u, f):
        note(f, source='lastfm', artist=artist, title=name, album=al, lastfm_album=al, note='album image of the scrobble'); return str(f)
    for t in found[:4]:
        if save_image(t['art'], f):
            note(f, source=t['source'], artist=t['artist'], title=t['title'], album=t['album'], lastfm_album=al, note='different album'); return str(f)
    return missing(f, artist, name)

def album_cover(album, artist):
    f, ok = cached('cover', key('album', album, artist), 'jpg')
    if ok: return str(f)
    if from_library('album', album, artist, f): return str(f)
    c = [(j['title'], j['artist']['name'], j['cover_xl'], 'deezer') for j in get('https://api.deezer.com/search/album', q=f'{artist} {album}', limit=30).get('data', [])]
    c = [x for x in c if norm(x[1]) == norm(artist) and edition(x[0]) == edition(album)]
    c.sort(key=lambda x: x[0].casefold() != album.casefold())
    for t, ar, u, src in c[:3]:
        if save_image(u, f): note(f, source=src, artist=ar, title=t, note='' if norm(t) == norm(album) else 'other edition'); return str(f)
    u = lastfm_image(album, artist)
    if u and save_image(u, f): note(f, source='lastfm', artist=artist, title=album, note='album image of the scrobble'); return str(f)
    d = get('https://itunes.apple.com/search', term=f'{album} {artist}', entity='album', limit=25, country='US').get('results', []); time.sleep(2)
    for j in d:
        if norm(j.get('artistName', '')) == norm(artist) and edition(re.sub(r' - (Single|EP)$', '', j['collectionName'])) == edition(album):
            if save_image(j['artworkUrl100'].replace('100x100', '1000x1000'), f):
                note(f, source='itunes', artist=j['artistName'], title=j['collectionName'], note=''); return str(f)
    return missing(f, artist, album)

def portrait(artist):
    f, ok = cached('portrait', key(artist), 'jpg')
    if ok: return str(f)
    if from_library('portrait', artist, None, f): return str(f)
    c = [j for j in get('https://api.deezer.com/search/artist', q=artist, limit=25).get('data', []) if norm(j['name']) == norm(artist)]
    for j in sorted(c, key=lambda j: -j.get('nb_fan', 0))[:3]:
        if '/artist//' not in j['picture_xl'] and save_image(j['picture_xl'], f):
            note(f, source='deezer', artist=j['name'], title=j['name'], note=f"{j.get('nb_fan', 0)} fans"); return str(f)
    return missing(f, artist, artist)

def missing(f, artist, title):
    Image.new('RGB', (800, 800), (120, 120, 120)).save(f)
    note(f, source='', artist='', title='', note='MISSING'); print('MISSING artwork:', title, 'by', artist, flush=True)
    return str(f)

BAD = re.compile(r'\b(live|karaoke|remix|acoustic|instrumental|cover|sped|slowed|demo|tribute)\b', re.I)
def music(name, artist):
    f, ok = cached('music', key(name, artist), 'wav')
    if ok: return str(f)
    al = album_of(name, artist) or ''; quiet = None
    saved = library.get('music', name, artist)
    if saved and not subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(saved), '-ac', '2', '-ar', '44100', str(f)]).returncode:
        pcm = np.frombuffer(f.read_bytes()[44:], '<i2').astype(int)
        if len(pcm) > 44100 * 2 * 20 and abs(pcm[:44100]).max() > 300:
            note(f, source='music.db', artist=artist, title=name, album='', seconds=0, id='', lastfm_album=al, note=''); return str(f)
    def tries():
        c = [t for t in tracks(name, artist) if t['preview'] and not (BAD.search(t['title'] + ' ' + t['album']) and not BAD.search(name + ' ' + al))]
        return sorted(c, key=lambda t: edition(t['album']) != edition(al))
    for t in tries()[:6]:
        try: raw = S.get(t['preview'], timeout=30).content
        except requests.RequestException: continue
        if subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', 'pipe:0', '-ac', '2', '-ar', '44100', str(f)], input=raw).returncode: continue
        pcm = np.frombuffer(f.read_bytes()[44:], '<i2')
        if len(pcm) < 44100 * 2 * 20 or abs(pcm.astype(int)).max() < 1000: f.unlink(); continue
        head = abs(pcm[:44100].astype(int)).max()
        note(f, source=t['source'], artist=t['artist'], title=t['title'], album=t['album'], seconds=t['seconds'], id=t['id'], lastfm_album=al, note='' if head > 300 else 'quiet start')
        if head > 300: return str(f)
        quiet = (f.read_bytes(), f.with_suffix('.json').read_text())
    if quiet:
        f.write_bytes(quiet[0]); f.with_suffix('.json').write_text(quiet[1]); return str(f)
    f.unlink(missing_ok=True); print('MISSING music:', name, 'by', artist, flush=True); return None
