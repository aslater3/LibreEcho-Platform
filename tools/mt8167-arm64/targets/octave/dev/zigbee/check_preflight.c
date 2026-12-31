// SPDX-License-Identifier: MIT
#define _GNU_SOURCE
#include <assert.h>
#include <stdarg.h>
#define main device_main
#include "radio_preflight.c"
#undef main

static int busy = -1, wrong_chip, fail;
static unsigned bias;
int __wrap_ioctl(int fd, unsigned long request, ...)
{
    assert(fd == 42);
    va_list ap;
    va_start(ap, request);
    if (request == GPIO_GET_CHIPINFO_IOCTL) {
        struct gpiochip_info *c = va_arg(ap, struct gpiochip_info *);
        strcpy(c->label, wrong_chip ? "other" : "1000b000.pinctrl");
        c->lines = 125;
    } else {
        assert(request == GPIO_V2_GET_LINEINFO_IOCTL);
        struct gpio_v2_line_info *l = va_arg(ap, struct gpio_v2_line_info *);
        l->flags = bias;
        if ((int)l->offset == busy) l->flags = GPIO_V2_LINE_FLAG_USED;
    }
    va_end(ap);
    return fail ? -1 : 0;
}
#define SW "pin=1 mux=0 output=0 latch=0 input=0\n"
#define RESET "pin=13 mux=0 output=0 latch=0 input=1\n"
#define RX "pin=34 mux=1 output=0 latch=0 input=1\n"
static int check(const char *s)
{
    FILE *f = fmemopen((void *)s, strlen(s), "r");
    assert(f);
    int rc = inspect(f, 42);
    fclose(f);
    return rc;
}
int main(void)
{
    assert(check(SW RESET RX)==0);
    assert(check("pin=1 mux=0 output=0 latch=0 input=1\n" RESET RX)==1);
    assert(check(SW "pin=13 mux=0 output=0 latch=1 input=0\n" RX)==1);
    assert(check(SW RESET "pin=34 mux=0 output=0 latch=0 input=1\n")==1);
    assert(check(SW RESET)==2);
    assert(check(SW RESET RX SW)==2);
    assert(check(SW RESET RX "truncated")==2);
    bias=GPIO_V2_LINE_FLAG_BIAS_PULL_UP; assert(check(SW RESET RX)==0);
    bias=GPIO_V2_LINE_FLAG_BIAS_PULL_DOWN; assert(check(SW RESET RX)==0);
    bias=GPIO_V2_LINE_FLAG_BIAS_DISABLED; assert(check(SW RESET RX)==0);
    bias|=GPIO_V2_LINE_FLAG_BIAS_PULL_UP; assert(check(SW RESET RX)==2);
    bias=0;
    busy=13; assert(check(SW RESET RX)==1);
    busy=-1; wrong_chip=1; assert(check(SW RESET RX)==2);
    wrong_chip=0; fail=1; assert(check(SW RESET RX)==2);
    puts("PASS PRQ read-only pad checks");
}
