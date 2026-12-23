"""Run the producer's velviz.py for one version: export.py songs|artists|albums START END ROLLING_CSV

Called by run.py. A copy of velviz.py with changed settings is saved in the run's folder. The producer's
own files, database and caches are not touched. Artwork, albums and previews come from assets.py.
Rankings, interpolation and awards are the producer's."""
import datetime as dt
import builtins, os, re, sys, types
from pathlib import Path
from unittest.mock import MagicMock
W = Path(os.environ['VELVIZ_RUN'])
P = Path('/home/human/song-timeline-visualization/generate_mp4')
version, START, END, ROLLING = sys.argv[1:]; mode = version[:-1]
sys.path[:0] = [str(P), str(Path(__file__).resolve().parent)]
work = W / version / 'work'; work.mkdir(parents=True, exist_ok=True); os.chdir(work)
os.environ['VELVIZ_ROOT'] = str(W / version)
import warnings; warnings.filterwarnings('ignore')
sys.modules['db_scripts'] = MagicMock()          # never opens music.db
import pandas as pd
import assets, playing, main, fetch_images as fi, generate_audio as ga
D = W / version / 'data'

def write_music(leaders, awards, frames):
    files = {}
    for n, a in list(dict.fromkeys(list(zip(awards.audio_name, awards.audio_artist)) + list(zip(leaders.name, leaders.artist)))):
        files[n, a] = assets.music(n, a)
    ga.db_search_song_audio = lambda n, a: files[n.rstrip('\u200b'), a]
    if mode == 'artist': leaders = leaders.assign(name=playing.distinct(zip(leaders.artist, leaders.name)))
    t = pd.DatetimeIndex(leaders.time)
    ga.make_playlist_mp3([], t, length_of_video_seconds=frames / 60, audio_save_name=str(D / 'temp_velviz_audio.wav'),
                         entire_df=leaders.assign(placement=1), award_df=awards)

main.SpotifyClientCredentials = lambda **k: None
main.spotipy = types.SimpleNamespace(Spotify=lambda **k: None)
main.db_input = lambda *a, **k: None
fi.db_search_song_image = lambda n, a, sp=None, **k: assets.song_cover(n, a)
fi.db_search_artist_image = assets.portrait
fi.download_to_local = lambda url, *a: assets.album_cover(*url.split('___'))
def mapping(df, artists, sp):
    out, lost = {}, 0
    for sid, n, a in df[['song_id', 'name', 'artist']].drop_duplicates().itertuples(index=False):
        al = assets.album_of(n, a)
        if al is None: lost += 1; al = n
        out[sid] = dict(album_name=al, image_url=f'{al}___{a}', db_album_id=0)
    print('songs without a Last.fm album:', lost, 'of', len(out)); return out
main.song_to_album_mapping = mapping

def award_music(awards):
    """Play the artist's most played song of the year. The producer takes the first one that charted.
    The best week keeps the top song of that week."""
    with open(Path(ROLLING).with_name('scrobbles.csv'), encoding='utf-8') as f:
        plays = pd.read_csv(f, keep_default_na=False)
    plays = plays[plays.uts >= pd.Timestamp(START, tz='UTC').timestamp()]
    songs = {a: playing.Counter(plays.track[plays.artist.str.strip().str.lower() == a.lower()].str.strip())
             for a in awards.audio_artist.unique()}
    for a, n in zip(awards.audio_artist, awards.audio_name):
        songs[a] = songs[a] or playing.Counter([n])      # only plays from before the start date
    best_week = awards.category == 'Highest Streams Achieved'
    awards['audio_name'] = playing.award_songs(
        list(zip(awards.audio_artist, awards.audio_name.where(best_week, None))), songs)
    awards.to_csv(D / 'awards_export.csv', index=False)

def finish(env):
    df = env['entire_df'].copy()
    entity = {'song': 'song_id', 'artist': 'artist', 'album': 'album_id'}[mode]
    df['entity'] = df[entity]; entity = 'entity'
    top = df[df.placement == 1].sort_values('time')[['time', 'name', 'artist', entity]].copy()
    assert top.time.is_unique
    run = (top[entity] != top[entity].shift()).cumsum()
    awards = env['awards_export_df']
    if mode == 'artist':                     # the music follows the artist's top song
        top['name'] = [song for _, names in top.groupby(run).name for song in playing.follow(names)]
        playing.write(D / 'playing.csv', zip(top.artist, top.name))
        award_music(awards)
    else:                                    # one cue per time at #1
        for c in ('name', 'artist'): top[c] = top.groupby(run)[c].transform('first')
    top[['time', 'name', 'artist']].to_csv('leaders.csv', index=False)
    if mode != 'song':                       # the bar is the artist or album, not its top song
        e = pd.read_csv(D / 'entire_df.csv', keep_default_na=False)
        u = pd.read_csv(D / 'unique_songs_df.csv', keep_default_na=False)
        if mode == 'artist':
            e['name'] = e.song_id = e.artist; e['artist'] = ''
            u['name'] = u.artist; u['artist'] = ''
        else: e['name'] = e.album_name; e['song_id'] = e.album_id
        e.to_csv(D / 'entire_df.csv', index=False); u.to_csv(D / 'unique_songs_df.csv', index=False)
    write_music(top, awards, len(top))

code = (P / 'velviz.py').read_text()
def change(old, new):
    global code
    assert code.count(old) == 1, old; code = code.replace(old, new)
change('mode = "song"\n', f'mode = "{mode}"\n')
def setting(name, value):
    global code
    code, n = re.subn(rf'^{name} = .*$', lambda _: f'{name} = {value!r}', code, flags=re.M)
    assert n == 1, name
setting('csv_file_name', ROLLING)
setting('from_date', START)
setting('to_date', str(dt.date.fromisoformat(END) + dt.timedelta(1)))   # the window that ends with END
i, j = code.index('    versioning_df = pd.read_csv'), code.index('else:\n    song_to_index')
code = code[:i] + '    # album versions are left out: they need Spotify release data\n' + code[j:]
code = code[:code.index('make_playlist_mp3(smooth_dataframes')] + 'finish(globals())\n'
copy = W / version / f'velviz_{version}.py'; copy.write_text(code)
builtins.input = lambda *a: 'a'
exec(compile(code, str(copy), 'exec'), {'__name__': '__main__', 'finish': finish})
