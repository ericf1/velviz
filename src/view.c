#include "view.h"
#include "helper.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { LEFT = 28, RIGHT = WIDTH - LEFT, TOP = 84, PITCH = 78,
       BOTTOM = TOP + ROWS * PITCH, ART = PITCH - 3, BAR_WIDTH = 1390,
       STORY_SIZE = 38, STORY_PITCH = 46, STORY_WIDTH = 500, STORY_PAD = 24 };
static const Color ink = {24, 31, 41, 255}, muted = {64, 73, 84, 255};
static const Color blue = {26, 88, 150, 255}, paper = {250, 250, 249, 255};

static Font face(int size, int *codes, int count) {
    Font font = LoadFontEx("resources/NotoSansJP-SemiBold.ttf", size, codes, count);
    SetTextureFilter(font.texture, TEXTURE_FILTER_BILINEAR);
    return font;
}

Fonts loadFonts(const char *characters) {
    int n;
    int *codes = LoadCodepoints(characters, &n);
    int unique = 0;
    for (int i = 0; i < n; i++) {
        int j = 0;
        while (j < unique && codes[j] != codes[i]) j++;
        if (j == unique) codes[unique++] = codes[i];
    }
    Fonts fonts = {
        face(48, codes, unique), face(32, codes, unique), face(26, codes, unique),
        face(21, codes, unique), face(25, codes, unique), face(20, codes, unique),
        face(16, codes, unique), face(29, codes, unique),
        face(STORY_SIZE, codes, unique)
    };
    UnloadCodepoints(codes);
    return fonts;
}

void unloadFonts(Fonts f) {
    UnloadFont(f.title);
    UnloadFont(f.header);
    UnloadFont(f.song);
    UnloadFont(f.artist);
    UnloadFont(f.count);
    UnloadFont(f.tick);
    UnloadFont(f.credit);
    UnloadFont(f.label);
    UnloadFont(f.story);
}

static float priority(const Track *track) {
    const Motion *m = &track->motion;
    if (!m->rank) return -1;
    if (m->rank == 1) return 100;
    return (m->velocity < -0.015f ? ROWS : 0) + ROWS - m->rank;
}

// A pale version of a bar color. It comes from the bar itself, so the two
// cannot disagree the way separately exported colors can.
static float pale(unsigned char channel) {
    return 255 + 0.2f * (channel - 255);
}

static void tintBackground(Chart *c, Color leader, bool snap) {
    float ease = snap ? 1 : 0.08f;
    c->tint[0] += ease * (pale(leader.r) - c->tint[0]);
    c->tint[1] += ease * (pale(leader.g) - c->tint[1]);
    c->tint[2] += ease * (pale(leader.b) - c->tint[2]);
}

void updateChart(Chart *c, Track *tracks, int count, int frame) {
    Track *rows[ROWS] = {0};
    float peak = 0;
    for (int i = 0; i < count; i++) {
        int rank = tracks[i].placement;
        if (rank > 0 && rank <= ROWS) {
            rows[rank - 1] = &tracks[i];
            peak = fmaxf(peak, tracks[i].playcount);
        }
    }
    // The exporter ends with an all-zero sentinel. Hold the last chart
    // instead of briefly animating an empty ranking before the awards.
    if (peak == 0) return;
    if (rows[0]) tintBackground(c, rows[0]->baseColor, frame == 0);
    updateAxis(&c->axis, chartScale(frame ? c->axis.max : 0, c->suggested, peak));

    // Preserve prior order within equal-count groups. Rank one always
    // follows the soundtrack, even on a tie.
    for (int i = 2; i < ROWS; i++) {
        for (int j = i; j > 1; j--) {
            Track *a = rows[j - 1], *b = rows[j];
            if (!a || !b || fabsf(a->playcount - b->playcount) > 0.001f ||
                !b->motion.rank || (a->motion.rank && a->motion.rank < b->motion.rank)) break;
            rows[j - 1] = b;
            rows[j] = a;
        }
    }
    for (int i = 0; i < ROWS; i++) if (rows[i]) rows[i]->placement = i + 1;
    c->count = 0;
    for (int i = 0; i < count; i++) {
        Track *track = &tracks[i];
        moveRow(&track->motion, track->placement, frame == 0);
        // An artist has a middle line, the song, only at #1. Make room for it smoothly.
        float spread = track->artist[0] || track->motion.rank == 1;
        float step = frame && track->motion.opacity ? 1.0f / 12 : 1;
        track->spread += fmaxf(-step, fminf(step, spread - track->spread));
        if (!track->motion.opacity) continue;
        int j = c->count++;
        while (j && priority(c->visible[j - 1]) < priority(track)) {
            c->visible[j] = c->visible[j - 1];
            j--;
        }
        c->visible[j] = track;
    }
    // Resolve text separately from bars. Fade the lower-priority label
    // before glyphs touch, then bring it back as the rows separate.
    for (int i = 0; i < c->count; i++) {
        Track *t = c->visible[i];
        t->labelAlpha = t->motion.opacity;
        for (int j = 0; j < i; j++) {
            Track *front = c->visible[j];
            if (front->motion.opacity < 0.1f) continue;
            float gap = fabsf(front->motion.row - t->motion.row);
            t->labelAlpha *= smoothStep((gap - 0.78f) / 0.21f);
        }
    }
}

