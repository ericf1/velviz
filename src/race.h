#ifndef VELVIZ_RACE_H
#define VELVIZ_RACE_H

#include <stdbool.h>

enum { ROWS = 12, FPS = 60, EXIT_FRAMES = 14, AWARD_FRAMES = 9 * FPS };
typedef struct {
    float row, velocity, opacity;
    int rank, exitAge;
} Motion;

float smoothStep(float value);
float chartScale(float previous, float suggested, float peak);
void moveRow(Motion *motion, int rank, bool opening);

#endif
