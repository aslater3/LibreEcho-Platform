/* SPDX-License-Identifier: MIT
 * Test-only PID 1, never packaged on OCTAVE. Only an isolated ALSA Loopback
 * card with the test release suffix can receive channel tags. */
#include "transport.h"
#include <sys/mount.h>
#include <sys/utsname.h>
#include <sys/ioctl.h>
#include <sound/asound.h>
#include <unistd.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <errno.h>
#include <limits.h>
#define CHECK(expr) do { if (!(expr)) {printf("FAIL line %d: %s errno=%d\n",__LINE__,#expr,errno);exit(1);} } while(0)
static void exact(struct snd_pcm_hw_params *p, int n, unsigned val)
{
    struct snd_interval *i = &p->intervals[n-SNDRV_PCM_HW_PARAM_FIRST_INTERVAL];
    i->min=i->max=val; i->integer=1;
}
static int setup(const char *path, unsigned frames, unsigned width)
{
    int fd=open(path,O_RDWR|O_CLOEXEC); CHECK(fd>=0);
    struct snd_pcm_hw_params p={0};
    p.rmask=UINT_MAX;
    p.masks[SNDRV_PCM_HW_PARAM_ACCESS].bits[0]=1U<<SNDRV_PCM_ACCESS_RW_INTERLEAVED;
    p.masks[SNDRV_PCM_HW_PARAM_FORMAT].bits[0]=1U<<(width==4?SNDRV_PCM_FORMAT_S32_LE:SNDRV_PCM_FORMAT_S16_LE);
    p.masks[SNDRV_PCM_HW_PARAM_SUBFORMAT].bits[0]=1;
    for(unsigned n=0;n<sizeof(p.intervals)/sizeof(p.intervals[0]);n++) p.intervals[n].max=UINT_MAX;
    exact(&p,SNDRV_PCM_HW_PARAM_CHANNELS,6); exact(&p,SNDRV_PCM_HW_PARAM_RATE,48000);
    exact(&p,SNDRV_PCM_HW_PARAM_PERIOD_SIZE,frames); exact(&p,SNDRV_PCM_HW_PARAM_PERIODS,32);
    CHECK(ioctl(fd,SNDRV_PCM_IOCTL_HW_PARAMS,&p)==0);
    CHECK(ioctl(fd,SNDRV_PCM_IOCTL_PREPARE)==0);
    return fd;
}
static void trial(unsigned frames,unsigned w,int tags)
{
    int play=setup("/dev/snd/pcmC0D0p",frames,w),cap=setup("/dev/snd/pcmC0D1c",frames,w);
    unsigned char in[384*5*4]={0},out[384*6*4],rx[384*6*4];
    size_t src=frames*5*w,dst=frames*6*w;
    struct transport t={0};struct guard g={true,true,true,true,false,false,63};
    struct snd_pcm_status st={0};unsigned seen=0;
    /* Long buffer protects against host scheduling jitter. */
    if(tags) for(size_t i=0;i<src;i+=w) in[i]=(i/w)%5+1;
    for(int n=0;n<24;n++){
        memset(out,0xff,dst);
        if(tags) CHECK(!pack5(out,dst,in,src,w));
        else CHECK(!silent_period(&t,&g,out,dst,in,src,w));
        struct snd_xferi x={.buf=out,.frames=frames};
        CHECK(ioctl(play,SNDRV_PCM_IOCTL_WRITEI_FRAMES,&x)==0 && x.result==frames);
    }
    CHECK(ioctl(play,SNDRV_PCM_IOCTL_STATUS,&st)==0);
    if(st.state==SNDRV_PCM_STATE_PREPARED) CHECK(!ioctl(play,SNDRV_PCM_IOCTL_START));
    CHECK(!ioctl(cap,SNDRV_PCM_IOCTL_START));
    for(int n=0;n<8;n++){
        memset(rx,0xa5,dst);struct snd_xferi x={.buf=rx,.frames=frames};
        CHECK(!ioctl(cap,SNDRV_PCM_IOCTL_READI_FRAMES,&x)&&x.result==frames);
        for(size_t f=0;f<frames;f++){
            unsigned char *row=rx+f*6*w;
            if(tags && row[0]) seen++;
            for(unsigned i=0;i<6*w;i++) CHECK(row[i]==(tags&&row[0]&&i%w==0&&i/w<5?i/w+1:0));
        }
    }
    CHECK(!ioctl(play,SNDRV_PCM_IOCTL_STATUS,&st));
    CHECK(st.state==SNDRV_PCM_STATE_RUNNING && st.hw_ptr>0 && st.hw_ptr<=st.appl_ptr);
    CHECK(!tags || seen>=6*frames);
    printf("LOOPBACK width=%u frames=%u tags=%d captured=%u labelled=%u hw_ptr=%lu\n",w,frames,tags,8*frames,seen,(unsigned long)st.hw_ptr);
    CHECK(!ioctl(play,SNDRV_PCM_IOCTL_DROP)); CHECK(!ioctl(cap,SNDRV_PCM_IOCTL_DROP));close(play);close(cap);
}
int main(void)
{
    struct utsname u;struct snd_ctl_card_info c={0};setbuf(stdout,NULL);
    CHECK(getpid()==1 && !uname(&u) && strstr(u.release,"-octave-v14-virt-only"));
    CHECK(!mount("devtmpfs","/dev","devtmpfs",0,NULL));
    int fd=open("/dev/snd/controlC0",O_RDONLY);CHECK(fd>=0);
    CHECK(!ioctl(fd,SNDRV_CTL_IOCTL_CARD_INFO,&c));CHECK(!strcmp((char*)c.driver,"Loopback"));close(fd);
    for(unsigned w=2;w<=4;w+=2)for(unsigned f=256;f<=384;f+=128)for(int tag=0;tag<2;tag++)trial(f,w,tag);
    puts("PASS OCTAVE V14 VIRTUAL ONLY");for(;;)pause();
}
