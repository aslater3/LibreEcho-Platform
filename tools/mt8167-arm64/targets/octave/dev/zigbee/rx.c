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
    uint32_t version;
    unsigned conflict;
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
           p[5]!=4 && p[10]==0) {
            /* Final word before the two FCS bytes, not a fixed offset. */
            const uint8_t *v=p+s->n-6;
            uint32_t ver=v[0]|((uint32_t)v[1]<<8)|((uint32_t)v[2]<<16)|((uint32_t)v[3]<<24);
            if(s->boot && s->version!=ver) s->conflict=1;
            s->version=ver;
            s->boot++;
        }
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
#include <dirent.h>
#define DT "/proc/device-tree/"
#define GROUP "soc/pinctrl@1000b000/octave-zb-rx/"
#define UART "soc/serial@11007000/"

static int property(const char *root, const char *key, void *buf, size_t cap)
{
    char path[PATH_MAX];
    int n=snprintf(path,sizeof(path),"%s%s",root,key);
    if(n<0 || (size_t)n>=sizeof(path)) return -1;
    int fd=open(path,O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    if(fd<0) return -1;
    size_t used=0;
    while(used<cap) {
        ssize_t got=read(fd,(char *)buf+used,cap-used);
        if(got<0) {close(fd);return -1;}
        if(!got) break;
        used+=(size_t)got;
    }
    close(fd);
    return (int)used;
}
static uint32_t cell(const char *root,const char *key)
{
    uint8_t b[5];
    if(property(root,key,b,sizeof(b))!=4) return 0;
    return ((uint32_t)b[0]<<24)|((uint32_t)b[1]<<16)|(b[2]<<8)|b[3];
}
/* DT intent only. Never infer physical levels or reset permission. */
static int pin_profile(const char *root)
{
    char path[PATH_MAX],board[128];
    static const char prq[]="amzn,octave-prq\0amzn,octave\0mediatek,mt8167";
    if(property(root,"compatible",board,sizeof(board))!=(int)sizeof(prq) ||
       memcmp(board,prq,sizeof(prq))) return -1;
    uint32_t ph=cell(root,GROUP "phandle");
    if(!ph || ph==UINT32_MAX || ph!=cell(root,UART "pinctrl-0")) return -1;
    int n=snprintf(path,sizeof(path),"%s%s",root,GROUP);
    if(n<0 || (size_t)n>=sizeof(path)) return -1;
    DIR *d=opendir(path);
    if(!d) return -1;
    unsigned mask=0;
    for(;;) {
        errno=0;
        struct dirent *e=readdir(d);
        if(!e) {if(errno) mask=8;break;}
        const char *k=e->d_name;
        if(!strcmp(k,".") || !strcmp(k,"..") || !strcmp(k,"name") ||
           !strcmp(k,"phandle") || !strcmp(k,"linux,phandle")) continue;
        if(!strcmp(k,"pins-rx")) mask|=1;
        else if(!strcmp(k,"pins-cts")) mask|=2;
        else if(!strcmp(k,"pins-rts")) mask|=4;
        else {mask=8;break;}
    }
    if(closedir(d) || cell(root,GROUP "pins-rx/pinmux")!=0x2201) return -1;
    if(mask==1) return 0;
    if(mask==7 && cell(root,GROUP "pins-cts/pinmux")==0x501 &&
       cell(root,GROUP "pins-rts/pinmux")==0x601) return 1;
    return -1;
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
    if(!strcmp(argv[1],"--check-pins")) {
        int profile=pin_profile(DT);
        if(profile<0) return 4;
        printf("dt_profile=%s uart_opened=0 reset_permitted=0\n",
               profile ? "rx-cts-rts" : "rx-only");
        return 0;
    }
    int flow=!strcmp(argv[1],"--listen-dsr-flow");
    int dsr=flow || !strcmp(argv[1],"--listen-dsr");
    int live=dsr || !strcmp(argv[1],"--listen");
    int events=!strcmp(argv[1],"--replay-events");
    int identity=!strcmp(argv[1],"--replay-version");
    if(!live && !events && !identity && strcmp(argv[1],"--replay")) return 2;
    int fd=0,rc=0;
    struct termios orig;
    if(live) {
        struct utsname u;char path[PATH_MAX];
        if(uname(&u)||(strcmp(u.release,"6.18.65-octave-usb-v14") &&
                       strcmp(u.release,"6.18.65-octave-usb-v14-id"))||
           !realpath("/sys/class/tty/ttyS2/device",path)||
           (!strstr(path,"/11007000.serial/") && !strstr(path,"/11007000.uart/"))) return 4;
        if(pin_profile(DT)!=flow) return 4;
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
    if(identity) {
        printf("{\"boot_candidates\":%u,\"conflict\":%s,\"version_candidate\":",
               mux.boot,mux.conflict?"true":"false");
        if(!mux.boot || mux.conflict) puts("null}");
        else printf("%u}\n",(unsigned)mux.version);
        return 0;
    }
    if(events) {
        printf("{\"boot_candidates\":%u,\"keepalive_candidates\":%u}\n",
               mux.boot,mux.keepalive);
        return 0;
    }
    printf("{\"bytes\":%u,\"ash_crc\":%u,\"hdlc_iid\":[%u,%u,%u,%u]}\n",
        s.bytes,s.ash,mux.hdlc[0],mux.hdlc[1],mux.hdlc[2],mux.hdlc[3]);
    return 0;
}