static float width(Font font, const char *s) {
    return MeasureTextEx(font, s, font.baseSize, 0).x;
}

static void text(Font font, const char *s, float x, float y, Color color) {
    DrawTextEx(font, s, (Vector2){roundf(x), roundf(y)}, font.baseSize, 0, color);
}

static void centered(Font font, const char *s, float y, Color color) {
    text(font, s, (WIDTH - width(font, s)) / 2, y, color);
}

static void fitted(Font font, const char *s, float x, float y, float limit, Color color) {
    float space = limit - x - 10;
    if (width(font, s) <= space) {
        text(font, s, x, y, color);
        return;
    }
    char shortName[260];
    size_t n = strlen(s);
    memcpy(shortName, s, n + 1);
    // Preserve the song title when the film credit would be cut mid-word.
    char *credit = strstr(shortName, " - From ");
    if (!credit) credit = strstr(shortName, " - from ");
    if (credit && credit != shortName) {
        *credit = 0;
        if (width(font, shortName) <= space) {
            text(font, shortName, x, y, color);
            return;
        }
        n = credit - shortName;
    }
    do {
        do { n--; } while (n && (shortName[n] & 0xc0) == 0x80);
        strcpy(shortName + n, "…");
    } while (n && width(font, shortName) > space);
    text(font, shortName, x, y, color);
}

static void cover(Texture2D image, float x, float y, float size, float alpha) {
    float side = fminf(image.width, image.height);
    Rectangle source = {(image.width - side)/2, (image.height - side)/2, side, side};
    DrawTexturePro(image, source, (Rectangle){x,y,size,size}, (Vector2){0}, 0, Fade(WHITE, alpha));
}

static const char *months[] = {"", "January", "February", "March", "April",
        "May", "June", "July", "August", "September", "October", "November", "December"};

static void header(const Chart *c, Fonts f) {
    int month = atoi(c->date + 5);
    text(f.title, c->title, LEFT, 12, ink);
    float split = LEFT + width(f.title, c->title) + 28;
    DrawLine(split, 25, split, 61, LIGHTGRAY);
    if (month >= 1 && month <= 12) text(f.header, months[month], split + 26, 21, muted);
    char total[32], summary[160];
    formatNumber(c->total, total, sizeof total);
    snprintf(summary, sizeof summary, "%s  to  %s     |     %.2f/day   ·   %s streams",
             c->from, c->date, c->average, total);
    text(f.song, summary, RIGHT - width(f.song, summary), 27, muted);
}

static float barLength(const Chart *c, const Track *t) {
    return roundf(fminf(BAR_WIDTH, BAR_WIDTH / c->axis.max * t->playcount));
}

static float rowTop(const Track *t) {
    return TOP + roundf((t->motion.row - 1) * PITCH) + 1;
}

static void playText(const Track *t, char *plays, size_t size) {
    formatNumber(t->playcount, plays, size);
    if (t->playcountDiffDaily >= 8) strcat(plays, " ↑");
}

// Keep the original title size where enlarging it would cost words.
static Font titleFont(const Track *t, float x, float limit, Fonts f) {
    return width(f.label, t->name) <= limit - x - 10 ? f.label : f.song;
}

// Width of a line without its ** marks.
static float storyWidth(Font font, const char *line) {
    char plain[256];
    size_t n = 0;
    for (const char *p = line; *p && n < sizeof plain - 1; p++) {
        if (p[0] == '*' && p[1] == '*') p++;
        else plain[n++] = *p;
    }
    plain[n] = 0;
    return width(font, plain);
}

