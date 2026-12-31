// SPDX-License-Identifier: MIT
// No UART data writes or frame logging. Flow mode can assert physical RTS.
#define _GNU_SOURCE
#include <stdint.h>
#include <limits.h>
#include <stdio.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <sys/resource.h>
#include <sys/utsname.h>
#include <termios.h>
#include <time.h>
#include <poll.h>
#include <stdlib.h>
#include <errno.h>
struct stream {
    unsigned n,escape,bad,started,ash,hdlc[4],bytes,boot,keepalive;
    uint8_t data[2048];
};
static void frame(struct stream *s)
{
    uint16_t a=0xffff,h=0xffff;
    if(s->n<3 || s->escape || s->bad) return;
    for(unsigned i=0;i<s->n;i++) {
        a^=s->data[i]<<8; h^=s->data[i];
        for(int b=0;b<8;b++) {
            a=(a<<1)^((a&0x8000)?0x1021:0);
            h=(h>>1)^((h&1)?0x8408:0);
        }
    }
    if(!a && s->n<=256) s->ash++;
    if(s->started && h==0xf0b8 && s->n>=4 && (s->data[0]>>6)==2) {
        const uint8_t *p=s->data;
        unsigned iid=(p[0]>>4)&3;
        s->hdlc[iid]++;
        /* Stock mux callback, canonical encodings only. Require room for
         * both trailing fields; never return the radio's random value. */
        if(iid==2 && s->n>=3+16+2 && p[1]==6 && p[2]==0x72 &&
           p[5]!=4 && p[10]==0) s->boot++;
        if(iid==3 && s->n>=5 && p[1]==0x81 && p[2]==0x78) s->keepalive++;
    }
}
static void feed(struct stream *s,uint8_t c,int ash)
{
    s->bytes++;
    if(c==0x7e || (ash && c==0x1a)) {
        if(c==0x7e) frame(s);
        s->started=c==0x7e; s->n=s->bad=s->escape=0;
    } else if(s->n>=sizeof(s->data)) s->bad=1;
    else if(s->escape) {s->data[s->n++]=c^32; s->escape=0;}
    else if(c==0x7d) s->escape=1;
    else s->data[s->n++]=c;
}
static long long ms(void)
{
    struct timespec t;
    if(clock_gettime(CLOCK_MONOTONIC,&t)) exit(3);
    return (long long)t.tv_sec*1000+t.tv_nsec/1000000;
}
static int cell(const char *path,unsigned int value)
{
    uint8_t data[5];
    int fd=open(path,O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    if(fd<0) return 0;
    ssize_t n=read(fd,data,sizeof data);
    close(fd);
    return n==4 && !data[0] && !data[1] && data[2]==(value>>8) && data[3]==(value&255);
}

int main(int argc,char **argv)
{
    struct rlimit none={0,0};
    if(setrlimit(RLIMIT_CORE,&none)||argc!=2) return 2;
    struct stream s={0},mux={0};
    if(!strcmp(argv[1],"--selftest")) {
        /* ASH RST (C0 38 BC); discard partial and oversize frames. */
        uint8_t sample[]={0x1a,0xc0,0x38,0xbc,0x7e,0xc0,0x38,0xbd,0x7e};
        for(unsigned i=0;i<sizeof(sample);i++) feed(&s,sample[i],1);
        for(int i=0;i<2100;i++) feed(&s,0,1);
        feed(&s,0x7e,1);
        if(s.ash!=1) return 1;
        puts("PASS ASH framing");return 0;
    }
    int flow=!strcmp(argv[1],"--listen-dsr-flow");
    int dsr=flow || !strcmp(argv[1],"--listen-dsr");
    int live=dsr || !strcmp(argv[1],"--listen");
    int events=!strcmp(argv[1],"--replay-events");
    if(!live && !events && strcmp(argv[1],"--replay")) return 2;
    int fd=0,rc=0;
    struct termios orig;
    if(live) {
        struct utsname u;char path[PATH_MAX];
        if(uname(&u)||(strcmp(u.release,"6.18.65-octave-usb-v14") &&
                       strcmp(u.release,"6.18.65-octave-usb-v14-id"))||
           !realpath("/sys/class/tty/ttyS2/device",path)||
           (!strstr(path,"/11007000.serial/") && !strstr(path,"/11007000.uart/"))) return 4;
#define GROUP "/proc/device-tree/soc/pinctrl@1000b000/octave-zb-rx/"
        if(flow && (!cell(GROUP "pins-rx/pinmux",0x2201) ||
                    !cell(GROUP "pins-cts/pinmux",0x501) ||
                    !cell(GROUP "pins-rts/pinmux",0x601))) return 4;
        fd=open("/dev/ttyS2",O_RDONLY|O_NONBLOCK|O_NOFOLLOW|O_NOCTTY|O_CLOEXEC);
        if(fd<0||ioctl(fd,TIOCEXCL)||tcgetattr(fd,&orig)) return 5;
        struct termios t=orig;
        cfmakeraw(&t);t.c_cflag&=~(CRTSCTS|CSTOPB|HUPCL);t.c_cflag|=CLOCAL|CREAD;
        t.c_iflag&=~(IXON|IXOFF|IXANY);
        if(flow) t.c_cflag|=CRTSCTS;
        speed_t speed=dsr?B921600:B115200;
        if(cfsetspeed(&t,speed)||tcsetattr(fd,TCSANOW,&t)) return 6;
        if(tcgetattr(fd,&t)||cfgetospeed(&t)!=speed||cfgetispeed(&t)!=speed||
           !!(t.c_cflag&CRTSCTS)!=flow) {
            if(tcsetattr(fd,TCSANOW,&orig)) return 9;
            return 6;
        }
    }
    const long long end=ms()+2500;
    while(s.bytes<65536) {
        int left=(int)(end-ms());if(left<=0) break;
        struct pollfd p={fd,POLLIN,0};
        int ready=poll(&p,1,left);
        if(!ready) break;
        if(ready<0||p.revents&(POLLERR|POLLNVAL)){rc=7;break;}
        uint8_t b[256];unsigned limit=65536-s.bytes;
        ssize_t n=read(fd,b,limit<sizeof(b)?limit:sizeof(b));
        if(n<0 && errno==EAGAIN) continue;
        if(n<=0){if(live||n<0)rc=8;break;}
        for(ssize_t i=0;i<n;i++) {
            feed(&s,b[i],1);
            feed(&mux,b[i],0); /* 0x1a cancels ASH, not Spinel HDLC. */
        }
    }
    if(live && tcsetattr(fd,TCSANOW,&orig)) rc=9;
    close(fd);
    if(rc) return rc;
    if(events) {
        printf("{\"boot_candidates\":%u,\"keepalive_candidates\":%u}\n",
               mux.boot,mux.keepalive);
        return 0;
    }
    printf("{\"bytes\":%u,\"ash_crc\":%u,\"hdlc_iid\":[%u,%u,%u,%u]}\n",
        s.bytes,s.ash,mux.hdlc[0],mux.hdlc[1],mux.hdlc[2],mux.hdlc[3]);
    return 0;
}
