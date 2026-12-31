"""Offline only: run two pinned PRQ mux routines with no device or OS access."""
import json
import subprocess
import hashlib
import struct
import sys
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_C1_C0_2, UC_ARM_REG_FPEXC)

PIN = '0ccd96423bdc21f8d5b4f32124e5b7519147942a153546a506602557c69fc6df'


def run(blob, wire=None, version=False):
    if hashlib.sha256(blob).hexdigest() != PIN:
        raise ValueError('unrecognized zb_mux')
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0, 0x60000)
    cpu.mem_write(0, blob[:0xc553])
    cpu.mem_write(0xdc08, blob[0xcc08:0xd018])
    cpu.mem_write(0xde38, struct.pack('<I', 0x30000))  # synthetic stack guard pointer
    cpu.reg_write(UC_ARM_REG_C1_C0_2, 0xf << 20)
    cpu.reg_write(UC_ARM_REG_FPEXC, 1 << 30)
    cpu.reg_write(UC_ARM_REG_SP, 0x58000)
    cpu.reg_write(UC_ARM_REG_LR, 0x50001)
    events = []

    def hook(u, pc, size, _):
        if pc == 0x2932:
            events.append(u.reg_read(UC_ARM_REG_R0) if version else 'boot')
            return
        if pc == 0x4d84:  # log sink
            result = 0
        elif pc == 0x1df8:  # checked write: record only the two reset states
            n = u.reg_read(UC_ARM_REG_R2)
            assert n == 2
            v = bytes(u.mem_read(u.reg_read(UC_ARM_REG_R1), n))
            assert v in (b'0\n', b'1\n')
            events.append(v[0] - 48)
            result = n
        elif pc == 0x1dc8:  # usleep, no wall-clock delay
            events.append(u.reg_read(UC_ARM_REG_R0))
            result = 0
        else:
            return
        u.reg_write(UC_ARM_REG_R0, result)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    cpu.hook_add(UC_HOOK_CODE, hook)
    start = 0x3c21
    if wire is not None:
        assert 0 < len(wire) < 2048
        cpu.mem_write(0x31000, struct.pack('<I', 0x32000))
        cpu.mem_write(0x3200c, wire)
        cpu.reg_write(UC_ARM_REG_R0, 0x31000)
        cpu.reg_write(UC_ARM_REG_R1, len(wire))
        start = 0x27b1
    cpu.emu_start(start, 0x50000, timeout=1000000, count=100000)
    assert cpu.reg_read(UC_ARM_REG_PC) == 0x50000
    return events, cpu.reg_read(UC_ARM_REG_R0)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('assertions required')
    if len(sys.argv) < 3:
        raise SystemExit('usage: verify_stock.py local-zb_mux [qemu-aarch64] receiver')
    blob = Path(sys.argv[1]).read_bytes()
    assert run(blob) == ([0] + [1000] * 100 + [1], 0)
    print('PASS stock reset helper: logical state 0, 100 x 1000 us requested, state 1 (mocked IO)')
    from test_mux import fcs
    def encode(body):
        data = body + fcs(body).to_bytes(2, 'little')
        return b'~' + b''.join(bytes([125, x ^ 32]) if x in (125,126,17,19,248) else bytes([x]) for x in data) + b'~'
    body = bytes([0xa0, 6, 0x72, 0, 0, 1, 0, 0, 0, 0, 0, 0x7e, 0x7d, 0x1a, 0x11, 0x13, 0xf8, 0, 0, 0])
    def compare(wire, boot=0, keepalive=0):
        events, result = run(blob, wire)
        assert events == ['boot'] * boot and result == (0xfffffffd if keepalive else 0)
        out = subprocess.check_output(sys.argv[2:] + ['--replay-events'], input=wire, timeout=5)
        assert json.loads(out) == dict(boot_candidates=boot, keepalive_candidates=keepalive)

    # The mocked boot logger receives the last little-endian word, not
    # the nearby random field. Vary message length and escape positions.
    for size in (19,20,21,32,40,52):
        for ver in (0,0x12345678,0x7e7d1311,0xff1af800,0xffffffff):
            sample = body[:11] + bytes(range(size-15)) + ver.to_bytes(4,'little')
            wire = encode(sample)
            assert run(blob,wire,version=True)==([ver],0)
            report = subprocess.check_output(sys.argv[2:]+['--replay-version'], input=wire, timeout=5)
            assert json.loads(report)==dict(boot_candidates=1, conflict=False, version_candidate=ver)
    print('PASS PRQ version word vs stock: six lengths, five values including escapes')
    compare(encode(body), boot=1)
    for pos, val in [(0, 0x80), (1, 5), (2, 0x71), (5, 4), (10, 1)]:
        test = bytearray(body)
        test[pos] = val
        compare(encode(bytes(test)))
    compare(encode(body)[:-3] + b'\0\0~')
    compare(encode(bytes([0xb0, 0x81, 0x78])), keepalive=1)
    compare(encode(bytes([0xb0, 0x80, 0x78])))
    print('PASS stock vs receiver: boot log branch, negative controls, bad CRC, IID3 response vs request')
