"""Offline Spinel HDLC framing discriminator. IID is not protocol proof."""
import unittest


def fcs(data):
    v = 65535
    for byte in data:
        v ^= byte
        for _ in range(8):
            v = (v >> 1) ^ (0x8408 if v & 1 else 0)
    return v ^ 65535


def counts(data):
    """Count plausible Spinel headers by IID; do not log payloads or addresses."""
    out = [0]*4
    packet = bytearray()
    discard, esc = True, False
    for byte in data:
        if byte == 0x7e:
            if (not discard and not esc and len(packet) >= 4 and packet[0] >> 6 == 2
                    and fcs(packet[:-2]) == int.from_bytes(packet[-2:], 'little')):
                out[(packet[0] >> 4) & 3] += 1
            packet.clear()
            discard = esc = False
        elif discard:
            continue
        elif len(packet) >= 2048:
            discard = True
        elif esc:
            packet.append(byte ^ 32)
            esc = False
        elif byte == 0x7d:
            esc = True
        else:
            packet.append(byte)
    return out


class Mux(unittest.TestCase):
    def frame(self, iid):
        p = bytes([0x81 | iid << 4, 6, 0x7e, 0x7d])
        return b'~' + (p + fcs(p).to_bytes(2, 'little')).replace(b'}', b'}]').replace(b'~', b'}^') + b'~'

    def test_crc(self):
        self.assertEqual(fcs(b'123456789'), 0x906e)

    def test_separate(self):
        self.assertEqual(counts(self.frame(0)+self.frame(2)*2), [1,0,2,0])

    def test_recovery(self):
        good = self.frame(2)
        broken = good[:-2] + b'\x00~'
        self.assertEqual(counts(broken+b'~'+b'x'*3000+good+good[:-1]), [0,0,1,0])
