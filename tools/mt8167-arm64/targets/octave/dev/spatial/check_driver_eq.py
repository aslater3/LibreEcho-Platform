# SPDX-License-Identifier: MIT
"""Local-only GGE comparison. No coefficient blobs or wave files written."""
import cmath
import json
import math
from pathlib import Path
import re
import struct
import subprocess
import sys

root = Path(sys.argv[1])
order = ['Woofer', 'Tweeter', 'MidRight', 'MidTop', 'MidLeft']


def cfg(name):
    text = (root / (name + '.cfg')).read_text()
    text = re.sub(r'"(?:[^"\\]|\\.)*"|//[^\n]*|/\*.*?\*/',
                  lambda m: m[0] if m[0][0] == '"' else '', text, flags=re.S)
    return json.loads(re.sub(r',\s*([\]}])', r'\1', text))


def response(c, z):
    result = 1
    for offset in range(0, 80, 20):
        for j in range(4):
            a, b, x, y, w = c[offset+j:offset+20:4]
            result *= (x+y*z+w*z*z)/(1+a*z+b*z*z)
    return result


profile = cfg('AFE')['Algorithm Definition']['DriverEQPCDSingleton']
assert profile['Driver Dependent EQ'] and 'GGE' in profile['ManufacturerName']
assert profile['External Config'] == ['DEQ_'+name+'.cfg' for name in order]
coeff, delays = [], []
for i, name in enumerate(order):
    driver = cfg('GGE_ALEXDriverCorrectionConfig'+name)
    assert driver['channel_number'] == i and driver['vendor'] == 'GGE'
    deq = cfg('GGE_DEQ_'+name)
    coeff.append(deq['Coefficients'])
    delays.append(deq['Phase Compensation Integer Delay'])
assert delays == [0, 8, 16, 0, 16]
blob = b''.join(struct.pack('<80d', *c) for c in coeff) + struct.pack('<5I', *delays)
if sys.argv[2] == '--private-input':
    # Restricted local RAM test; never stage these inputs in a repository.
    import os
    os.umask(0o077)
    with Path(sys.argv[3]).open('xb') as stream:
        stream.write(blob)
    sys.exit(0)
raw = subprocess.run(sys.argv[2:], input=blob, stdout=subprocess.PIPE,
                     timeout=30, check=True).stdout
assert len(raw) == 384*128*5*8
frames = list(zip(*struct.iter_unpack('<5d', raw)))
for i, name in enumerate(order):
    impulse = frames[i]
    base = cfg('DEQ_'+name)['Coefficients']
    errors, differences = [], []
    for hz in (20, 40, 80, 160, 320, 400, 800, 1000, 2000, 2400, 4000, 8000, 12000, 16000, 20000):
        z = cmath.exp(-2j*math.pi*hz/48000)
        expected = response(coeff[i], z)*z**delays[i]
        measured = 0j
        for v in reversed(impulse):
            measured = measured*z + v
        errors.append(abs(expected-measured))
        if abs(expected) > 0.01:
            differences.append((abs(20*math.log10(abs(expected/response(base,z)))),hz))
    delta, freq = max(differences)
    print(f'{name}: max complex error {max(errors):.3g}, largest sampled difference vs default {delta:.2f} dB at {freq} Hz')
    assert all(e < 1e-6 for e in errors)
print('PASS: GGE driver EQ only, not limiter, mixer, acoustic or end-to-end parity')
