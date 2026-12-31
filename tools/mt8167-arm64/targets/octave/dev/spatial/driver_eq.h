// SPDX-License-Identifier: MIT
// 48 kHz driver EQ only. Never stack on the approximate LR4 renderer.
#ifndef OCTAVE_DRIVER_EQ_H
#define OCTAVE_DRIVER_EQ_H
#include "../transport.h"
#include <math.h>
struct driver_eq {
    double sections[DRIVERS][16][5];
    double mem[DRIVERS][16][2];
    double history[DRIVERS][16];
    unsigned delay[DRIVERS], cursor;
    bool ready;
};
static inline int driver_eq_init(struct driver_eq *d, const double packed[DRIVERS][80],
                                 const unsigned delay[DRIVERS])
{
    if (!d) return -1;
    memset(d,0,sizeof(*d));
    if (!packed || !delay) return -1;
    for(unsigned ch=0;ch<DRIVERS;ch++) {
        if(delay[ch]>16) return -1;
        d->delay[ch]=delay[ch];
        for(unsigned j=0;j<16;j++) {
            double *c=d->sections[ch][j];
            for(unsigned k=0;k<5;k++) {
                c[k]=packed[ch][20*(j/4)+j%4+4*k];
                if(!isfinite(c[k])) return -1;
            }
            if(fabs(c[1])>=1 || fabs(c[0])>=1+c[1]) return -1;
        }
    }
    d->ready=true;
    return 0;
}
/* Disjoint buffers. Preserve headroom for subsequent protection stages. */
static inline int driver_eq_run(struct driver_eq *d, const double (*src)[DRIVERS],
                                double (*dst)[DRIVERS], size_t frames)
{
    if (!dst || !frames || frames>384) return -1;
    memset(dst,0,frames*sizeof(*dst));
    if (!d || !d->ready || !src) goto fault;
    for(size_t i=0;i<frames;i++) {
        for(unsigned ch=0;ch<DRIVERS;ch++) {
            double x=src[i][ch];
            if(!isfinite(x)) goto fault;
            for(unsigned j=0;j<16;j++) {
                double *c=d->sections[ch][j], *z=d->mem[ch][j];
                double y=c[2]*x+z[0];
                z[0]=c[3]*x-c[0]*y+z[1];
                z[1]=c[4]*x-c[1]*y;
                if(!isfinite(y)||!isfinite(z[0])||!isfinite(z[1])) goto fault;
                x=y;
            }
            unsigned lag=d->delay[ch];
            dst[i][ch]=lag ? d->history[ch][(d->cursor+16-lag)&15] : x;
            d->history[ch][d->cursor]=x;
        }
        d->cursor=(d->cursor+1)&15;
    }
    return 0;
fault:
    if(d) memset(d,0,sizeof(*d));
    memset(dst,0,frames*sizeof(*dst));
    return -1;
}
#endif
