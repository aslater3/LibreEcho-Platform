// SPDX-License-Identifier: MIT
// Observation only: no line requests, pin changes, UART opens or resets.
#include <fcntl.h>
#include <linux/gpio.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

static int inspect(FILE *pads, int chip)
{
    struct gpiochip_info info = {0};
    if (ioctl(chip, GPIO_GET_CHIPINFO_IOCTL, &info) || info.lines != 125 ||
        strncmp(info.label, "1000b000.pinctrl", sizeof(info.label)))
        return 2;
    char line[96];
    unsigned seen = 0, hold = 0;
    while (fgets(line, sizeof(line), pads)) {
        unsigned pin, mux, output, latch, input;
        int n = 0;
        if (sscanf(line, "pin=%3u mux=%1u output=%1u latch=%1u input=%1u%n",
                   &pin, &mux, &output, &latch, &input, &n) != 5 ||
            strcmp(line+n, "\n") || pin >= info.lines || mux > 7 ||
            output > 1 || latch > 1 || input > 1)
            return 2;
        unsigned bit = pin == 1 ? 1 : pin == 13 ? 2 : pin == 34 ? 4 : 0;
        if (!bit) continue;
        if (seen & bit) return 2;
        seen |= bit;
        struct gpio_v2_line_info li = {.offset = pin};
        if (ioctl(chip, GPIO_V2_GET_LINEINFO_IOCTL, &li)) return 2;
        int used = !!(li.flags & GPIO_V2_LINE_FLAG_USED);
        unsigned bias = li.flags & (GPIO_V2_LINE_FLAG_BIAS_PULL_UP |
                                    GPIO_V2_LINE_FLAG_BIAS_PULL_DOWN |
                                    GPIO_V2_LINE_FLAG_BIAS_DISABLED);
        const char *hint = "unknown";
        if (bias == GPIO_V2_LINE_FLAG_BIAS_PULL_UP) hint = "up";
        else if (bias == GPIO_V2_LINE_FLAG_BIAS_PULL_DOWN) hint = "down";
        else if (bias == GPIO_V2_LINE_FLAG_BIAS_DISABLED) hint = "disabled";
        else if (bias) return 2;
        printf("pin=%u mux=%u output=%u latch=%u input=%u used=%d descriptor_bias=%s\n",
               pin, mux, output, latch, input, used, hint);
        if (used || output || mux != (pin == 34) || input != (pin != 1))
            hold |= bit;
    }
    if (ferror(pads) || seen != 7) return 2;
    printf("swclk=%s reset=%s rx=%s reset_permitted=0\n",
           hold & 1 ? "hold" : "expected", hold & 2 ? "hold" : "expected",
           hold & 4 ? "hold" : "expected");
    return hold ? 1 : 0;
}

int main(void)
{
    int chip = open("/dev/gpiochip0", O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    if (chip < 0) return 2;
    FILE *pads = fopen("/sys/bus/platform/devices/1000b000.pinctrl/octave_pads", "re");
    int rc = pads ? inspect(pads, chip) : 2;
    if (pads) fclose(pads);
    close(chip);
    return rc;
}
