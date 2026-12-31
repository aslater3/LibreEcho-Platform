"""Boot a separate ARM64 virt-only kernel with ALSA snd-aloop. No emulated sound output."""
import os, subprocess as sp, time, tempfile, sys
from pathlib import Path

src = Path(__file__).resolve().parent
kernel = Path(sys.argv[1]).resolve()
if b'-octave-v14-virt-only' not in kernel.read_bytes():
    sys.exit('supply uncompressed test-only Image')
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    (d/'dev').mkdir()
    sp.run([os.getenv('ZIG','zig'),'cc','-target','aarch64-linux-musl','-Os','-Wall','-Werror',
            '-static','-s',src/'virt.c','-o',d/'init'],check=True,timeout=60)
    with (d/'ramdisk').open('wb') as f:
        sp.run(['cpio','--quiet','-o','-H','newc','--owner=0:0'],cwd=d,input=b'dev\ninit\n',stdout=f,check=True)
    args = [os.getenv('QEMU','qemu-system-aarch64'),'-M','virt','-cpu','cortex-a53','-smp','4',
            '-m','1017M','-nodefaults','-display','none','-nic','none','-serial','stdio',
            '-no-reboot','-kernel',kernel,'-initrd',d/'ramdisk','-device','virtio-rng-device']
    with (d/'serial').open('wb') as log:
        p=sp.Popen(args,stdout=log,stderr=sp.STDOUT)
        try:
            for _ in range(300):
                time.sleep(.1)
                text=(d/'serial').read_text(errors='replace')
                if p.poll() is not None or any(x in text for x in ('PASS OCTAVE','FAIL line','Kernel panic','Oops:')): break
        finally:
            if p.poll() is None: p.terminate()
            p.wait(timeout=6)
    print('\n'.join(text.splitlines()[-12:]))
    if ('PASS OCTAVE V14 VIRTUAL ONLY' not in text or text.count('LOOPBACK width=')!=8 or
            any(k in text for k in ('Kernel panic','WARNING: CPU','Oops:','FAIL line'))):
        sys.exit('virtual transport failed')