// Fill lines up to a width. Returns the number of lines the sentence needs.
static int wrapStory(const char *sentence, Font font, float limit, Story *story) {
    int line = 0;
    char current[256] = "";
    story->width = 0;
    for (const char *word = sentence; *word;) {
        int n = strcspn(word, " ");
        char longer[600];
        snprintf(longer, sizeof longer, "%s%s%.*s", current, *current ? " " : "", n, word);
        if (*current && storyWidth(font, longer) > limit) {
            if (line < STORY_LINES) strcpy(story->lines[line], current);
            line++;
            snprintf(current, sizeof current, "%.*s", n, word);
        } else snprintf(current, sizeof current, "%.255s", longer);
        story->width = fmaxf(story->width, storyWidth(font, current));
        word += n + strspn(word + n, " ");
    }
    if (line < STORY_LINES) strcpy(story->lines[line], current);
    story->count = line + 1;
    return story->count;
}

// Use as few lines as possible, then make them about equally long.
static Story layOutStory(const char *sentence, Font font) {
    Story story, tighter;
    int count = wrapStory(sentence, font, STORY_WIDTH, &story);
    for (float limit = STORY_WIDTH - 10; limit > 100; limit -= 10) {
        if (wrapStory(sentence, font, limit, &tighter) > count || tighter.width > limit) break;
        story = tighter;
    }
    if (story.count > STORY_LINES) story.count = STORY_LINES;
    return story;
}

// The bar of the marked song, or the best bar of a marked artist. A caption
// may use a short form of a long title.
static const Track *storyTrack(const Chart *c, const char *sentence) {
    const char *start = strstr(sentence, "**");
    const char *end = start ? strstr(start + 2, "**") : NULL;
    if (!end) return NULL;
    char name[256];
    snprintf(name, sizeof name, "%.*s", (int)(end - start - 2), start + 2);
    const Track *best = NULL;
    int bestScore = 0;
    for (int i = 0; i < c->count; i++) {
        const Track *t = c->visible[i];
        int match = !strcmp(t->name, name) ? 4 : !strcmp(t->artist, name) ? 3 :
                    strstr(t->name, name) ? 2 : strstr(t->artist, name) ? 1 : 0;
        if (!match) continue;
        int score = match * 100 - (t->placement ? t->placement : 99);
        if (score > bestScore) {
            best = t;
            bestScore = score;
        }
    }
    return best;
}

static float luminance(Color c) {
    return 0.2126f * powf(c.r / 255.0f, 2.2f) + 0.7152f * powf(c.g / 255.0f, 2.2f) +
           0.0722f * powf(c.b / 255.0f, 2.2f);
}

// Darken a pale bar color until large text in it is readable on white.
static Color readable(Color c) {
    while (1.05f / (luminance(c) + 0.05f) < 4.0f) {
        c.r *= 0.96f;
        c.g *= 0.96f;
        c.b *= 0.96f;
    }
    return c;
}

void updateSong(Chart *c, int frame) {
    for (int i = 0; i < c->songCount && c->songs[i].frame <= frame; i++) {
        // The music skips a song shorter than 150 ms, so it gets no tag.
        bool skipped = i + 1 < c->songCount && c->songs[i + 1].frame - c->songs[i].frame < 9;
        c->song = skipped ? NULL : c->songs[i].name;
        c->songAge = frame - c->songs[i].frame;
    }
}

// The song that is playing, on a tag below the name of its artist.
static void drawSong(const Chart *c, const Track *t, Font font, float x, float y, float limit) {
    char line[300];
    snprintf(line, sizeof line, "♪ %s", c->song);
    float alpha = t->labelAlpha * smoothStep((c->songAge + 1) / 12.0f) * smoothStep(2 * t->spread - 1);
    float w = fminf(width(font, line) + 16, limit - x - 10);
    if (w < 40) return;
    DrawRectangleRounded((Rectangle){x, y, w, 24}, 0.35f, 6, Fade(readable(t->baseColor), alpha));
    fitted(font, line, x + 8, y + 1, x + w + 4, Fade(WHITE, alpha)); // fitted() keeps 10 pixels free
}

static Rectangle storyCard(const Story *story) {
    float w = story->width + 2 * STORY_PAD + 8;
    float h = story->count * STORY_PITCH + 2 * STORY_PAD - 12;
    return (Rectangle){RIGHT - 20 - w, BOTTOM - 20 - h, w, h};
}

