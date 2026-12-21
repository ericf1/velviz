#ifndef FRAME_QUEUE_H
#define FRAME_QUEUE_H

#include "raylib.h"
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#define NOGDI
#define NODRAWTEXT
#define NOUSER
#include <windows.h>
#else
#include <pthread.h>
#endif
#include <stdbool.h>

#define MAX_QUEUE 4

// Thin portable sync layer: Windows critical sections / condition variables
// on Windows, pthread mutexes / condvars everywhere else. Semantics match.
#ifdef _WIN32
typedef CRITICAL_SECTION vz_mutex;
typedef CONDITION_VARIABLE vz_cond;
static inline void vz_mutex_init(vz_mutex *m) { InitializeCriticalSection(m); }
static inline void vz_mutex_destroy(vz_mutex *m) { DeleteCriticalSection(m); }
static inline void vz_mutex_lock(vz_mutex *m) { EnterCriticalSection(m); }
static inline void vz_mutex_unlock(vz_mutex *m) { LeaveCriticalSection(m); }
static inline void vz_cond_init(vz_cond *c) { InitializeConditionVariable(c); }
static inline void vz_cond_wait(vz_cond *c, vz_mutex *m) { SleepConditionVariableCS(c, m, INFINITE); }
static inline void vz_cond_signal(vz_cond *c) { WakeConditionVariable(c); }
#else
typedef pthread_mutex_t vz_mutex;
typedef pthread_cond_t vz_cond;
static inline void vz_mutex_init(vz_mutex *m) { pthread_mutex_init(m, NULL); }
static inline void vz_mutex_destroy(vz_mutex *m) { pthread_mutex_destroy(m); }
static inline void vz_mutex_lock(vz_mutex *m) { pthread_mutex_lock(m); }
static inline void vz_mutex_unlock(vz_mutex *m) { pthread_mutex_unlock(m); }
static inline void vz_cond_init(vz_cond *c) { pthread_cond_init(c, NULL); }
static inline void vz_cond_wait(vz_cond *c, vz_mutex *m) { pthread_cond_wait(c, m); }
static inline void vz_cond_signal(vz_cond *c) { pthread_cond_broadcast(c); }
#endif

typedef struct {
    Image frame;
    bool valid;
} FrameSlot;

extern FrameSlot frameQueue[MAX_QUEUE];
extern vz_mutex queueLock;
extern vz_cond queueNotEmpty;
extern vz_cond queueNotFull;
extern int head;
extern int tail;
extern int count;
extern bool queueRunning;

// Queue lifecycle
void initFrameQueue(void);
void stopFrameQueue(void);
void destroyFrameQueue(void);

// Producer (main/render thread)
void enqueueFrame(const Image *frame);

// Consumer (encoder thread)
bool dequeueFrame(Image *outFrame);

#endif // FRAME_QUEUE_H