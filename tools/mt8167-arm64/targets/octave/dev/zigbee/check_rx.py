"""Replay-only regression; never invoke --listen."""
from test_mux import Mux
from test_tap import version
import json
import subprocess
import sys

if not __debug__ or len(sys.argv)<2:
    raise SystemExit('usage: python3 -B check_rx.py [qemu-aarch64] binary')


def run(data):
    obj = json.loads(subprocess.check_output(sys.argv[1:]+['--replay'], input=data, timeout=5))
    assert set(obj)=={'bytes','ash_crc','hdlc_iid'}
    assert obj['bytes']==min(len(data),65536)
    return obj['ash_crc'],obj['hdlc_iid']


empty=[0,0,0,0]
frame=Mux().frame
assert run(b'')==(0,empty)
assert run(version(7)+version(14))==(2,empty)
assert run(frame(0)+frame(2)*2)==(0,[1,0,2,0])
assert run(frame(2)[:-1])==(0,empty)
assert run(b'~'+b'x'*3000+frame(2))==(0,[0,0,1,0])
assert run(b'x'*65536+frame(0))==(0,empty)
print('PASS RX replay: ASH, two IIDs, truncation, overflow recovery and byte cap')
