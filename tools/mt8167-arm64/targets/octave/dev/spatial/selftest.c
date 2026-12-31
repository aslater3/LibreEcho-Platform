// SPDX-License-Identifier: MIT
#include "render.h"
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#define CHECK(x) do { if (!(x)) {fprintf(stderr,"FAIL line %d: %s\n",__LINE__,#x);exit(1);} } while(0)
static int32_t out[384][6];
static float in[384*10];
static double measure(unsigned channels,int source,int drive,float hz,int spatial,enum room p)
{
    struct renderer r;
    CHECK(!render_init(&r,channels));
    double energy=0;
    for (int b=0;b<64;b++) {
        memset(in,0,sizeof(in));
        for (int j=0;j<384;j++) {
            float v=.1f*sinf(6.2831853f*hz*(b*384+j)/48000);
            if(source>=0) in[j*channels+source]=v;
            else {in[j*channels]=v;in[j*channels+1]=source==-1?v:-v;}
        }
        CHECK(!render(&r,in,384*channels,out,384,spatial,p,true));
        for(int j=0;j<384;j++) {
            CHECK(!out[j][5]);
            if(b>=32) energy+=(double)out[j][drive]*out[j][drive];
        }
    }
    return sqrt(energy/(32*384))/8388607;
}
static void zero(void)
{
    for (unsigned n=0;n<384;n++)for(int i=0;i<6;i++) CHECK(!out[n][i]);
}
int main(void)
{
    clock_t start=clock();
    /* Electrical LR4 knees through the actual packed mono path. */
    for (int i=0;i<DRIVERS;i++) {
        double gain=i==TOP_MID ? .18 : 1;
        for (int hz=400;hz<=2400;hz*=6) {
            if ((i==WOOFER && hz!=400) || (i==TWEETER && hz!=2400)) continue;
            double db=20*log10(measure(2,-1,i,hz,0,OPEN)*sqrt(2)/(.1*gain));
            CHECK(fabs(db+6.02)<.12);
        }
    }
    /* Identity sections isolate the explicit delays from IIR group delay.
     * Put an impulse at the end of a block and verify both ring wraps. */
    struct renderer probe;
    CHECK(!render_init(&probe,2));
    for(int i=0;i<DRIVERS;i++) for(int j=0;j<4;j++)
        probe.band[i][j]=(struct section){.b0=1};
    const int expected[]={0,8,16,0,16};
    memset(in,0,sizeof(in));
    in[766]=in[767]=.1f;
    CHECK(!render(&probe,in,768,out,384,false,OPEN,true));
    for(int i=0;i<DRIVERS;i++) CHECK((out[383][i]>0)==(expected[i]==0));
    memset(in,0,sizeof(in));
    CHECK(!render(&probe,in,768,out,384,false,OPEN,true));
    for(int n=0;n<384;n++) for(int i=0;i<DRIVERS;i++)
        CHECK(expected[i]==n+1 ? out[n][i]==838861 : out[n][i]==0);
    puts("PASS packed LR4 knees 400/2400 Hz, relative delays 0/8/16/0/16 samples");
    double bass=measure(2,-1,WOOFER,80,1,OPEN);
    double wall=measure(2,-1,WOOFER,80,1,WALL), corner=measure(2,-1,WOOFER,80,1,CORNER);
    CHECK(bass>.03 && bass>wall && wall>corner && corner>.01);
    CHECK(bass>100*measure(2,-1,WOOFER,1800,1,OPEN));
    CHECK(measure(2,-1,TWEETER,6000,0,OPEN)>500*measure(2,-1,TWEETER,100,0,OPEN));
    CHECK(measure(2,-2,TOP_MID,1300,0,OPEN)==0);
    CHECK(measure(2,-2,TOP_MID,1300,1,OPEN)>.002);
    CHECK(measure(2,-1,TOP_MID,800,1,OPEN)==measure(2,-1,TOP_MID,800,0,OPEN));
    CHECK(measure(2,0,LEFT_MID,1200,1,OPEN)>3*measure(2,0,RIGHT_MID,1200,1,OPEN));
    CHECK(measure(6,3,WOOFER,70,0,OPEN)>.01 && !measure(6,3,TWEETER,70,1,OPEN));
    CHECK(measure(6,4,LEFT_MID,800,1,OPEN)>.01 && !measure(6,4,RIGHT_MID,800,1,OPEN));
    CHECK(measure(6,5,RIGHT_MID,800,1,OPEN)>.01);
    for(int i=6;i<10;i++)CHECK(measure(10,i,TOP_MID,800,0,OPEN)>.005);
    struct renderer r,a;
    CHECK(render_init(&r,8)<0);
    CHECK(!render_init(&r,10));a=r;
    int32_t ref[384][6];
    unsigned seed=17;
    for(int b=0;b<96;b++) {
        for(int i=0;i<3840;i++){seed=seed*1664525u+1013904223u;in[i]=(seed>>8)/8388608.f-1;}
        CHECK(!render(&r,in,3840,out,384,b&1,b%3,true));
        CHECK(!render(&a,in,2560,ref,256,b&1,b%3,true));
        CHECK(!render(&a,in+2560,1280,ref+256,128,b&1,b%3,true));
        CHECK(!memcmp(out,ref,sizeof(ref)));
        for(int n=0;n<384;n++) {
            CHECK(out[n][5]==0);
            for(int i=0;i<5;i++) CHECK(llabs((long long)out[n][i])<=1677722);
        }
    }
    in[3839]=NAN;CHECK(render(&r,in,3840,out,384,1,OPEN,true)<0);zero();
    in[3839]=0;CHECK(render(&r,in,3840,out,384,1,OPEN,true)<0);zero();
    CHECK(render(&a,in,3840,out,384,0,OPEN,false)<0);zero();
    CHECK(!render_init(&r,10));CHECK(render(&r,in,3839,out,384,1,OPEN,true)<0);zero();
    printf("PASS spatial DSP: stereo/5.1/5.1.4, 80 Hz relative trims %.2f %.2f dB, 96 block splits, mute latch; CPU %.3fs\n",20*log10(wall/bass),20*log10(corner/bass),(double)(clock()-start)/CLOCKS_PER_SEC);
}
