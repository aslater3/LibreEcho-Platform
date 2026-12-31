"""Generate only inside an empty private output folder, never in Git."""
import os, uuid, subprocess, sys
from pathlib import Path

if not __debug__:
    raise SystemExit('assertions required')
os.umask(0o077)
d = Path(os.environ['OCTAVE_PRIVATE']).resolve()
if not d.is_absolute() or any((p / '.git').exists() for p in (d, *d.parents)):
    raise SystemExit('use an external directory')
identity = uuid.UUID(Path(os.environ['OCTAVE_DATA_UUID_FILE']).read_text().strip())
if not identity.int:
    raise SystemExit('zero UUID refused')
d.mkdir(mode=0o700)
subprocess.run([sys.executable,Path(__file__).with_name('curve.py')],
               env=dict(os.environ, OCTAVE_PRIVATE=str(d)),check=True,timeout=30)
with (d/'identity.h').open('x') as f:
    print('static const unsigned char uuid[]={' + ','.join(map(str,identity.bytes)) + '};',file=f)
    print('static const char identity[]="octave-prq@1:' + str(identity) + r'\n";',file=f)
