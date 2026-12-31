// SPDX-License-Identifier: MIT
// Lab only: fragmented interleaved S16_LE to internal renderer words. No I/O.
#ifndef OCTAVE_STREAM_H
#define OCTAVE_STREAM_H
#include "render.h"
struct pcm_stream {
    struct renderer dsp;
    uint8_t tail[20];
    size_t pending;
};
struct pcm_block {
    int32_t words[384][SLOT_COUNT];
    size_t frames;
};
static inline int stream_init(struct pcm_stream *s, unsigned channels)
{
    if (!s) return -1;
    *s = (struct pcm_stream){0};
    return render_init(&s->dsp, channels);
}
/* Disjoint buffers. Supply at most 384 frames' worth of bytes per call.
 * A split frame adopts the settings in effect when it becomes complete.
 * A discontinuity requires reinitialization, not zero-padding. */
static inline int stream_push(struct pcm_stream *s, const uint8_t *src, size_t n,
                              struct pcm_block *out, bool spatial,
                              enum room placement, bool healthy, bool end)
{
    float samples[384*10];
    if (out) memset(out, 0, sizeof(*out));
    if (!s) return -1;
    unsigned ch = s->dsp.channels;
    if (!out || (!src && n) || !healthy || s->dsp.latched ||
        (unsigned)placement > CORNER || (ch != 2 && ch != 6 && ch != 10) ||
        n > 384*ch*2 || s->pending >= ch*2) goto fail;
    size_t count = 0;
    while (n--) {
        s->tail[s->pending++] = *src++;
        if (s->pending != ch*2) continue;
        for (unsigned j=0; j<ch; ++j) {
            int v = s->tail[2*j] | (s->tail[2*j+1] << 8);
            samples[count++] = (v >= 32768 ? v-65536 : v) / 32768.f;
        }
        s->pending = 0;
    }
    if (end && s->pending) goto fail;
    out->frames = count/ch;
    if (count && render(&s->dsp, samples, count, out->words, out->frames,
                        spatial, placement, healthy)) goto fail;
    if (end) *s = (struct pcm_stream){.dsp.latched=true};
    return 0;
fail:
    if (out) memset(out, 0, sizeof(*out));
    *s = (struct pcm_stream){.dsp.latched=true};
    return -1;
}
#endif
