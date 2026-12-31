import struct as st, hashlib, zlib, lzma, subprocess
from pathlib import Path as P
from os import chdir
chdir(P(__file__).resolve().parent)
import os
os.environ['LD_LIBRARY_PATH']=str(P('tools/usr/lib/x86_64-linux-gnu').resolve())
read=lambda f:P(f).read_bytes()
img=read('out/arch/arm64/boot/Image'); gz=read('out/arch/arm64/boot/Image.gz'); dt=read('octave.dtb'); rd=read('ramdisk.xz')
assert img[56:60]==b'ARMd' and 0<st.unpack_from('<Q',img,16)[0]<0x2f80000
assert len(rd)<0x400000 and dt.count(bytes.fromhex('d00dfeed'))==1
payload=gz+dt
kernel=st.pack('<II32s',0x58881688,len(payload),b'KERNEL')+b'\xff'*472+payload
header=bytearray(2048)
st.pack_into('<8s10I',header,0,b'ANDROID!',len(kernel),0x40080000,len(rd),0x44000000,0,0x40f00000,0x4e000000,2048,0,0)
cmd=b'bootopt=64S3,32N2,64N2 buildvariant=user rdinit=/init cpuidle.off=1 loglevel=8 panic=0'
header[64:64+len(cmd)]=cmd
header[576:596]=hashlib.sha1(b''.join(x+st.pack('<I',len(x)) for x in [kernel,rd,b''])).digest()
raw=header+kernel+bytes(-len(kernel)%2048)+rd
assert len(raw)<=16777216
p=P('candidate.tmp');p.write_bytes(raw.ljust(16777216,b'\0'))
data=p.read_bytes(); n,addr,m,ra=st.unpack_from('<4I',data,8); start=2048+((n+2047)//2048)*2048
assert st.unpack_from('<II',data,2048)==(0x58881688,n-512)
z=zlib.decompressobj(31);assert z.decompress(data[2560:2048+n])==img and z.eof and z.unused_data==dt
assert data[start:start+m]==rd and not any(data[start+m:])
cp=lzma.decompress(data[start:start+m]);assert cp.startswith(b'070701')
for name in ['init','sbin/adbd','bin/busybox','lib/ld-musl-armhf.so.1']:
 assert subprocess.check_output(['cpio','-i','--quiet','--to-stdout',name],input=cp)==read('root/'+name)
def prop(node,key):return subprocess.check_output(['tools/usr/bin/fdtget','-tx','octave.dtb',node,key],text=True).split()
assert prop('/chosen','linux,initrd-end')==['0',format(ra+m,'x')]
assert prop('/reserved-memory/secmon@43000000','reg')==['0','43000000','0','30000']
cfg=read('out/.config').decode().splitlines();assert all('CONFIG_'+k+'=y' in cfg for k in ['MMC','MMC_BLOCK','MMC_MTK','EFI_PARTITION'])
assert prop('/soc/mmc@11120000','bus-width')==['8']
assert prop('/soc/mmc@11120000','max-frequency')==[format(26000000,'x')]
for k in ['USB_CONFIGFS_F_FS','COMPAT','RD_XZ','DEVTMPFS','USB_MUSB_MEDIATEK','PHY_MTK_TPHY','BINFMT_SCRIPT','BINFMT_ELF','TMPFS']:assert 'CONFIG_'+k+'=y' in cfg,k
assert 'CONFIG_INITRAMFS_FORCE=y' in cfg and 'CONFIG_CMDLINE_FORCE=y' in cfg
assert prop('/chosen','linux,initrd-start')==['0',format(ra,'x')]
assert cp==read('root.cpio') and img.count(cp)==1, 'Missing or duplicate built-in CPIO'
assert b'6.18.65-octave-usb-v13' in img
assert read('init')==read('root/init')
assert len(img)<0x43000000-addr and ra+m<=0x44400000
p.replace('octave-usb-v13.img')
print('PASS image roundtrip, DT, initrd, ABI config, MMC configured',len(img),n,m,len(data),hashlib.sha256(data).hexdigest())
