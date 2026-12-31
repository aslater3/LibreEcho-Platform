/* OCTAVE PRQ diagnostic only. Never a CPU zone, fan control or shutdown policy. */
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <unistd.h>
#include <errno.h>
#include <stdint.h>
#include <time.h>
#include "ntc.h"
#ifndef IIO
#define IIO "/sys/bus/iio/devices/iio:device0/"
#endif
static int degrees_mc(int r,int *t){
 if(r>ohms[0]||r<ohms[33])return -1;
 for(int i=1;i<34;i++) if(r>=ohms[i]){
  *t=-40000+5000*(i-1)+(int)(5000LL*(ohms[i-1]-r)/(ohms[i-1]-ohms[i]));return 0;
 }
 return -1;
}
static int channel(int n){
 char path[256],buf[80],*end;struct timespec now;
 snprintf(path,sizeof path,IIO "in_voltage%d_raw",n);
 FILE *f=fopen(path,"r");if(!f){perror(path);return 1;}
 if(!fgets(buf,sizeof buf,f)){perror("ADC conversion");fclose(f);return 1;}fclose(f);
 errno=0;long raw=strtol(buf,&end,10);
 if(errno||end==buf||(*end&&strcmp(end,"\n"))||raw<=0||raw>=4095){fprintf(stderr,"channel=%d bad/saturated ADC sample\n",n);return 2;}
 /* Driver full scale 1500 mV; divider supply is separately 1800 mV. */
 int64_t uv=raw*1500000LL/4096;
 int r=(int)(100000LL*uv/(1800000-uv)),t=0;
 if(degrees_mc(r,&t)){fprintf(stderr,"channel=%d raw=%ld outside curve\n",n,raw);return 2;}
 if(clock_gettime(CLOCK_MONOTONIC,&now))return 1;
 printf("{\"uptime_s\":%lld,\"auxadc\":%d,\"raw\":%ld,\"nominal_uv\":%lld,\"ohms\":%d,\"estimated_mC\":%d,\"calibrated\":false,\"protection\":false}\n",(long long)now.tv_sec,n,raw,(long long)uv,r,t);fflush(stdout);return 0;
}
int main(int argc,char **argv){
 const int channels[]={0,9,12,13};int index=-1;
 if(argc!=2)return 64;
 for(int i=0;i<4;i++){char name[8];snprintf(name,sizeof name,"%d",channels[i]);if(!strcmp(argv[1],name))index=i;}
 if(index<0&&strcmp(argv[1],"--monitor"))return 64;
 FILE *f=fopen(IIO "name","r");char id[64];if(!f||!fgets(id,sizeof id,f)||strcmp(id,"11003000.adc\n")){fprintf(stderr,"OCTAVE AUXADC not identified\n");return 3;}fclose(f);
 if(index>=0)return channel(channels[index]);
 for(int j=0;j<12;j++){
  for(int i=0;i<4;i++)if(channel(channels[i]))return 4;
  if(j<11)sleep(5);
 }
 return 0;
}
