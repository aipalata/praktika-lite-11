"""Create a deterministic submission archive using a strict directory allowlist."""
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent.parent
FILES = ['README.md', '.gitignore', '.vercelignore', '.env.example', '.python-version', 'requirements.txt', 'vercel.json', 'server.py']
DIRS = ['assistant', 'api', 'documents', 'public', 'tests', 'evidence', 'scripts']
output = ROOT / 'dist' / 'praktika-lite-11.zip'
output.parent.mkdir(exist_ok=True)
paths = [ROOT / f for f in FILES]
paths += [p for d in DIRS for p in (ROOT / d).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc']
with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
    for path in sorted(paths):
        archive.write(path, 'praktika-lite-11/' + path.relative_to(ROOT).as_posix())
print(f'{output}\nFiles: {len(paths)}\nBytes: {output.stat().st_size}')
