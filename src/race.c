#include "race.h"
#include <math.h>

float smoothStep(float value) {
    float t = fminf(1, fmaxf(0, value));
    return t * t * (3 - 2 * t);
}

float chartScale(float previous, float suggested, float peak) {
    // The monthly estimate can lag a surge. Keep actual data inside the
    // axis even while easing back down from a previous high.
    float target = fmaxf(1, fmaxf(suggested, peak * 1.04f));
    if (previous <= 0) return target;
    return fmaxf(peak, previous + (target - previous) * 0.075f);
}

void moveRow(Motion *m, int rank, bool opening) {
    if (!rank && !m->rank && !m->exitAge) return;
    if (rank) {
        if (!m->rank && !m->exitAge) {
            // A new top-ten entry should not fly through ten unrelated rows.
            m->row = rank + (opening ? 0.12f : 0.75f);
            m->velocity = 0;
            m->opacity = opening ? 1 : 0;
        }
        m->exitAge = 0;
        m->opacity = fminf(1, m->opacity + 1.0f / 10);
    } else {
        if (++m->exitAge >= EXIT_FRAMES) {
            *m = (Motion){0};
            return;
        }
        m->opacity = fminf(m->opacity, 1 - smoothStep((float)m->exitAge / EXIT_FRAMES));
    }
    m->rank = rank;
    // Exact critically damped spring step in row units. Carry velocity through
    // target changes, including a return before an exit has finished.
    float target = rank ? rank : ROWS + 1;
    const float omega = 0.46f;
    float decay = expf(-omega);
    float offset = m->row - target;
    float change = m->velocity + omega * offset;
    m->row = target + (offset + change) * decay;
    m->velocity = (m->velocity - omega * change) * decay;
    if (fabsf(m->row - target) < 0.001f && fabsf(m->velocity) < 0.001f) {
        m->row = target;
        m->velocity = 0;
    }
}
