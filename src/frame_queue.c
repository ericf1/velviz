#include "frame_queue.h"

FrameSlot frameQueue[MAX_QUEUE];
vz_mutex queueLock;
vz_cond queueNotEmpty;
vz_cond queueNotFull;
int head = 0;
int tail = 0;
int count = 0;
bool queueRunning = false;

void initFrameQueue() {
    vz_mutex_init(&queueLock);
    vz_cond_init(&queueNotEmpty);
    vz_cond_init(&queueNotFull);

    head = 0;
    tail = 0;
    count = 0;
    queueRunning = true;

    for (int i = 0; i < MAX_QUEUE; ++i) {
        frameQueue[i].valid = false;
    }
}

void stopFrameQueue() {
    vz_mutex_lock(&queueLock);
    queueRunning = false;
    vz_cond_signal(&queueNotEmpty);
    vz_cond_signal(&queueNotFull);
    vz_mutex_unlock(&queueLock);
}

void destroyFrameQueue() {
    // free any frames still in the queue
    for (int i = 0; i < MAX_QUEUE; ++i) {
        if (frameQueue[i].valid) {
            UnloadImage(frameQueue[i].frame);
            frameQueue[i].valid = false;
        }
    }
    vz_mutex_destroy(&queueLock);
}

void enqueueFrame(const Image *frameIn) {
    vz_mutex_lock(&queueLock);

    // Wait WHILE the queue is full, as long as the queue is running
    while (count == MAX_QUEUE && queueRunning) {
        // This will "unlock" the lock and put this thread to sleep.
        // It will re-acquire the lock when it wakes up.
        vz_cond_wait(&queueNotFull, &queueLock);
    }

    // After waking up, check if we're stopping
    if (!queueRunning) {
        vz_mutex_unlock(&queueLock);
        return; // shutting down, ignore
    }

    // --- We REMOVED the old "if (count == MAX_QUEUE)" block ---
    // At this point, we are 100% sure the queue is not full.

    // Move (take ownership of) the Image instead of copying pixel data.
    frameQueue[tail].frame = *frameIn; // shallow struct copy (pointer + metadata)
    frameQueue[tail].valid = true;

    tail = (tail + 1) % MAX_QUEUE;
    count++;

    // Signal the *consumer* thread (in dequeueFrame) that a frame is ready
    vz_cond_signal(&queueNotEmpty);
    vz_mutex_unlock(&queueLock);
}

bool dequeueFrame(Image* outFrame) {
    vz_mutex_lock(&queueLock);

    while (count == 0 && queueRunning) {
        vz_cond_wait(&queueNotEmpty, &queueLock);
    }

    if (count == 0 && !queueRunning) {
        vz_mutex_unlock(&queueLock);
        return false; // no more work, time to exit thread
    }

    *outFrame = frameQueue[head].frame; // transfer ownership
    frameQueue[head].valid = false;

    head = (head + 1) % MAX_QUEUE;
    count--;

    vz_cond_signal(&queueNotFull);
    vz_mutex_unlock(&queueLock);

    return true;
}
