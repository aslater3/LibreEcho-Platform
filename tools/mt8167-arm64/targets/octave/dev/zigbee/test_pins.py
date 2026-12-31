# SPDX-License-Identifier: MIT
"""Exercise pin_profile on private DT fixtures only. No listener invocation."""
from pathlib import Path
import subprocess
import tempfile
import unittest


class Pins(unittest.TestCase):
    def test_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d/'probe.c').write_text('#define main receiver_main\n#include "rx.c"\n#undef main\n'
                                     'int main(void){printf("%d\\n",pin_profile("./"));}\n')
            subprocess.run(['cc','-Wall','-Wextra','-Werror','-I',str(Path(__file__).resolve().parent),
                            'probe.c','-o','probe'],cwd=d,check=True)
            def expect(value):
                self.assertEqual(int(subprocess.check_output(['./probe'],cwd=d)),value)
            def cell(path,value):
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(value.to_bytes(4,'big'))
            g = d/'soc/pinctrl@1000b000/octave-zb-rx'
            u = d/'soc/serial@11007000/pinctrl-0'
            cell(u,12)
            cell(g/'phandle',12)
            cell(g/'pins-rx/pinmux',0x2201)
            expect(-1)
            (d/'compatible').write_bytes(b'amzn,octave-prq\0amzn,octave\0mediatek,mt8167\0')
            expect(0)
            cell(g/'pins-rts/pinmux',0x601)
            expect(-1)
            cell(g/'pins-cts/pinmux',0x501)
            expect(1)
            for path in (u,g/'phandle',g/'pins-rx/pinmux',g/'pins-rts/pinmux',g/'pins-cts/pinmux'):
                original = path.read_bytes()
                for invalid in (original[:3],original+original,bytes(4),b'\xff'*4):
                    path.write_bytes(invalid)
                    expect(-1)
                path.write_bytes(original)
            cell(u,13)
            expect(-1)
            cell(u,12)
            cell(g/'pins-tx/pinmux',0x2301)
            expect(-1)
