#include <unistd.h>
#include <grp.h>
#include <sys/prctl.h>
#include <stdio.h>
int main(int argc,char **argv){
 if(argc<2 || setgroups(0,NULL)||setgid(1001)||setuid(1001)||prctl(PR_SET_NO_NEW_PRIVS,1,0,0,0)){perror("drop");return 1;}
 execv(argv[1],argv+1);perror("exec");return 2;
}