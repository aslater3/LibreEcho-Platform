"""Exercise the shared Lidar tool on PTYs with loopback-only TCP binding."""
from pathlib import Path
import sys
import tempfile
import subprocess
import shutil

src = Path(__file__).resolve().parents[4]
with tempfile.TemporaryDirectory() as temp:
    d = Path(temp)
    (d/'efr32').mkdir()
    for name in ('test_lidar_efr32.py', 'test_zigbee_tap.py', 'efr32/zigbee_tap.h'):
        shutil.copyfile(src/name,d/name)
    c = (src/'efr32/lidar-efr32.c').read_text()
    if c.count('htonl(INADDR_ANY)') != 1:
        sys.exit('unexpected bridge bind implementation')
    (d/'efr32/lidar-efr32.c').write_text(c.replace('htonl(INADDR_ANY)', 'htonl(INADDR_LOOPBACK)'))
    subprocess.run([sys.executable, '-B', '-m', 'unittest', 'test_lidar_efr32', 'test_zigbee_tap'],
                   check=True, cwd=d, timeout=100)
