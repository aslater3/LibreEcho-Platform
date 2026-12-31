/* SPDX-License-Identifier: MIT
 * Offline 48 kHz DSP. Inputs: stereo, L R C LFE SL SR, or those six plus
 * TFL TFR TRL TRR. No encoded audio, device output or calibration here. */
#ifndef OCTAVE_RENDER_H
#define OCTAVE_RENDER_H
#include "../transport.h"
#include <math.h>
enum room { OPEN, WALL, CORNER };
struct section { float b0,b1,b2,a1,a2,z1,z2; };
struct renderer {
    struct section band[DRIVERS][4];
    float history[1024], side_lp, envelope[DRIVERS], width, bass;
    float delay[DRIVERS][16];
    unsigned cursor, channels;
    bool latched;
};
static inline struct section crossover(float hz, bool high)
{
    float k = tanf(3.14159265f * hz / SAMPLE_RATE);
    float a = 1.41421356f * k, b = k*k, norm = 1/(1+a+b);
    float gain = (high ? 1 : b)*norm;
    return (struct section){gain, high ? -2*gain : 2*gain, gain,
                            2*(b-1)*norm, (1-a+b)*norm, 0, 0};
}
static inline float apply(struct section *s, float x)
{
    float y = s->b0*x + s->z1;
    s->z1 = s->b1*x - s->a1*y + s->z2;
    s->z2 = s->b2*x - s->a2*y;
    return y;
}
static inline int render_init(struct renderer *r, unsigned channels)
{
    if (!r) return -1;
    *r = (struct renderer){.bass=1,.channels=channels};
    if (channels!=2 && channels!=6 && channels!=10) { r->latched=true; return -1; }
    for (int i=0;i<DRIVERS;i++) {
        float low = i==WOOFER ? 38 : i==TWEETER ? 2400 : 400;
        float high = i==WOOFER ? 400 : 2400;
        r->band[i][0]=r->band[i][1]=crossover(low,true);
        r->band[i][2]=r->band[i][3]=i==TWEETER ?
            (struct section){.b0=1} : crossover(high,false);
    }
    return 0;
}
/* A block either succeeds or is erased. A failed state cannot resume with
 * stale filter or delay history. The fixture cap is NOT a driver rating. */
static inline int render(struct renderer *r, const float *input, size_t count,
                         int32_t (*out)[6], size_t frames, bool spatial,
                         enum room placement, bool healthy)
{
    if (!r || !out || !frames || frames>384) return -1;
    size_t bytes=frames*sizeof(*out);
    memset(out,0,bytes);
    if (r->latched || !healthy || (unsigned)placement>CORNER ||
        (r->channels!=2 && r->channels!=6 && r->channels!=10) ||
        !input || count!=frames*r->channels) goto fail;
    const float trim[]={1,.72f,.51f};
    for (size_t n=0;n<frames;n++,input+=r->channels) {
        for (unsigned j=0;j<r->channels;j++)
            if (!isfinite(input[j]) || fabsf(input[j])>1) goto fail;
        float l=input[0],right=input[1],mid=(l+right)*.5f,side=(l-right)*.5f;
        float center=mid, height=0, sub=mid;
        if (r->channels>=6) {
            center=.65f*input[2]+.35f*mid;
            l+=.5f*input[4]; right+=.5f*input[5];
            sub=.5f*input[3]+.25f*mid+.125f*(input[2]+input[4]+input[5]);
        }
        if (r->channels==10) {
            height=.25f*(input[6]+input[7]+input[8]+input[9]);
            sub+=.125f*height;
        }
        r->width+=.001f*((float)spatial-r->width);
        r->bass+=.0005f*(trim[placement]-r->bass);
        /* Decorrelation uses only the stereo difference, so mono dialogue
         * never creates a synthetic height reflection. Keep native heights. */
        r->side_lp+=.06f*(side-r->side_lp);
        unsigned k=r->cursor;
        r->history[k]=side-r->side_lp;
        float diffuse=.62f*r->history[(k+1024-349)&1023]-.38f*r->history[(k+1024-631)&1023];
        r->cursor=(k+1)&1023;
        float spread=r->width*.18f*(side-r->side_lp);
        float feed[DRIVERS]={sub*r->bass,center,.7f*right+.3f*center-spread,
                            .65f*height+.18f*center+.36f*r->width*diffuse,
                            .7f*l+.3f*center+spread};
        int32_t words[DRIVERS];
        for (int i=0;i<DRIVERS;i++) {
            float y=feed[i];
            for (int j=0;j<4;j++) y=apply(&r->band[i][j],y);
            if (!isfinite(y)) goto fail;
            /* Relative phase compensation at 48 kHz, separate from ambience.
             * Read before write: a full ring is exactly 16 samples. */
            static const unsigned lag[DRIVERS]={
                [TWEETER]=8, [RIGHT_MID]=16, [LEFT_MID]=16
            };
            if (lag[i]) {
                float delayed=r->delay[i][(k+16-lag[i])&15];
                r->delay[i][k&15]=y;
                y=delayed;
                if (!isfinite(y)) goto fail;
            }
            float env=fmaxf(fabsf(y),.99975f*r->envelope[i]);
            r->envelope[i]=env;
            y*=.2f/fmaxf(.2f,env);
            words[i]=(int32_t)lrintf(y*8388607.f);
        }
        if (pack5(out[n],sizeof(*out),words,sizeof(words),4)) goto fail;
    }
    return 0;
fail:
    memset(out,0,bytes); *r=(struct renderer){.latched=true};return -1;
}
#endif
