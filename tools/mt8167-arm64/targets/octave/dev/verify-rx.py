"""Verify the private image and exact diagnostic payloads. No ADB."""
import hashlib
import lzma
from pathlib import Path
import subprocess
import zlib
import sys

if not __debug__:
    sys.exit('assertions required')


def get(path,key,fmt='s'):
    return subprocess.check_output(['fdtget','-t',fmt,'octave.dtb',path,key],text=True).strip()


image=Path('octave-usb-v14.img').read_bytes()
assert len(image)==16777216
kernel=zlib.decompressobj(31)
raw=kernel.decompress(image[2560:])
assert kernel.eof and raw==Path('out/arch/arm64/boot/Image').read_bytes()
assert kernel.unused_data.startswith(Path('octave.dtb').read_bytes())
archive=lzma.decompress(Path('ramdisk.xz').read_bytes())
assert raw.count(archive)==1
for name in ('octave-ring','octave-radio-rx','octave-dsp-check','octave-mic-stats','octave-storage','octave-sense'):
    p='sbin/'+name
    data=subprocess.check_output(['cpio','--quiet','-i','--to-stdout',p],input=archive)
    assert data and data==Path('root',p).read_bytes()
for p in [Path('root/init'), *Path('root/sbin').glob('octave-*')]:
    if p.read_bytes().startswith(b'#!'):
        # The dashboard also uses --listen; reject any invocation of the radio tool.
        assert b'octave-radio-rx' not in p.read_bytes() and b'ttyS2' not in p.read_bytes(), p
cfg=set(Path('out/.config').read_text().splitlines())
assert 'CONFIG_SERIAL_8250_MT6577=y' in cfg and '# CONFIG_SERIAL_8250_CONSOLE is not set' in cfg
uart='/soc/serial@11007000'
assert get('/aliases','serial2')==uart and get(uart,'status')=='okay'
for other in ('11005000','11006000'):
    assert get('/soc/serial@'+other,'status')=='disabled'
pins='/soc/pinctrl@1000b000/octave-zb-rx'
assert get(uart,'pinctrl-0','x')==get(pins,'phandle','x')
assert subprocess.check_output(['fdtget','-l','octave.dtb',pins],text=True).split()==['pins-rx']
assert get(pins+'/pins-rx','pinmux','x')=='2201'
assert not {'dmas','dma-names'} & set(subprocess.check_output(['fdtget','-p','octave.dtb',uart],text=True).split())
assert get('/soc/audio-controller@11140000','status')=='disabled'
subprocess.run([sys.executable,'src/libreecho/targets/octave/prq-dev/check-ring.py','octave.dtb'],check=True)
print('PASS packaged DT, RX-only mux, console disabled, no auto-listen, AFE disabled, diagnostic binaries:',hashlib.sha256(image).hexdigest())
