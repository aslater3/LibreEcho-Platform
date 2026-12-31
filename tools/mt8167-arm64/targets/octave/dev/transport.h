/* SPDX-License-Identifier: MIT
 * OCTAVE: interleaved driver words, NOT a content-channel map. */
#ifndef OCTAVE_TRANSPORT_H
#define OCTAVE_TRANSPORT_H
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <stdbool.h>
enum driver { WOOFER, TWEETER, RIGHT_MID, TOP_MID, LEFT_MID, DRIVERS };
enum { SLOT_COUNT = 6, SAMPLE_RATE = 48000 };
struct guard {
    bool fresh, amp_off, muted, pdn, fault, overtemp;
    unsigned dac_mute;
};
struct transport { bool tripped; };
/* Lossless LE words. Distinct buffers only. No scaling or DAC alignment assumed. */
static inline int pack5(void *out, size_t capacity, const void *in,
                        size_t bytes, size_t width)
{
    if ((width != 2 && width != 4) || !in || !out || !bytes || bytes % (DRIVERS * width))
        return -1;
    size_t n = bytes / (DRIVERS * width);
    if (n > capacity / (SLOT_COUNT * width)) return -1;
    size_t len = n * SLOT_COUNT * width;
    uintptr_t a = (uintptr_t)in, b = (uintptr_t)out;
    if (a <= b ? b - a < bytes : a - b < len) return -1;
    for (size_t i = 0; i < n; ++i) {
        unsigned char *dst = (unsigned char *)out + i * SLOT_COUNT * width;
        memcpy(dst, (const unsigned char *)in + i * DRIVERS * width, DRIVERS * width);
        memset(dst + DRIVERS * width, 0, width);
    }
    return 0;
}
/* Only silence is admissible. A single bad sample or guard permanently trips
 * the session. No unmute primitive or fallback to a previous good period. */
static inline int silent_period(struct transport *t, const struct guard *g,
                                void *out, size_t capacity, const void *in,
                                size_t bytes, size_t width)
{
    if (!t) return -1;
    if (t->tripped || !g || !g->fresh || !g->amp_off || !g->muted || !g->pdn ||
        g->dac_mute != 63 || g->fault || g->overtemp || !out || !in ||
        (width != 2 && width != 4) || (bytes != 256*DRIVERS*width && bytes != 384*DRIVERS*width) ||
        capacity != bytes / DRIVERS * SLOT_COUNT) goto bad;
    for (size_t i = 0; i < bytes; i++) if (((const unsigned char *)in)[i]) goto bad;
    if (!pack5(out, capacity, in, bytes, width)) return 0;
bad:
    if (out && capacity) memset(out, 0, capacity);
    t->tripped = true;
    return -1;
}
#endif
