#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <linux/fs.h>
#include <sys/stat.h>
#include <stdlib.h>
#include <sys/sysmacros.h>
#include <sys/mount.h>
#include "identity.h"
static int number(const char *p, unsigned long long expected) {
 FILE *f=fopen(p,"r"); unsigned long long n=0;
 if(!f)return 0;
 int ok=fscanf(f,"%llu",&n)==1 && n==expected; fclose(f);return ok;
}
#define SYS "/sys/class/block/mmcblk0p16/"
static int check(void){
 struct stat st; uint64_t capacity=0; int ro=1;
 unsigned char sb[1024]; unsigned int maj,min;
 if(!number("/sys/class/block/mmcblk0/size",15273600) || !number(SYS "partition",16) || !number(SYS "start",6966272) || !number(SYS "size",8307295))return 1;
 FILE *f=fopen(SYS "dev","r");if(!f || fscanf(f,"%u:%u",&maj,&min)!=2)return 2; fclose(f);
 char line[256];int named=0; f=fopen(SYS "uevent","r");if(!f)return 3;
 while(fgets(line,sizeof line,f))if(!strcmp(line,"PARTNAME=userdata\n"))named=1;
 fclose(f);if(!named)return 4;
 int fd=open("/dev/mmcblk0p16",O_RDONLY|O_NOFOLLOW|O_CLOEXEC);if(fd<0)return 5;
 if(fstat(fd,&st)||!S_ISBLK(st.st_mode)||st.st_rdev!=makedev(maj,min)||ioctl(fd,BLKGETSIZE64,&capacity)||capacity!=4253335040ULL||ioctl(fd,BLKROGET,&ro)||ro)return 6;
 if(pread(fd,sb,sizeof sb,1024)!=sizeof sb || memcmp(sb+56,"\x53\xef",2) || memcmp(sb+104,uuid,16) || memcmp(sb+120,"LIBREECHO_DATA\0",15))return 7;
 close(fd);
 unsigned long flags=MS_NOSUID|MS_NODEV|MS_NOEXEC|MS_NOATIME;
 if(mount("/dev/mmcblk0p16","/data","ext4",flags|MS_RDONLY,"noload"))return 8;
 fd=open("/data/.octave-v11",O_RDONLY|O_NOFOLLOW|O_NONBLOCK);if(fd<0||fstat(fd,&st)||!S_ISREG(st.st_mode)||st.st_uid!=0||read(fd,line,sizeof line)!=sizeof identity-1||memcmp(line,identity,sizeof identity-1))return 9;
 close(fd);if(umount("/data"))return 10;
 if(mount("/dev/mmcblk0p16","/data","ext4",flags,"errors=remount-ro,nodiscard"))return 11;
 return 0;
}
int main(void){int rc=check();fprintf(stderr,"OCTAVE-V11 storage gate=%d\n",rc);return rc;}
