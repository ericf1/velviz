#ifndef VELVIZ_VIEW_H
#define VELVIZ_VIEW_H
#include "raylib.h"
#include "race.h"
#include "xaxis.h"

enum { WIDTH = 1920, HEIGHT = 1080, MAX_TRACKS = 1024, MAX_ALBUM_VERSIONS = 256,
       MAX_MOMENTS = 256, MOMENT_WAIT = FPS / 2, MOMENT_FADE = 12 };
#define DEFAULT_TITLE "Eric in 2026"

typedef struct {
    char albumName[128];
    int frameStart;
    Texture2D image;
    Color baseColor;
} AlbumVersion;

typedef struct {
    Color baseColor;
    char name[256], artist[256];
    float playcount, playcountDiffDaily;
    int placement;
    char firstLead[11];
    Texture2D image, originalImage;
    int versionCount;
    AlbumVersion *versions[MAX_ALBUM_VERSIONS];
    Motion motion;
    float labelAlpha;
    float spread; // 1 when the label has three lines, 0 when it has two
} Track;

typedef struct {
    char category[256], text[256], stat[256];
    char song[256]; // shown only when the bars are artists
    int trackIndex;
    Texture2D image;
} Award;

typedef struct {
    int frame, length;
    char sentence[256]; // **double asterisks** mark the words to stand out
} Moment;

typedef struct {
    int frame;
    char name[256];
} Song;

enum { STORY_LINES = 3 };
typedef struct {
    char lines[STORY_LINES][256];
    int count;
    float width;
    Color color; // the bar of the marked song
} Story;

typedef struct {
    Font title, header, song, artist, count, tick, credit, label, story;
} Fonts;

typedef struct {
    char from[11], date[11];
    float average, total, suggested;
    float tint[3]; // chart background, from the leading bar
    Axis axis;
    Track *visible[MAX_TRACKS];
    int count;
    const char *title;
    const Moment *moments, *moment; // all captions, and the one on screen
    int momentCount, nextMoment;
    int momentEnd;
    float momentAlpha;
    const Song *songs; // the music of an artist chart, in order of frame
    int songCount;
    const char *song; // the one playing now
    int songAge;
    Story story; // the caption on screen, split into lines
} Chart;

Fonts loadFonts(const char *characters);
void unloadFonts(Fonts fonts);
void updateChart(Chart *chart, Track *tracks, int count, int frame);
void updateSong(Chart *chart, int frame);
void updateMoment(Chart *chart, Fonts fonts, int frame);
void drawChart(const Chart *chart, Fonts fonts);
void drawAward(const Award *award, const Track *winner, Fonts fonts, int age, bool last);

#endif
