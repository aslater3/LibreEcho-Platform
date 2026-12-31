// SPDX-License-Identifier: MIT
#include "transport.h"
/* Optimizing cross compilers may enable NDEBUG by default. */
#ifdef NDEBUG
#undef NDEBUG
#endif
#include <assert.h>
#include <stdio.h>

static const struct guard ok = {true,true,true,true,false,false,63};
static void trial(unsigned frames,unsigned width)
{
    unsigned char in[384*5*4]={0}, out[384*6*4+1];
    size_t bytes=frames*5*width, len=frames*6*width;
    for (size_t i=0;i<bytes;i++) in[i]=(i*73+17)&255;
    memset(out,0xff,sizeof(out));
    assert(pack5(out,len-1,in,bytes,width)<0);
    assert(pack5(out,len,in,bytes-1,width)<0);
    assert(pack5(in,len,in,bytes,width)<0);
    assert(pack5(out,len,in,bytes,3)<0);
    assert(pack5(out,len,in,bytes,width)==0);
    for(size_t i=0;i<frames;i++) {
        assert(!memcmp(out+i*6*width,in+i*5*width,5*width));
        for(size_t j=5*width;j<6*width;j++) assert(!out[i*6*width+j]);
    }
    assert(out[len]==255);
    for(int failure=0;failure<9;failure++) {
        struct guard g=ok; struct transport t={0};
        memset(in,0,bytes);
        assert(!silent_period(&t,&g,out,len,in,bytes,width));
        memset(out,0xfe,len);
        switch(failure) {
        case 0: g.fresh=false;break;
        case 1: g.amp_off=false;break;
        case 2: g.muted=false;break;
        case 3: g.pdn=false;break;
        case 4: g.fault=true;break;
        case 5: g.overtemp=true;break;
        case 6: g.dac_mute=62;break;
        case 7: in[bytes-1]=1;break;
        case 8: break;
        }
        assert(silent_period(&t,failure==8?NULL:&g,out,len,in,bytes,width)<0);
        assert(t.tripped);
        for(size_t i=0;i<len;i++) assert(!out[i]);
        assert(out[len]==255);
        in[bytes-1]=0;
        assert(silent_period(&t,&ok,out,len,in,bytes,width)<0);
    }
}
int main(void)
{
    for(unsigned w=2;w<=4;w+=2) for(unsigned n=256;n<=384;n+=128) trial(n,w);
    puts("PASS five-to-six packing, frame boundaries and 36 fail-closed trials");
}
