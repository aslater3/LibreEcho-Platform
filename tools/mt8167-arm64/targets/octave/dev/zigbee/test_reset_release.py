# SPDX-License-Identifier: MIT
"""Inspect the known PRQ boot image only. Never open a GPIO or device node."""
import hashlib
from pathlib import Path
import stat
import struct
import sys
import unittest
import zlib


BOOT_SHA256 = '63bf79225e1545e9126292d4d967581b03602d1d748d32891becfe62f99ba3b7'
# This Image only: System.map minus _text; pinmux_ops from matching pinmux.h.
OPS = 0x7df500
REQUEST = 0xffff8000802fcce0


def check_ops(table):
    if len(table) != 88:
        raise ValueError('unexpected pinmux_ops size')
    fields = struct.unpack('<11Q', table)
    if fields[7] != REQUEST:
        raise ValueError('wrong GPIO request handler')
    if fields[1] or fields[8]:
        raise ValueError('free or gpio_disable_free changed: review semantics')
    return 'HOLD: both pinmux release callbacks absent; no automatic input restore established'


def inspect(path):
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError('regular local image required')
    with path.open('rb') as source:
        boot = source.read(16777217)
    if hashlib.sha256(boot).hexdigest() != BOOT_SHA256:
        raise ValueError('unreviewed boot image')
    kernel = zlib.decompress(boot[2560:], 31)
    return check_ops(kernel[OPS:OPS+88])


class ReleaseTests(unittest.TestCase):
    def test_callback_changes_require_review(self):
        table = bytearray(88)
        struct.pack_into('<Q', table, 56, REQUEST)
        self.assertTrue(check_ops(table).startswith('HOLD:'))
        for index in (1, 7, 8):
            changed = table.copy()
            changed[index*8] ^= 1
            with self.assertRaises(ValueError):
                check_ops(changed)
        for bad in (table[:-1], table + b'X'):
            with self.assertRaises(ValueError):
                check_ops(bad)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('usage: test_reset_release.py LOCAL_BOOT_IMAGE')
    try:
        print(inspect(Path(sys.argv[1])))
    except (OSError, ValueError, zlib.error) as exc:
        print(f'UNKNOWN: {exc}', file=sys.stderr)
        sys.exit(2)
    sys.exit(1)  # A matching hazard is not a reset authorization.
