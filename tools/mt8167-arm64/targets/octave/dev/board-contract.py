"""Cross-check privately held PRQ evidence. Never opens a live block device."""
import hashlib
import os
from pathlib import Path
import re
import struct
import zlib

if not __debug__:
    raise SystemExit('assertions required')
backup = Path(os.environ['OCTAVE_BACKUP'])
assert backup.is_file() and backup.stat().st_size == 15273600 * 512
with backup.open('rb') as f:
    f.seek(117760 * 512)
    boot = f.read(32768 * 512)
assert hashlib.sha256(boot).hexdigest() == '2ce1731b1c890d4dfbb68a3e9fc3cc3c9ccb752f7ae8a55d2ca30885a8f9d26d'
dts = Path(os.environ['OCTAVE_STOCK_DTS']).read_bytes()
assert hashlib.sha256(dts).hexdigest() == '73656087ef4b0022ae715ab8d51faca1fffe5358fc30e504a1dc88c5888416f3'
dts = dts.decode()
assert 'mediatek,tdm-out-mode = <0x01>;' in dts
pins = dts.split('audiodefault {', 1)[1].split('pinmux = <', 1)[1].split('>', 1)[0]
board = {int(x, 16) >> 8: int(x, 16) & 255 for x in pins.split()}
linux = Path(os.environ['OCTAVE_LINUX'])
header = (linux/'drivers/pinctrl/mediatek/pinctrl-mtk-mt8167.h').read_text()
lines = {}
for block in header.split('MTK_PIN(')[1:]:
    match = re.search(r'PINCTRL_PIN\((\d+),', block)
    assert match
    pin = int(match[1])
    for mode, name in re.findall(r'MTK_FUNCTION\((\d+), "I2S_8CH_(\w+)"', block):
        if board.get(pin) == int(mode):
            assert name not in lines
            lines[name] = pin
assert lines == {'MCK': 67, 'DO3': 69, 'DO2': 70, 'DO1': 71, 'LRCK': 72, 'BCK': 73}
print('Stock pin functions, not electrical evidence:', lines)
image = zlib.decompress(boot[2560:], 31)
base = 0xffffff8008080000
registers = {}
for off in range(0x8206d0, 0x820a80, 16):
    reg, addr = struct.unpack_from('<QQ', image, off)
    if not base <= addr < base + len(image):
        continue
    key = image[addr-base:addr-base+64].split(b'\0')[0]
    if key.startswith(b'AFE_'):
        assert registers.setdefault(key.decode(), reg) == reg
for name, reg in {'HDMI_OUT_CON0': 0x370, 'HDMI_OUT_BASE': 0x374,
                  'HDMI_OUT_CUR': 0x378, 'HDMI_OUT_END': 0x37c,
                  'HDMI_CONN0': 0x390, 'TDM_CON1': 0x548, 'TDM_CON2': 0x54c,
                  'IRQ_CNT5': 0x3bc, 'MEMIF_PBUF_SIZE': 0x3d8}.items():
    assert registers['AFE_'+name] == reg
# Check the distinct stock memory-interface descriptor, not only register strings.
off = 0xb3b7e0
ident, ptr = struct.unpack_from('<I4xQ', image, off-16)
assert ident == 6 and image[ptr-base:ptr-base+5] == b'HDMI\0'
fields = struct.unpack_from('<21i', image, off)
assert fields[:3] == tuple(registers['AFE_HDMI_OUT_'+k] for k in ('BASE','END','CUR'))
assert fields[6] == registers['AFE_IRQ_CNT5'] and fields[12] == 4
assert fields[15] == registers['AFE_MEMIF_PBUF_SIZE'] and fields[16] == 28
assert fields[20] == 16
print('PASS stock HDMI memif: BASE/END/CUR, IRQ5 counter, clear bit 4, format shift 28, alignment 16')
for width in (16, 32):
    for frames in (256, 384):
        nbytes = frames * 6 * width // 8
        assert nbytes % fields[20] == 0
        print('candidate', width, frames, 'bytes', nbytes, 'BCLK at two slots per pin', 48000*2*width)
