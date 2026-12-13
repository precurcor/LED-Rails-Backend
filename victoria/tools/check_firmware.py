"""Compare the tracked PlatformIO inputs with a second checkout, without reading private settings."""
from pathlib import Path
import sys
root=Path(__file__).resolve().parents[1]/'firmware'
other=Path(sys.argv[1]).resolve()
if other==root:raise SystemExit('Choose the separate firmware checkout')
files=['platformio.ini','GPIO-map.csv']
for sub in ['src','include']:
    files.extend(f.relative_to(root) for f in (root/sub).rglob('*') if f.is_file() and f.name!='Local.h')
for name in files:
    first=(root/name).read_bytes().replace(b'\r\n',b'\n')
    if not (other/name).is_file() or first!=(other/name).read_bytes().replace(b'\r\n',b'\n'):
        raise SystemExit('Check '+str(name))
print('PASS',len(files),'matching controller project files')
