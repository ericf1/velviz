// Exercise the renderer's actual ranking and motion code without opening a window.
#include "view.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

static void checkMotion(void) {
    Motion m = {0};
    for (int i = 0; i < 30; i++) moveRow(&m, 12, i == 0);
    assert(m.row == 12 && m.opacity == 1);
    for (int i = 0; i < 30; i++) {
        float last = m.row;
        moveRow(&m, 1, false);
        assert(m.row <= last && m.row >= 1);
    }
    assert(m.row == 1);
    for (int i = 0; i < 5; i++) moveRow(&m, 0, false);
    assert(m.opacity > 0 && m.opacity < 1);
    float fading = m.opacity;
    moveRow(&m, 9, false);
    assert(m.opacity > fading && !m.exitAge);
    for (int i = 0; i < EXIT_FRAMES; i++) moveRow(&m, 0, false);
    assert(!m.opacity && !m.exitAge);
}

static void checkChart(void) {
    Track tracks[ROWS] = {0};
    Chart c = {.suggested = 27};
    for (int i = 0; i < ROWS; i++) {
        tracks[i].placement = i + 1;
        tracks[i].playcount = i ? 20 : 41;
        strcpy(tracks[i].artist, "Artist");
    }
    for (int i = 0; i < 30; i++) updateChart(&c, tracks, ROWS, i);
    assert(c.axis.max >= 41);
    tracks[1].placement = 3;
    tracks[2].placement = 2;
    updateChart(&c, tracks, ROWS, 30);
    assert(tracks[1].motion.rank == 2 && tracks[2].motion.rank == 3);

    tracks[0].placement = 2;
    tracks[1].placement = 1;
    strcpy(tracks[1].artist, "Another artist");
    bool crossed = false;
    for (int i = 31; i < 61; i++) {
        updateChart(&c, tracks, ROWS, i);
        assert(c.visible[0] == &tracks[1]);
        if (fabsf(tracks[0].motion.row - tracks[1].motion.row) < 0.7f) {
            assert(tracks[0].labelAlpha == 0 && tracks[1].labelAlpha == 1);
            crossed = true;
        }
    }
    assert(crossed);
    assert(tracks[0].labelAlpha == 1);
    float previous = c.axis.max;
    for (int i = 0; i < ROWS; i++) tracks[i].playcount = 0;
    updateChart(&c, tracks, ROWS, 61);
    assert(c.axis.max == previous && c.count == ROWS);
}

// The background is a pale version of the leading bar, and gray stays gray.
static void checkBackground(void) {
    Track tracks[2] = {{.baseColor = {93, 93, 93, 255}, .placement = 1, .playcount = 9},
                       {.baseColor = {40, 90, 170, 255}, .placement = 2, .playcount = 8}};
    Chart c = {.suggested = 27};
    updateChart(&c, tracks, 2, 0);
    assert(c.tint[0] == c.tint[1] && c.tint[1] == c.tint[2] && c.tint[0] < 255);
    tracks[0].placement = 2;
    tracks[1].placement = 1;
    float before = c.tint[0];
    updateChart(&c, tracks, 2, 1);
    assert(fabsf(c.tint[0] - before) < 3);
    for (int i = 2; i < 120; i++) updateChart(&c, tracks, 2, i);
    assert(fabsf(c.tint[0] - 212) < 1 && fabsf(c.tint[2] - 238) < 1);
}

int main(void) {
    checkMotion();
    checkChart();
    checkBackground();
    puts("Chart checks passed");
}
