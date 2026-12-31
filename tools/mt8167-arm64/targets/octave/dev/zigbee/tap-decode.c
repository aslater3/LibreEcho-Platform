/* Offline OCTAVE replay of the Lidar passive map. No hardware or socket API. */
#include "../../../../efr32/zigbee_tap.h"
int main(int argc, char **argv) {
    struct zigbee_tap tap;
    unsigned char buffer[1024];
    size_t got;
    if (argc != 2 || strcmp(argv[1], "tap-decode") != 0) {
        fputs("usage: octave-tap tap-decode < ncp-capture.bin\n", stderr);
        return 2;
    }
    zt_init(&tap);
    /* Keep host-direction decoder compiled, without transmitting any bytes. */
    zt_feed_host(&tap, buffer, 0, 100);
    while ((got = fread(buffer, 1, sizeof(buffer), stdin)) > 0)
        zt_feed(&tap, buffer, got, 100);
    if (ferror(stdin)) return 1;
    zt_write(&tap, stdout);
    return ferror(stdout) ? 1 : 0;
}
