# SPDX-License-Identifier: MIT
"""Offline PRQ rfkill semantics. No physical GPIO, UART or reset access."""
import hashlib
from pathlib import Path
import stat
import struct
import sys
import zlib

from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm64_const import (UC_ARM64_REG_SP, UC_ARM64_REG_LR, UC_ARM64_REG_PC,
                                 UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2,
                                 UC_ARM64_REG_X3, UC_ARM64_REG_X19, UC_ARM64_REG_X21,
                                 UC_ARM64_REG_X22, UC_ARM64_REG_X29)

BOOT = '2ce1731b1c890d4dfbb68a3e9fc3cc3c9ccb752f7ae8a55d2ca30885a8f9d26d'


def inspect(path):
    if not __debug__ or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError('require assertions and a regular private PRQ boot backup')
    with path.open('rb') as f:
        boot = f.read(16777217)
    if hashlib.sha256(boot).hexdigest() != BOOT:
        raise ValueError('unrecognized PRQ boot image')
    image = zlib.decompress(boot[boot.index(b'\x1f\x8b\x08', 2048):], 31)
    assert struct.unpack_from('<Q', image, 0x84fe50)[0] == 0xffffff8008080000 + 0x747b48
    base = 0xffffff8008080000
    assert struct.unpack_from('<Q', image, 0xb5c270)[0] == base + 0x938fb8
    assert image[0x938fb8:0x938fbe] == b'state\0'
    assert struct.unpack_from('<Q', image, 0xb5c288)[0] == base + 0x747880
    dt = boot[0x5b9498:]
    assert dt.startswith(b'\xd0\x0d\xfe\xed')
    dt = dt[:struct.unpack_from('>I', dt, 4)[0]]
    assert b'amzn,octave-prq\0' in dt
    strings = dt[struct.unpack_from('>I', dt, 12)[0]:]
    for label, pin, default in [(b'zigbee_swclk', 1, 0), (b'zigbee_reset', 13, 1)]:
        def prop(name, data):
            return struct.pack('>III', 3, len(data), strings.index(name+b'\0')) + data.ljust((len(data)+3)&~3, b'\0')
        node = (prop(b'compatible', b'rfkill-gpio\0') + prop(b'rfkill-name', label+b'\0') +
                prop(b'rfkill-type', struct.pack('>I', 1)) +
                prop(b'shutdown-gpios', struct.pack('>III', 19, pin, 0)) +
                prop(b'default-state', struct.pack('>I', default)))
        assert dt.count(node) == 1
        for inverted in (False, True):
            simulate(image, default, inverted)
        print(f'{label.decode()}: initial soft block={default}; if applied, raw request={1-default}')
    print('PASS stock probe and separate callback, inverted descriptor controls; no physical action')


def simulate(image, default, inverted):
    # Enter after successful DT property read. Model only the shutdown descriptor.
    u = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    u.mem_map(0x10000, 0x1000000)
    u.mem_write(0x10000, image[0x10000:0xa00000])
    obj, rf, desc, end = 0xc00000, 0xc01000, 0xc02000, 0xc03000
    u.mem_write(obj, struct.pack('<Q', 1))
    u.mem_write(obj+0x34, struct.pack('<I', default))
    u.mem_write(desc+8, struct.pack('<Q', int(inverted) << 6))
    u.reg_write(UC_ARM64_REG_X19, obj)
    u.reg_write(UC_ARM64_REG_SP, 0xf00000)
    requests = []
    names = []

    def hook(cpu, pc, size, unused):
        a, b, c = [cpu.reg_read(reg) for reg in (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2)]
        if pc == 0x542a74:  # no clock
            result = (1 << 64) - 2
        elif pc == 0x2ef66c:  # optional descriptor lookup, no real GPIO request
            name = bytes(cpu.mem_read(b, 12)).split(b'\0')[0]
            names.append(name)
            assert c == 3
            result = desc if name == b'shutdown' else 0
        elif pc == 0x74696c:
            assert cpu.reg_read(UC_ARM64_REG_X3) == 0x84fe40
            result = rf
        elif pc in (0x746f3c, 0x2bd7d0, 0x746870):  # notification sinks
            result = 0
        elif pc in (0x74fb78, 0x74f97c, 0x7516cc, 0x7518f8):  # lock stubs
            result = 0
        elif pc == 0x2f1278:  # intercept raw setter before hardware access
            assert a == desc
            requests.append(b)
            result = 0
        else:
            return
        cpu.reg_write(UC_ARM64_REG_X0, result)
        cpu.reg_write(UC_ARM64_REG_PC, cpu.reg_read(UC_ARM64_REG_LR))

    u.hook_add(UC_HOOK_CODE, hook)
    u.emu_start(0x747c64, 0x747d44, count=500)
    assert u.reg_read(UC_ARM64_REG_PC) == 0x747d44 and not requests
    assert names == [b'reset', b'shutdown'] and u.mem_read(rf+0x15, 1)[0] == 1
    blocked = (u.mem_read(rf+8, 1)[0] >> 1) & 1
    assert blocked == default
    # Registration and userspace policy are NOT simulated. Invoke explicitly.
    u.reg_write(UC_ARM64_REG_X0, obj)
    u.reg_write(UC_ARM64_REG_X1, blocked)
    u.reg_write(UC_ARM64_REG_LR, end)
    u.emu_start(0x747b48, end, count=200)
    assert u.reg_read(UC_ARM64_REG_PC) == end
    assert requests == [(1-default) ^ int(inverted)]
    if not default:  # SWCLK is not the target of the mux reset helper.
        return

    # Relocate the two pointers normally wired by rfkill_alloc. Enter state_store
    # after successful parse/permission checks; stop before the stack epilogue.
    u.mem_write(rf+0x18, struct.pack('<QQ', 0x84fe40, obj))
    u.mem_write(0x84fe50, struct.pack('<Q', 0x747b48))
    u.mem_write(rf+0x14, b'\x01')
    frame = 0xef0000

    def store(value, flags=0):
        requests.clear()
        u.mem_write(rf+0x118, struct.pack('<I', flags))
        u.mem_write(frame+0x40, struct.pack('<Q', value))
        u.reg_write(UC_ARM64_REG_X29, frame)
        u.reg_write(UC_ARM64_REG_X22, rf+0x70)
        u.reg_write(UC_ARM64_REG_X21, 2)
        u.emu_start(0x7478dc, 0x74791c, count=500)
        assert u.reg_read(UC_ARM64_REG_PC) == 0x74791c
        return u.reg_read(UC_ARM64_REG_X0), requests.copy()

    for value in (0, 1):  # same logical pair as verify_stock.py
        assert store(value) == (2, [value ^ int(inverted)])
        assert (u.mem_read(rf+8, 1)[0] & 2) == (1-value)*2
    assert store(2) == ((1 << 64)-22, [])
    for flag in (2, 4, 6):
        assert store(0, flag) == (2, [])  # byte count alone is not proof
    print(f'PASS state store: inverted={inverted}, 0/1, invalid state, suppressed callback')


if __name__ == '__main__':
    inspect(Path(sys.argv[1]))
