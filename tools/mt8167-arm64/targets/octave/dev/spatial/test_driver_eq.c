// SPDX-License-Identifier: MIT
#include "driver_eq.h"
#include <stdio.h>
#include <assert.h>
#ifdef NDEBUG
#error assertions required
#endif
int main(void)
{
    struct driver_eq d;
    double c[DRIVERS][80], src[384][DRIVERS]={{0}}, dst[384][DRIVERS];
    unsigned delay[DRIVERS];
    assert(fread(c,1,sizeof(c),stdin)==sizeof(c));
    assert(fread(delay,1,sizeof(delay),stdin)==sizeof(delay));
    assert(!driver_eq_init(&d,c,delay));
    for(unsigned ch=0;ch<DRIVERS;ch++) src[0][ch]=1;
    for(unsigned i=0;i<128;i++) {
        assert(!driver_eq_run(&d,src,dst,384));
        assert(fwrite(dst,1,sizeof(dst),stdout)==sizeof(dst));
        memset(src,0,sizeof(src));
    }
    src[383][4]=NAN;
    assert(driver_eq_run(&d,src,dst,384)<0 && !d.ready);
    for(size_t i=0;i<sizeof(dst);i++) assert(!((uint8_t *)dst)[i]);
    c[0][4]=1;
    assert(driver_eq_init(&d,c,delay)<0 && !d.ready);
    return 0;
}
