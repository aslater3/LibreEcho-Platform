import unittest
from stock_profile import classify, MARKERS


class Profile(unittest.TestCase):
    markers = [b'success'] * len(MARKERS)
    mux = (b'service zb_mux /system/bin/zb_mux -i /dev/ttyMT2 '
           b'-o 0:/data/misc/dsr/ttyOpenThread -o 2:/data/misc/dsr/ttyZigbee')

    def check(self, markers, scripts, expected='unknown'):
        self.assertEqual(classify(markers, scripts), dict(stock_profile=expected,
                         live_protocol='unverified', direct_ezsp_allowed=False))

    def test_migrated_not_live(self):
        self.check(self.markers, [self.mux, self.mux], 'migrated_dsr_mux_uart2_thread0_zigbee2')

    def test_partial(self):
        for i in range(len(MARKERS)):
            for value in (None, b'failed', b'success\x00'):
                markers: list[bytes | None] = list(self.markers)
                markers[i] = value
                self.check(markers, [self.mux, self.mux])

    def test_slot_disagreement(self):
        for s in (None, b'', self.mux.replace(b'2:', b'1:'),
                  self.mux.replace(b'MT2', b'MT0'), self.mux + b' -i /dev/ttyMT1',
                  self.mux + b'\n' + self.mux, b'# ' + self.mux):
            self.check(self.markers, [s, self.mux])
        self.check(self.markers, [self.mux])
