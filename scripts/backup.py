import sqlite3,sys
from pathlib import Path
if len(sys.argv)!=3:raise SystemExit('Usage: python scripts/backup.py SOURCE DESTINATION')
src,dst=map(Path,sys.argv[1:]);
if not src.is_file() or dst.exists():raise SystemExit('Source missing or destination exists')
with sqlite3.connect(src) as a,sqlite3.connect(dst) as b:a.backup(b)
print('Backup created; protect it as sensitive data.')
