"""Offline extraction: this unit's boot_b and its PRQ board only."""
from pathlib import Path as P
import struct,hashlib,re,zlib,os
os.chdir(P(__file__).resolve().parent)
sha=lambda x:hashlib.sha256(x).hexdigest()
with (P(os.environ['OCTAVE_BACKUP'])).open('rb') as f:
 f.seek(117760*512);boot=f.read(32768*512)
assert sha(boot)=='2ce1731b1c890d4dfbb68a3e9fc3cc3c9ccb752f7ae8a55d2ca30885a8f9d26d'
dts=(P(os.environ['OCTAVE_STOCK_DTS'])).read_text()
assert sha(dts.encode())=='73656087ef4b0022ae715ab8d51faca1fffe5358fc30e504a1dc88c5888416f3'
for j,ch in enumerate([0,9,12,13]):
 node=dts.split('thermistor_%d {'%j)[1].split('};')[0]
 for k,v in [('auxadc-channel',ch),('ntc-table',9),('pull-up-resistance',100000),('pull-up-voltage',1800),('over-critical-low',4397119)]:assert int(re.search(k+r' = <(0x\w+)>;',node)[1],16)==v
k=zlib.decompress(boot[2560:],31);tables=[]
for i in range(9):
 off=0xb0a2c0+i*272;tab=list(struct.iter_unpack('<ii',k[off:off+272]));assert tab[0][0]==-40 and tab[13][0]==25;tables.append(tab)
assert tables[6]==tables[8];tab=tables[8];assert tab[0]==(-40,4397119) and tab[13]==(25,100000) and tab[-1]==(125,2522)
assert all(tab[j][0]==-40+5*j and tab[j][1]>tab[j+1][1] for j in range(33))
assert [m.start() for m in re.finditer(re.escape(struct.pack('<ii',-40,4397119)),k)]==[0xb0a920,0xb0ab40]
print('PRQ stock tables 7 and 9 identical, 34 knots; curve SHA256',sha(k[0xb0ab40:0xb0ac50]))
assert sha(k[0xb0ab40:0xb0ac50])=='cf93e52b6b292b068590d28e02eb2645f254301701f655cfa03fd5a16663c678'
P(os.environ['OCTAVE_PRIVATE'],'ntc.h').open('x').write('static const int ohms[] = {'+','.join(str(r) for _,r in tab)+'};\n')