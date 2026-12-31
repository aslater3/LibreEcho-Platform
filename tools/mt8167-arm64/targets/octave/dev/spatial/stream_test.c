// SPDX-License-Identifier: MIT
#include <assert.h>
#include <stdio.h>
#include "output_s16.h"
static void output_edges(void)
{
    struct pcm_block block = {.words={{-8388608,8388607,-128,128,127,0}},.frames=2};
    struct octave_s16 out;
    const unsigned char want[12]={0,128,255,127,255,255,1,0,0,0,0,0};
    assert(!octave_s16_encode(&block,&out) && out.frames==2);
    assert(!memcmp(out.bytes,want,12));
    for (unsigned i=0;i<3;i++) {
        block.words[1][5]=i==0;
        block.words[1][4]=i==1 ? -8388609 : i==2 ? 8388608 : 0;
        assert(octave_s16_encode(&block,&out)<0 && !out.frames);
        for (size_t j=0;j<sizeof(out);j++) assert(!((uint8_t *)&out)[j]);
    }
}
#ifdef NDEBUG
#error Tests require assertions
#endif
static void trial(unsigned ch)
{
    enum { N=384*12 };
    static uint8_t raw[N*20];
    static float ref[N*10];
    static int32_t expected[N][SLOT_COUNT];
    struct pcm_stream s;
    struct pcm_block out;
    struct renderer r;
    assert(!render_init(&r,ch));
    for (unsigned i=0; i<N*ch; ++i) {
        int v = (int)((i*7919u)&65535)-32768;
        if (i==1) v=32767;
        ref[i]=v/32768.f;
        raw[2*i]=(uint8_t)v;
        raw[2*i+1]=(uint16_t)v>>8;
    }
    for (unsigned i=0;i<N;i+=384)
        assert(!render(&r,ref+i*ch,384*ch,expected+i,384,true,WALL,true));
    unsigned active=0;
    for (unsigned i=0;i<N;i++) {
        for (int j=0;j<DRIVERS;j++) if (expected[i][j]) active |= 1u<<j;
        assert(!expected[i][5]);
    }
    assert(active==(1u<<DRIVERS)-1);
    for (unsigned split=1;split<=2*ch;split++) {
        assert(!stream_init(&s,ch));
        size_t total=N*ch*2, done=0, frames=0;
        while (done<total) {
            size_t n=done ? (done%2 ? 384*2*ch : 317) : split;
            if (n>total-done) n=total-done;
            assert(!stream_push(&s,raw+done,n,&out,true,WALL,true,done+n==total));
            done+=n;
            assert(frames+out.frames==done/(ch*2));
            assert(!memcmp(expected+frames,out.words,out.frames*sizeof(out.words[0])));
            struct octave_s16 pcm;
            assert(!octave_s16_encode(&out,&pcm) && pcm.frames==out.frames);
            for (size_t k=0;k<pcm.frames;k++) {
                for (unsigned j=0;j<SLOT_COUNT;j++) {
                    long v=lround(expected[frames+k][j]/256.0);
                    unsigned word=pcm.bytes[k][2*j] | (pcm.bytes[k][2*j+1]<<8);
                    assert(word==(uint16_t)v);
                }
            }
            frames+=out.frames;
        }
        assert(frames==N && !s.pending && s.dsp.latched);
        assert(stream_push(&s,raw,1,&out,true,WALL,true,false)<0);
    }
    for (int i=0;i<4;i++) {
        assert(!stream_init(&s,ch));
        assert(!stream_push(&s,raw,2*ch+1,&out,true,WALL,true,false));
        assert(s.pending==1 && out.frames==1);
        assert(stream_push(&s,raw,i==0 ? SIZE_MAX : 2*ch,&out,true,
                           i==1 ? (enum room)9 : WALL,i!=2,i==3)<0);
        assert(!out.frames && !s.pending && s.dsp.latched);
        for (unsigned j=0;j<sizeof(out.words);j++) assert(!((uint8_t *)out.words)[j]);
        assert(stream_push(&s,raw,2*ch,&out,true,WALL,true,false)<0);
    }
    printf("PASS %u channels: %u byte offsets x %d frames, five active slots, slot 6 silent, fault latch\n",ch,2*ch,N);
}
int main(void) { output_edges(); trial(2); trial(6); trial(10); }
