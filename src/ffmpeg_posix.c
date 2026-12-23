// POSIX counterpart of ffmpeg_windows.c (same tsoding pipe-into-ffmpeg pattern,
// popen instead of CreateProcess). Windows keeps ffmpeg_windows.c untouched.
#ifndef _WIN32
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include "ffmpeg.h"

struct FFMPEG {
    FILE *pipe;
};

FFMPEG *ffmpeg_start_rendering(size_t width, size_t height, size_t fps, const char *path)
{
    char cmd_buffer[1024*2];
    // The Windows build keeps the h264_amf line for the AMD card; AMF does not
    // exist here, so the POSIX build encodes with libx264 at comparable settings.
    //
    // Quality notes (charts: flat fills, 1px grid lines, 14-18px text, album art,
    // constant small motion at 60fps). The old line (-preset veryfast -crf 18
    // -maxrate 15M) averaged ~3.7 Mbps and was visibly soft in motion, because
    // CRF 18 at veryfast throws away exactly the high-frequency detail that text
    // and thin lines live in.
    //
    // Mirrors the AMF spec (vbr_peak, b:v 12M, maxrate 15M, bf 3, refs 2) with
    // libx264's equivalent rate control:
    //  -b:v 12M -maxrate 15M -bufsize 24M  target/peak/buffer, same numbers as
    //      the Windows line, so both platforms land in the same quality tier.
    //      Average-bitrate targeting (rather than CRF) matters here: this content
    //      is so compressible that CRF happily stops at a low QP and yields a
    //      soft-looking ~4-5 Mbps file. ABR keeps spending bits until the picture
    //      is essentially transparent instead of stopping early.
    //  -preset slow  ~10-20% better RD decisions than veryfast at the same rate,
    //      mostly on the text/line edges; still only ~5 min for 15,786 frames.
    //  -bf 3 -refs 2  unchanged, matching the Windows line (B-frames are cheap
    //      wins for this kind of content).
    snprintf(
        cmd_buffer,
        sizeof(cmd_buffer),
        "ffmpeg "
        "-hide_banner -loglevel error "
        "-y "
        "-f rawvideo -pix_fmt rgba "
        "-s %zux%zu -r %zu "
        "-i - "
        "-c:v libx264 -preset slow -b:v 12M -maxrate 15M -bufsize 24M "
        "-bf 3 -refs 2 "
        "-pix_fmt yuv420p -an \"%soutput.mp4\"",
        width, height, fps, path
    );

    FILE *pipe = popen(cmd_buffer, "w");
    if (pipe == NULL) {
        fprintf(stderr, "ERROR: Could not start ffmpeg: %s\n", strerror(errno));
        return NULL;
    }

    FFMPEG *ffmpeg = malloc(sizeof(FFMPEG));
    assert(ffmpeg != NULL && "Buy MORE RAM lol!!");
    ffmpeg->pipe = pipe;
    return ffmpeg;
}

void ffmpeg_send_frame(FFMPEG *ffmpeg, void *data, size_t width, size_t height)
{
    size_t frame_bytes = width * height * sizeof(uint32_t);
    fwrite(data, 1, frame_bytes, ffmpeg->pipe);
}

void ffmpeg_send_frame_flipped(FFMPEG *ffmpeg, void *data, size_t width, size_t height)
{
    size_t bytes_per_row = width * sizeof(uint32_t);        // 4 bytes per pixel
    size_t frame_bytes   = bytes_per_row * height;

    // allocate a temp buffer for the flipped frame
    static uint8_t *flipbuf = NULL;
    static size_t flipbuf_size = 0;

    if (flipbuf_size < frame_bytes) {
        // grow once if needed
        free(flipbuf);
        flipbuf = (uint8_t *)malloc(frame_bytes);
        flipbuf_size = frame_bytes;
    }

    // source pixels as 32-bit RGBA
    uint8_t *src = (uint8_t *)data;

    // flip into flipbuf: last row -> first row, etc.
    for (size_t y = 0; y < height; y++) {
        size_t src_row = (height - 1 - y);            // original row index
        memcpy(
            flipbuf + y * bytes_per_row,              // dest row y
            src + src_row * bytes_per_row,            // src row from bottom
            bytes_per_row
        );
    }

    // single write of the whole frame
    fwrite(flipbuf, 1, frame_bytes, ffmpeg->pipe);
}

void ffmpeg_end_rendering(FFMPEG *ffmpeg)
{
    fflush(ffmpeg->pipe);

    int status = pclose(ffmpeg->pipe);
    if (status == -1) {
        fprintf(stderr, "ERROR: could not wait on ffmpeg: %s\n", strerror(errno));
        return;
    }
    if (!WIFEXITED(status) || WEXITSTATUS(status) != 0) {
        fprintf(stderr, "ERROR: ffmpeg exited with status %d\n", status);
        return;
    }
}
#endif // !_WIN32
