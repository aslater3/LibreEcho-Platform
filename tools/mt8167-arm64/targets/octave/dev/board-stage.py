"""Stage a private v14 board build, starting from the verified local v13 lab.
No live devices or networking. The destination must not exist.
"""
from pathlib import Path
import hashlib
import os
import shutil
import subprocess as sp
import sys

if not __debug__:
    raise SystemExit('assertions required')
base, dest = map(lambda x: Path(x).resolve(), sys.argv[1:])
linux = Path(os.environ['OCTAVE_LINUX']).resolve()
source = Path(__file__).resolve().parent
pin = '7bde53012c47c0e80605359f66a1ac141d6d1bf9'
assert all(not (p/'.git').exists() for p in [dest, *dest.parents])
assert base not in dest.parents and not dest.exists()
assert hashlib.sha256((base/'octave-usb-v13.img').read_bytes()).hexdigest() == '2cb3a844b2241e2efd31ae0b233100c53551a555b4ad23132caf609ea3300026'
sp.run(['sha256sum','-c','--quiet','SHA256SUMS'],cwd=base,check=True,timeout=45)
dest.mkdir(mode=0o700)
os.chdir(dest)
Path('src').mkdir()
Path('out').mkdir()
with sp.Popen(['git','-C',linux,'archive',pin],stdout=sp.PIPE) as archive:
    sp.run(['tar','-x','-C','src'],stdin=archive.stdout,check=True,timeout=120)
    assert archive.wait(timeout=10)==0
board = Path('src/libreecho/targets/octave/prq-dev')
for patch in ('prq.patch','ring.patch'):
    sp.run(['git','apply',(board/patch).resolve()],cwd='src',check=True,timeout=15)
shutil.copyfile(board/'octave-cs42526.c','src/sound/drivers/octave-cs42526.c')
for f in ('audio.dtsi','ring.dtsi','radio-rx.dtsi','octave.dts'):
    shutil.copyfile(board/f,f)
for f in ('wifi.dtsi','octave-keys.dtsi'):
    shutil.copyfile(board.parent/f,f)
for f in ('tools','qemu','octave-userdata-v11.sparse.img'):
    Path(f).symlink_to((base/f).resolve(strict=True))
for f in ('ramdisk.xz','init','kernel.sh','tree.sh','build.sh','guest.py','userdata.py','verify.py','package.py','product-installer.py'):
    shutil.copy2(base/f,f)
# Use the embedded initramfs rather than a provisioned /data tree.
with (base/'root.cpio').open('rb') as cpio:
    Path('root').mkdir()
    sp.run(['cpio','-idmu','--quiet','--no-absolute-filenames'],stdin=cpio,cwd='root',check=True,timeout=20)
for name in ('init','root/sbin/octave-ui','root/sbin/octave-watch','kernel.sh','octave.dts','package.py','guest.py','verify.py'):
    p=Path(name)
    s=p.read_text()
    assert 'v13' in s.lower()
    s=s.replace('v13','v14').replace('V13','V14')
    if name=='kernel.sh':
        s=s.replace('-d SERIAL_8250_MT6577','-e SERIAL_8250_MT6577 -d SERIAL_8250_CONSOLE -e SND_SOC_TLV320ADCX140')
        # PRQ: isolate fn2 probe (0xfc7a timeout coincided with WLAN scan stalls).
        s=s.replace('-d BT -d BT_MTKSDIO','-e BT -d BT_MTKSDIO -d BT_HCIBTUSB -d BT_HCIUART -d BT_DEBUGFS -d BT_RFCOMM -d BT_BNEP -d BT_HIDP')
    if name=='verify.py':
        s=s.replace("for n in 'BT SND_DUMMY", "assert '# CONFIG_BT_MTKSDIO is not set' in c\nfor n in 'BT LEDS_LP50XX SENSORS_TSL2540 SERIAL_8250_MT6577'.split():assert 'CONFIG_'+n+'=y' in c,n\nfor n in 'SND_DUMMY")
    if name=='octave.dts':
        s+='\n#include "ring.dtsi"\n#include "radio-rx.dtsi"\n'
    p.write_text(s)
shutil.copyfile(source/'ring-check','root/sbin/octave-ring')
sp.run([os.environ.get('ZIG','zig'),'cc','-target','aarch64-linux-musl','-O2','-static','-s','-Wall','-Wextra','-Werror',source/'spatial/selftest.c','-o','root/sbin/octave-dsp-check'],check=True,timeout=60)
for src,name in ((source/'zigbee/rx.c','octave-radio-rx'),(board/'mic/mic_stats.c','octave-mic-stats')):
    sp.run([os.environ.get('ZIG','zig'),'cc','-target','aarch64-linux-musl','-O2','-static','-s','-Wall','-Wextra','-Werror',src,'-o',Path('root/sbin',name)],check=True,timeout=60)
for f in ('octave-ring','octave-dsp-check','octave-radio-rx','octave-mic-stats'):
    Path('root/sbin',f).chmod(0o755)
print('Staged, not built:',dest)
