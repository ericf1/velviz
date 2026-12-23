#include <stdlib.h>
#include <stdio.h>
#include <math.h>

#include "raylib.h"
#include "csvreader.h"
#include "ffmpeg.h"
#include "string.h"
#include "xaxis.h"
#include "video_writer.h"
#include "helper.h"

#include "view.h"

#define DRAWING 0
#define MUSIC 0 // export is silent: the wav is muxed in part "b", no audio device needed
#define MASTER_TIME_DELTA "0.6h" // "0.6h" or "2h" or "4h"
#define AWARDS_ON 1
#define MAX_AWARDS 3
#define MAX_SONGS 4096

// Set by --data and --output. The defaults are relative to the repo root,
// where velviz.py part "a" writes the bundle and part "b" reads output.mp4.
static const char *dataDir = "data", *outputDir = "output";
// On when the bundle has album_versioning.csv: covers and titles change by frame.
static bool albumMode;

static const char *dataFile(const char *name) {
    return TextFormat("%s/%s", dataDir, name);
}

static bool openData(CSVReader *reader, const char *name) {
    if (csv_open(reader, dataFile(name))) return true;
    fprintf(stderr, "Cannot open %s\n", dataFile(name));
    return false;
}

typedef struct {
    int index;
    char name[CSV_MAX_FIELD_LEN];
    float plays, daily;
} Entry;

// Stage a complete timestamp before changing any displayed track. The final
// all-zero timestamp in the export occupies one frame of the soundtrack.
static bool readChartFrame(CSVReader *reader, char fields[][CSV_MAX_FIELD_LEN],
                           int *fieldCount, bool *haveRow, Chart *chart,
                           Track *tracks, int trackCount, int frame) {
    if (*fieldCount < 13) return false;
    char timestamp[CSV_MAX_FIELD_LEN], from[11];
    strcpy(timestamp, fields[0]);
    snprintf(from, sizeof from, "%.10s", fields[12]);
    float suggested = strtof(fields[7], NULL);
    float total = strtof(fields[9], NULL);
    float average = strtof(fields[10], NULL);
    float perDay = !strcmp(MASTER_TIME_DELTA, "4h") ? 6 :
                   !strcmp(MASTER_TIME_DELTA, "2h") ? 12 : 40;
    Entry entries[ROWS] = {0};
    bool populated[ROWS] = {0};
    bool hasPlays = false;
    do {
        if (*fieldCount < 13) return false;
        int rank = atoi(fields[1]);
        if (rank >= 1 && rank <= ROWS) {
            Entry *entry = &entries[rank - 1];
            entry->index = atoi(fields[11]);
            if (entry->index < 0 || entry->index >= trackCount) return false;
            strcpy(entry->name, fields[2]);
            entry->plays = strtof(fields[5], NULL);
            entry->daily = strtof(fields[6], NULL) * perDay;
            hasPlays |= entry->plays > 0;
            populated[rank - 1] = true;
        }
        *haveRow = csv_read_row(reader, fields, fieldCount);
    } while (*haveRow && !strcmp(timestamp, fields[0]));
    if (!hasPlays && frame > 0) return true;

    snprintf(chart->date, sizeof chart->date, "%.10s", timestamp);
    strcpy(chart->from, from);
    chart->suggested = suggested;
    chart->total = total;
    chart->average = average;
    for (int i = 0; i < trackCount; i++) tracks[i].placement = 0;
    for (int i = 0; i < ROWS; i++) {
        if (!populated[i]) continue;
        Entry *entry = &entries[i];
        Track *track = &tracks[entry->index];
        track->placement = i + 1;
        if (i == 0 && hasPlays && !track->firstLead[0])
            strcpy(track->firstLead, chart->date);
        track->playcount = entry->plays;
        track->playcountDiffDaily = entry->daily;
        strcpy(track->name, entry->name);
        if (albumMode) {
            for (int v = track->versionCount - 1; v >= 0; v--) {
                AlbumVersion *version = track->versions[v];
                if (version->frameStart > frame) continue;
                track->image = version->image;
                strcpy(track->name, version->albumName);
                track->baseColor = version->baseColor;
                break;
            }
        }
    }
    updateChart(chart, tracks, trackCount, frame);
    return true;
}