static void drawStory(const Story *story, Font font, float alpha) {
    Rectangle card = storyCard(story);
    DrawRectangleRec((Rectangle){card.x + 3, card.y + 4, card.width, card.height}, Fade(ink, 0.12f * alpha));
    DrawRectangleRec(card, Fade(WHITE, alpha));
    DrawRectangleRec((Rectangle){card.x, card.y, 8, card.height}, Fade(story->color, alpha));
    Color name = readable(story->color);
    bool strong = false;
    for (int i = 0; i < story->count; i++) {
        float x = card.x + 8 + STORY_PAD, y = card.y + STORY_PAD - 8 + i * STORY_PITCH;
        for (const char *p = story->lines[i]; *p;) {
            const char *mark = strstr(p, "**");
            int n = mark ? (int)(mark - p) : (int)strlen(p);
            char part[256];
            snprintf(part, sizeof part, "%.*s", n, p);
            text(font, part, x, y, Fade(strong ? name : ink, alpha));
            // The bundled font has one weight. A second pass makes it bolder.
            if (strong) text(font, part, x + 1, y, Fade(name, alpha));
            x += width(font, part) + (strong ? 2 : 0);
            p += n;
            if (mark) {
                strong = !strong;
                p += 2;
            }
        }
    }
}

static bool besideCard(Rectangle card, float y) {
    return y + ART >= card.y && y <= card.y + card.height;
}

// While a caption is up, titles next to it end before the card.
static float labelLimit(const Chart *c, float y) {
    if (!c->moment) return RIGHT;
    Rectangle card = storyCard(&c->story);
    return besideCard(card, y) ? card.x - 6 : RIGHT;
}

// Titles beside the card may be shortened, but not below 220 pixels.
static bool storyFits(const Chart *c, const Story *story, Fonts f, float margin) {
    Rectangle card = storyCard(story);
    for (int i = 0; i < c->count; i++) {
        const Track *t = c->visible[i];
        float y = rowTop(t);
        if (!besideCard(card, y)) continue;
        float x = LEFT + barLength(c, t) + ART + 10;
        char plays[48];
        playText(t, plays, sizeof plays);
        float names = fmaxf(width(titleFont(t, x, RIGHT, f), t->name), width(f.artist, t->artist));
        float label = fmaxf(fminf(names, 220), width(f.count, plays));
        if (x + label > card.x - margin) return false;
    }
    return true;
}

// tools/moments.py starts each caption on its event and ends it before the
// event stops being true, so a caption that starts late still ends on time.
void updateMoment(Chart *c, Fonts f, int frame) {
    if (!c->moment && c->nextMoment < c->momentCount) {
        const Moment *next = &c->moments[c->nextMoment];
        if (frame > next->frame + MOMENT_WAIT) {
            fprintf(stderr, "Moment skipped at frame %d: no clear space\n", next->frame);
            c->nextMoment++;
        } else if (frame >= next->frame) {
            c->story = layOutStory(next->sentence, f.story);
            if (!storyFits(c, &c->story, f, 24)) return;
            const Track *subject = storyTrack(c, next->sentence);
            if (!subject) fprintf(stderr, "Moment at frame %d: no bar for its name\n", next->frame);
            c->story.color = subject ? subject->baseColor : blue;
            c->moment = next;
            c->momentEnd = next->frame + next->length;
            c->momentAlpha = 0;
            c->nextMoment++;
        }
    }
    if (!c->moment) return;
    if (frame < c->momentEnd - MOMENT_FADE && !storyFits(c, &c->story, f, 4)) {
        fprintf(stderr, "Moment cut short at frame %d after %d frames\n",
                c->moment->frame, frame - c->moment->frame);
        c->momentEnd = frame + MOMENT_FADE;
    }
    float step = frame < c->momentEnd - MOMENT_FADE ? 1.0f : -1.0f;
    c->momentAlpha = fminf(1, fmaxf(0, c->momentAlpha + step / MOMENT_FADE));
    if (frame >= c->momentEnd) c->moment = NULL;
}

