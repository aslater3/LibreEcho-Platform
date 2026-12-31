from pathlib import Path as P
import tempfile,subprocess as s,os
os.chdir(P(__file__).resolve().parent)
k=P(os.environ['OCTAVE_LINUX'],'libreecho/targets/octave/prq-dev/octave-cs42526.c').read_text()
c='''#include <assert.h>
#include <errno.h>
#include <string.h>
struct oct{void *reset,*c,*mute,*enable;};static int reg[256],reset,fault,fail;
static int mute=1,amp=0;static int gpiod_get_value_cansleep(void*p){return p?amp:mute;}
static void hold_reset(void*p){reset++;}
static int i2c_smbus_read_byte_data(void*c,int n){return n==fault?-1:reg[n];}
static int i2c_smbus_write_byte_data(void*c,int n,int v){assert(n>=15&&n<=20&&reg[14]==63&&(reg[2]&1));if(n==fail)return -1;reg[n]=v;return 0;}
'''+k[k.index('static int safe('):k.index('static int info(')]+'''
#include <sys/ioctl.h>
#include <sound/asound.h>
static struct oct o;
static int mock_ioctl(int fd,unsigned long op,void*arg){struct snd_ctl_elem_value*v=arg;
 if(op==SNDRV_CTL_IOCTL_ELEM_WRITE)return set_level(&o,v->value.integer.value[0]);
 assert(op==SNDRV_CTL_IOCTL_ELEM_READ); v->value.integer.value[0]=level(&o);return 0;}
#define ioctl mock_ioctl
#define main daemon_main
#include "audio.c"
#undef main
int main(){char msg[256],reply[512];o.enable=&amp;reg[2]=129;reg[14]=63;
 for(int i=0;i<=100;i++){
 snprintf(msg,sizeof msg,"{\\\"v\\\":1,\\\"id\\\":22,\\\"cmd\\\":\\\"set_volume\\\",\\\"args\\\":{\\\"volume\\\":%d}}",i);
 assert(handle(msg,reply,sizeof reply)>0&&strstr(reply,"\\\"ok\\\":true")&&strstr(reply,"\\\"muted\\\":true"));
 for(int n=15;n<=20;n++)assert(reg[n]==254-i);assert(volume(-1)==i);}
 assert(set_level(&o,101)==-EINVAL&&set_level(&o,-1)==-EINVAL);assert(!reset);
 for(int n=15;n<=20;n++){fault=n;assert(volume(42)<0);fault=0;fail=n;assert(volume(0)<0);fail=0;}
 reg[2]=128;assert(set_level(&o,1)<0);reg[2]=129;reg[14]=62;assert(set_level(&o,1)<0);assert(reset==14);reg[14]=63;mute=0;assert(set_level(&o,1)<0);mute=1;amp=1;assert(set_level(&o,1)<0);amp=-1;assert(set_level(&o,1)<0);assert(reset==17);amp=0;
 strcpy(msg,"{\\\"v\\\":1,\\\"id\\\":1,\\\"cmd\\\":\\\"test_tone\\\",\\\"args\\\":{}}");assert(handle(msg,reply,sizeof reply)>0&&strstr(reply,"\\\"ok\\\":false"));
 puts("PASS simulated ALSA/I2C: 101 volume levels x six registers; 17 faults reset; tone rejected");}
'''
with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as t:
 s.run(['cc','-Iports/octave','-Isrc','-Isrc/adapter','-x','c','-','src/adapter/adapter_server.c','src/json.c','-o',t+'/probe'],input=c.encode(),check=True,cwd=os.environ['OCTAVE_UI']);s.run([t+'/probe'],check=True)