// velviz [--title TEXT] [--data DIR] [--output DIR] [--frames COUNT] [FRAME...]
// --frames stops early, for timing.
// Frame numbers export stills without starting an encoder. Simulation always
// starts at zero so motion matches a full render.
int main(int argc, char **argv) {
    const char *title = DEFAULT_TITLE;
    int firstStill = 1, frameLimit = 0;
    while (firstStill < argc && !strncmp(argv[firstStill], "--", 2)) {
        const char *option = argv[firstStill], *value = argv[firstStill + 1];
        if (value && !strcmp(option, "--title")) title = value;
        else if (value && !strcmp(option, "--data")) dataDir = value;
        else if (value && !strcmp(option, "--output")) outputDir = value;
        else if (value && !strcmp(option, "--frames")) frameLimit = atoi(value);
        else {
            fprintf(stderr, "Usage: velviz [--title TEXT] [--data DIR] [--output DIR] [--frames COUNT] [FRAME...]\n");
            return EXIT_FAILURE;
        }
        firstStill += 2;
    }
    bool stills = firstStill < argc;
    VideoWriter vw;

    if (DRAWING) {
        SetConfigFlags(FLAG_VSYNC_HINT | FLAG_WINDOW_UNDECORATED);
        SetTraceLogLevel(LOG_WARNING);
        SetTargetFPS(FPS);
    } else {
        SetConfigFlags(FLAG_WINDOW_HIDDEN | FLAG_WINDOW_UNDECORATED | FLAG_WINDOW_UNFOCUSED);
        SetTraceLogLevel(LOG_NONE);
        SetTargetFPS(0);
    }

    InitWindow(WIDTH, HEIGHT, "Velocity Visualization Renderer");
    if (!IsWindowReady()) {
        fprintf(stderr, "Cannot open a window. Velviz needs a display.\n");
        return EXIT_FAILURE;
    }
    Music bgMusic;
    bool musicOn = false;
    if (MUSIC) {
        InitAudioDevice();
        if (IsAudioDeviceReady()) {
            bgMusic = LoadMusicStream(dataFile("temp_velviz_audio.wav"));
            PlayMusicStream(bgMusic);
            SetMusicVolume(bgMusic, 0.5f);
            musicOn = true;
        }
    }
    RenderTexture2D screen = LoadRenderTexture(WIDTH, HEIGHT);

    Chart chart = {.title = title};
    initAxis(&chart.axis);

    // init tracks
    Track* tracks = (Track*)RL_CALLOC(MAX_TRACKS, sizeof(Track));
    AlbumVersion* albumVersions = RL_CALLOC(MAX_ALBUM_VERSIONS, sizeof(AlbumVersion));
    int version_counter = 0;

    int counter = 0;
    char path_buffer[512];

    enum { ALL_TEXT_SIZE = 131072 };
    char all_text[ALL_TEXT_SIZE] = {0};
    char *ptr = all_text;
    int remaining = ALL_TEXT_SIZE;
    int chars_written = 0;
    chars_written = snprintf(ptr, remaining, "↑…·♪%s\n", title);
    if (chars_written > 0 && chars_written < remaining) {
        ptr += chars_written;
        remaining -= chars_written;
    }

    for (int ch = 32; ch < 127; ch++) {
        *ptr++ = (char)ch;
        remaining--;
    }
    *ptr = 0;
    CSVReader reader = {0};
    char fields[CSV_MAX_FIELDS][CSV_MAX_FIELD_LEN];
    int field_count;

    if (!openData(&reader, "unique_songs_df.csv")) return EXIT_FAILURE;
    while(csv_read_row(&reader, fields, &field_count)) {
        if (field_count < 8) return EXIT_FAILURE;
        unsigned char r = (unsigned char)strtol(fields[2], NULL, 10);
        unsigned char g = (unsigned char)strtol(fields[3], NULL, 10);
        unsigned char b = (unsigned char)strtol(fields[4], NULL, 10);
        unsigned char a = (unsigned char)strtol(fields[5], NULL, 10);

        if (counter >= MAX_TRACKS) {
            fprintf(stderr, "Too many tracks. The limit is %d.\n", MAX_TRACKS);
            return EXIT_FAILURE;
        }
        tracks[counter].baseColor = (Color){ r, g, b, a };
        if (remaining > 0) {
            chars_written = snprintf(ptr, remaining, "%s %s\n", fields[6], fields[7]);
            if (chars_written > 0 && chars_written < remaining) {
                ptr += chars_written;
                remaining -= chars_written;
            }
        }

        snprintf(tracks[counter].name, sizeof(tracks[counter].name), "%s", fields[6]);
        snprintf(tracks[counter].artist, sizeof(tracks[counter].artist), "%s", fields[7]);

        snprintf(path_buffer, sizeof(path_buffer), "%s/export_images/%d.jpg", dataDir, counter);

        tracks[counter].image = LoadTexture(path_buffer);
        tracks[counter].originalImage = tracks[counter].image;
        GenTextureMipmaps(&tracks[counter].image);
        SetTextureFilter(tracks[counter].image, TEXTURE_FILTER_TRILINEAR);

        counter++;
    }
    csv_close(&reader);

    albumMode = FileExists(dataFile("album_versioning.csv"));
    if (albumMode) {
        // load versions
        if (!openData(&reader, "album_versioning.csv")) return EXIT_FAILURE;

        while(csv_read_row(&reader, fields, &field_count)) {
            if (field_count < 9) return EXIT_FAILURE;
            if (version_counter >= MAX_ALBUM_VERSIONS) {
                // or MAX_ALBUM_VERSIONS_TOTAL if you define one
                TraceLog(LOG_WARNING, "Too many album versions in CSV, skipping");
                break;
            }
            // load in the album version data
            char* albumName = fields[1];
            int trackIndex = (int)strtol(fields[6], NULL, 10);
            if (trackIndex < 0 || trackIndex >= counter) return EXIT_FAILURE;
            int frameStart = (int)strtol(fields[7], NULL, 10);
            char* baseColorText = fields[8];
            Color baseColor = parse_color(baseColorText);
            
            albumVersions[version_counter].frameStart = frameStart;
            snprintf(albumVersions[version_counter].albumName, sizeof(albumVersions[version_counter].albumName), "%s", albumName);
            
            char fullImagePath[512];
            snprintf(fullImagePath, sizeof(fullImagePath), "%s/export_version_images/%d.jpg", dataDir, version_counter);
            albumVersions[version_counter].image = LoadTexture(fullImagePath);

            albumVersions[version_counter].baseColor = baseColor;

            Track *t = &tracks[trackIndex];
            t->versions[t->versionCount] = &albumVersions[version_counter];
            t->versionCount++;
            version_counter++;
        }
        csv_close(&reader);
    }

    // Only an artist chart has this file: the song playing from each frame on.
    static Song songs[MAX_SONGS];
    if (FileExists(dataFile("playing.csv"))) {
        if (!openData(&reader, "playing.csv")) return EXIT_FAILURE;
        while (csv_read_row(&reader, fields, &field_count)) {
            if (field_count < 2 || chart.songCount >= MAX_SONGS) return EXIT_FAILURE;
            Song *song = &songs[chart.songCount++];
            song->frame = atoi(fields[0]);
            snprintf(song->name, sizeof song->name, "%s", fields[1]);
            int n = snprintf(ptr, remaining, "%s\n", song->name);
            if (n > 0 && n < remaining) {
                ptr += n;
                remaining -= n;
            }
        }
        csv_close(&reader);
        chart.songs = songs;
    }

    // init awards
    Award awards[MAX_AWARDS] = {0};
    // get the data from awards_export.csv
    if (!openData(&reader, "awards_export.csv")) return EXIT_FAILURE;
    int award_counter = 0;
    while(csv_read_row(&reader, fields, &field_count)) {
        if (field_count < 5) return EXIT_FAILURE;
        if (award_counter >= MAX_AWARDS) {
            TraceLog(LOG_WARNING, "Too many awards in CSV, skipping");
            break;
        }
        snprintf(awards[award_counter].category, sizeof(awards[award_counter].category), "%s", fields[0]);
        snprintf(awards[award_counter].text, sizeof(awards[award_counter].text), "%s", fields[1]);
        snprintf(awards[award_counter].stat, sizeof(awards[award_counter].stat), "%s", fields[2]);

        if (chart.songs && field_count > 5)
            snprintf(awards[award_counter].song, sizeof awards[award_counter].song, "%s", fields[5]);

        int n = snprintf(ptr, remaining, "%s %s %s %s", fields[0], fields[1], fields[2], awards[award_counter].song);
        if (n > 0 && n < remaining) {
            ptr += n;
            remaining -= n;
        }

        char awardImagePath[512];
        int imageIndex = (int)strtol(fields[4], NULL, 10);
        if (imageIndex < 0 || imageIndex >= counter) return EXIT_FAILURE;
        awards[award_counter].trackIndex = imageIndex;
        snprintf(awardImagePath, sizeof(awardImagePath), "%s/export_images/%d.jpg", dataDir, imageIndex);
        awards[award_counter].image = LoadTexture(awardImagePath);
        SetTextureFilter(awards[award_counter].image, TEXTURE_FILTER_BILINEAR);

        award_counter++;
    }
    csv_close(&reader);

    // Captions are optional. tools/moments.py checks the file before a render.
    static Moment moments[MAX_MOMENTS];
    if (FileExists(dataFile("moments.csv")) && openData(&reader, "moments.csv")) {
        while (chart.momentCount < MAX_MOMENTS && csv_read_row(&reader, fields, &field_count)) {
            if (field_count < 3) continue;
            Moment *moment = &moments[chart.momentCount++];
            moment->frame = atoi(fields[0]);
            moment->length = atoi(fields[1]);
            snprintf(moment->sentence, sizeof moment->sentence, "%s", fields[2]);
            int n = snprintf(ptr, remaining, "%s\n", moment->sentence);
            if (n > 0 && n < remaining) {
                ptr += n;
                remaining -= n;
            }
        }
        csv_close(&reader);
        chart.moments = moments;
    }

    FILE *extra = fopen(dataFile("unique_title_chars.txt"), "rb");
    if (extra) {
        size_t n = fread(ptr, 1, remaining - 1, extra);
        ptr[n] = 0;
        fclose(extra);
    }
    Fonts fonts = loadFonts(all_text);

    if (!openData(&reader, "entire_df.csv")) return EXIT_FAILURE;
    int frames = 0;
    double start = GetTime();
    bool haveRow = csv_read_row(&reader, fields, &field_count);
    if (!haveRow) return EXIT_FAILURE;
    if (!stills) videoWriterInit(&vw, WIDTH, HEIGHT, FPS, TextFormat("%s/", outputDir));
    int result = EXIT_SUCCESS;
    int awardStart = -1;
    while (!WindowShouldClose() && (!frameLimit || frames < frameLimit)) {
        bool chartFrame = haveRow;
        if (chartFrame) {
            if (!readChartFrame(&reader, fields, &field_count, &haveRow,
                                &chart, tracks, counter, frames)) {
                fprintf(stderr, "Invalid chart data at frame %d\n", frames);
                result = EXIT_FAILURE;
                break;
            }
            updateSong(&chart, frames);
            updateMoment(&chart, fonts, frames);
        } else {
            if (awardStart < 0) awardStart = frames;
            // Keep the original encoder's four trailing frames, all on
            // the last award. Each musical cue stays exactly nine seconds.
            if (!AWARDS_ON || !award_counter ||
                frames - awardStart >= award_counter * AWARD_FRAMES + 4) break;
        }
        if (stills) {
            bool requested = false;
            for (int i = firstStill; i < argc; i++) requested |= frames == atoi(argv[i]);
            if (!requested) {
                frames++;
                continue;
            }
        }
        if (musicOn) UpdateMusicStream(bgMusic);
        if (DRAWING) BeginDrawing();
        BeginTextureMode(screen);
        if (chartFrame) {
            drawChart(&chart, fonts);
        } else {
            int elapsed = frames - awardStart;
            int award = elapsed / AWARD_FRAMES;
            if (award >= award_counter) award = award_counter - 1;
            const Award *card = &awards[award];
            drawAward(card, &tracks[card->trackIndex], fonts,
                      elapsed - award * AWARD_FRAMES, award == award_counter - 1);
        }
        EndTextureMode();
        if (DRAWING)  {
            DrawTextureRec(
                screen.texture,
                (Rectangle){0, 0, screen.texture.width, -screen.texture.height},
                (Vector2){0, 0},
                WHITE
            );
            ClearBackground(RAYWHITE);
            DrawFPS(10, 10);
            EndDrawing();
        }
        Image image = LoadImageFromTexture(screen.texture);
        if (stills) {
            ImageFlipVertical(&image);
            ExportImage(image, TextFormat("%s/frame-%05d.png", outputDir, frames));
            UnloadImage(image);
        } else videoWriterPushFrame(&vw, &image);

        if (frames % 144 == 0 && frames > 144) {
            double elapsed = GetTime() - start;
            fprintf(stderr, "Frame %d | elapsed %.3fs | avg FPS %.1f\r",
                    frames, elapsed, frames / elapsed);
            fflush(stderr);
        }
        frames++;
    }

    // print out the final time and fps and frame
    double totalElapsed = GetTime() - start;
    fprintf(stderr, "\nTotal frames %d | Total time %.3fs | Total avg FPS %.1f\n",
            frames, totalElapsed, frames / totalElapsed);

    // unload resources
    for (int i = 0; i < counter; i++) {
        UnloadTexture(tracks[i].originalImage);
    }
    RL_FREE(tracks);
    for (int i = 0; i < version_counter; i++) UnloadTexture(albumVersions[i].image);
    RL_FREE(albumVersions);
    for (int i = 0; i < award_counter; i++) UnloadTexture(awards[i].image);
    unloadFonts(fonts);

    if (musicOn) {
        CloseAudioDevice();
        UnloadMusicStream(bgMusic);
    }

    csv_close(&reader);
    UnloadRenderTexture(screen);
    CloseWindow();
    if (!stills) videoWriterStop(&vw);
    return result;
}
