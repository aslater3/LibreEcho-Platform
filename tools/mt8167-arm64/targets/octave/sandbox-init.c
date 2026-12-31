/* CI-only init: no device services, credentials, firmware or storage mounts. */
#include <stdio.h>
#include <sys/mount.h>
#include <sys/wait.h>
#include <sys/utsname.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
int main(void) {
    struct utsname u;
    int status, fd;
    if (getpid() != 1 || uname(&u) || !strstr(u.release, "-octave-sandbox")) return 1;
    if (mount("devtmpfs", "/dev", "devtmpfs", 0, NULL)) return 2;
    fd = open("/dev/kmsg", O_WRONLY);
    if (fd < 0 || access("/usr/bin/libreecho-web", X_OK) || access("/usr/bin/libreecho-networkd", X_OK)) return 3;
    pid_t child = fork();
    if (!child) {
        execl("/usr/bin/libreecho-audiod", "libreecho-audiod", (char *)NULL);
        _exit(127);
    }
    if (child < 0 || waitpid(child, &status, 0) != child || !WIFEXITED(status) || WEXITSTATUS(status) != 2) return 4;
    dprintf(fd, "OCTAVE sandbox PASS: ARM64 boot, audio refused absent codec\n");
    for (;;) pause();
}
