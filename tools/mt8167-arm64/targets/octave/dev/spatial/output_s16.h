// SPDX-License-Identifier: MIT
// Disjoint software buffers only. Not a DMA sink or amplifier safety gate.
#ifndef OCTAVE_OUTPUT_S16_H
#define OCTAVE_OUTPUT_S16_H
#include "stream.h"
struct octave_s16 {
    uint8_t bytes[384][SLOT_COUNT * 2];
    size_t frames;
};
static inline int octave_s16_encode(const struct pcm_block *in, struct octave_s16 *out)
{
    if (!out) return -1;
    memset(out, 0, sizeof(*out));
    if (!in || in->frames > 384) return -1;
    for (size_t i = 0; i < in->frames; ++i) {
        if (in->words[i][DRIVERS]) goto invalid;
        for (unsigned j = 0; j < DRIVERS; ++j) {
            int32_t v = in->words[i][j];
            if (v < -8388608 || v > 8388607) goto invalid;
            int32_t rounded = (v + (v < 0 ? -128 : 128)) / 256;
            if (rounded > INT16_MAX) rounded = INT16_MAX;
            out->bytes[i][2*j] = (uint8_t)rounded;
            out->bytes[i][2*j+1] = (uint16_t)rounded >> 8;
        }
    }
    out->frames = in->frames;
    return 0;
invalid:
    memset(out, 0, sizeof(*out));
    return -1;
}
#endif
