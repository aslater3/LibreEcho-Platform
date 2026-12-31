"""Replay-only regression; never invoke --listen."""
from test_mux import Mux, fcs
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
body=bytes([0xa1,6,0x1a,0x11,0x13,0xf8])
wire=b'~'+b''.join(bytes([0x7d,b^32]) if b in (0x7d,0x7e,0x11,0x13,0xf8) else bytes([b])
                  for b in body+fcs(body).to_bytes(2,'little'))+b'~'
assert run(wire)==(0,[0,0,1,0])
frame=Mux().frame
assert run(b'')==(0,empty)
assert run(version(7)+version(14))==(2,empty)
assert run(frame(0)+frame(2)*2)==(0,[1,0,2,0])
assert run(frame(2)[:-1])==(0,empty)
assert run(b'~'+b'x'*3000+frame(2))==(0,[0,0,1,0])
assert run(b'x'*65536+frame(0))==(0,empty)
def event_frame(p):
    raw = p + fcs(p).to_bytes(2, 'little')
    return b'~' + raw.replace(b'}', b'}]').replace(b'~', b'}^') + b'~'


def events(data, boot, keepalive):
    result = subprocess.check_output(sys.argv[1:] + ['--replay-events'], input=data, timeout=5)
    assert json.loads(result) == dict(boot_candidates=boot, keepalive_candidates=keepalive)


boot = bytes([0xa0, 6, 0x72]) + bytes(16)
reply = event_frame(bytes([0xb0, 0x81, 0x78]))
events(event_frame(boot) + reply + event_frame(boot), 2, 1)
events(event_frame(boot[:-1]) + reply[:-1], 0, 0)
events(event_frame(bytes([0xb0, 0x80, 0x78])), 0, 0)
events(b'x'*65536 + reply, 0, 0)
print('PASS offline event counters: mixed stream, minimum length, partial frame, request vs response, cap')
print('PASS RX replay: ASH, two IIDs, truncation, overflow recovery and byte cap')


def version_report(data,count,value,conflict=False):
    output = subprocess.check_output(sys.argv[1:]+['--replay-version'],input=data,timeout=5)
    assert json.loads(output)==dict(boot_candidates=count,conflict=conflict,version_candidate=value)


a = event_frame(boot)
b = event_frame(boot[:-4]+bytes.fromhex('787d7e80'))
version_report(a+a,2,0)
version_report(b,1,0x807e7d78)
version_report(a+b+a,3,None,True)
version_report(event_frame(boot[:-1])+reply,0,None)
version_report(b[:-1],0,None)
version_report(b[:4]+bytes([b[4]^1])+b[5:],0,None)
version_report(event_frame(bytes([0x80])+boot[1:]),0,None)
print('PASS version replay: repeats, conflict latch, short, truncated, corrupt and foreign IID')