void drawChart(const Chart *c, Fonts f) {
    ClearBackground(paper);
    header(c, f);
    DrawRectangle(LEFT, TOP, RIGHT - LEFT, BOTTOM - TOP,
                  (Color){roundf(c->tint[0]), roundf(c->tint[1]), roundf(c->tint[2]), 255});
    for (int i = 1; i < ROWS; i++)
        DrawLine(LEFT, TOP + i * PITCH, RIGHT, TOP + i * PITCH, Fade(ink, 0.06f));
    DrawLine(LEFT, BOTTOM, RIGHT, BOTTOM, Fade(ink, 0.5f));
    float scale = BAR_WIDTH / c->axis.max;
    for (int i = 0; i < c->axis.tickCount; i++) {
        float value = c->axis.tickValues[i];
        int x = LEFT + roundf(value * scale);
        if (x > RIGHT - 24) break;
        DrawLine(x, BOTTOM, x, BOTTOM + 6, muted);
        char tick[32];
        formatNumber(value, tick, sizeof tick);
        text(f.tick, tick, x - width(f.tick, tick)/2, BOTTOM + 9, muted);
    }
    text(f.credit, "Built by Eric Fang", RIGHT - width(f.credit, "Built by Eric Fang"), 1048, muted);

    BeginScissorMode(LEFT, TOP, RIGHT - LEFT, BOTTOM - TOP);
    for (int i = c->count - 1; i >= 0; i--) {
        const Track *t = c->visible[i];
        float y = rowTop(t);
        float length = barLength(c, t);
        float alpha = t->motion.opacity;
        DrawRectangle(LEFT, y, length, ART, Fade(t->baseColor, alpha));
        cover(t->image, LEFT + length, y, ART, alpha);
        if (t->labelAlpha <= 0) continue;
        float x = LEFT + length + ART + 10;
        char plays[48];
        playText(t, plays, sizeof plays);
        float limit = labelLimit(c, y);
        float spread = smoothStep(t->spread);
        fitted(titleFont(t, x, limit, f), t->name, x, y + 9 - 11 * spread, limit, Fade(ink, t->labelAlpha));
        if (c->song && t->motion.rank == 1) drawSong(c, t, f.artist, x, y + 27, limit);
        else fitted(f.artist, t->artist, x, y + 27, limit, Fade(muted, t->labelAlpha));
        text(f.count, plays, x, y + 38 + 10 * spread, Fade(blue, t->labelAlpha));
    }
    EndScissorMode();
    if (c->moment) drawStory(&c->story, f.story, smoothStep(c->momentAlpha));
}

void drawAward(const Award *a, const Track *winner, Fonts f, int age, bool last) {
    float out = last ? 1 : smoothStep((AWARD_FRAMES - age) / 24.0f);
    const char *firstLead = winner->firstLead;
    ClearBackground(ColorLerp(paper, ColorLerp(WHITE, winner->baseColor, 0.2f), out * smoothStep(age / 24.0f)));
    // These legacy labels describe the creator's seven-day, Top 10 export.
    const char *heading = a->category;
    bool longevity = !strcmp(heading, "Most Days Active");
    if (longevity) heading = "Most Days in the Top 10";
    else if (!strcmp(heading, "Highest Streams Achieved")) heading = "Most Streams in a Week";
    else if (!strcmp(heading, "Highest Cumulative Streams")) heading = "Most Streams While in the Top 10";
    centered(f.title, heading, 75, Fade(ink, out * smoothStep(age / 24.0f)));
    float art = smoothStep((age - 16) / 48.0f);
    cover(a->image, (WIDTH - 600)/2, 190 + roundf(10 * (1 - art)), 600, out * art);
    centered(f.header, a->text, 830, Fade(ink, out * smoothStep((age - 62) / 30.0f)));
    char *suffix;
    long value = strtol(a->stat, &suffix, 10);
    char stat[300];
    float progress = smoothStep((age - 96) / 60.0f);
    int year, month, day;
    long shown = lround(value * progress);
    if (!strcmp(a->category, "Highest Cumulative Streams") && !strcmp(suffix, " streams"))
        snprintf(stat, sizeof stat, "%ld estimated streams", shown);
    else if (sscanf(suffix, " streams at %d-%d-%d", &year, &month, &day) == 3 &&
        month >= 1 && month <= 12)
        snprintf(stat, sizeof stat, "%ld streams   ·   %s %d, %d", shown, months[month], day, year);
    else if (suffix != a->stat && *suffix == ' ' && progress < 1)
        snprintf(stat, sizeof stat, "%ld%s", shown, suffix);
    else snprintf(stat, sizeof stat, "%s", a->stat);
    centered(f.title, stat, 892, Fade(blue, out * smoothStep((age - 96) / 20.0f)));
    if (longevity && sscanf(firstLead, "%d-%d-%d", &year, &month, &day) == 3 &&
        month >= 1 && month <= 12) {
        char memory[100];
        snprintf(memory, sizeof memory, "First reached #1 this year on %s %d", months[month], day);
        centered(f.song, memory, 973, Fade(muted, out * smoothStep((age - 165) / 36.0f)));
    }
    if (a->song[0]) {
        char line[300];
        snprintf(line, sizeof line, "♪ %s", a->song);
        float x = fmaxf(LEFT, (WIDTH - width(f.song, line)) / 2);
        fitted(f.song, line, x, 1020, RIGHT, Fade(readable(winner->baseColor), out * smoothStep((age - 62) / 30.0f)));
    }
}
