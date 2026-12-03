"""Run: python3 server.py. No dependency installation required (Python 3.9+)."""
import os
from pathlib import Path
from http.server import ThreadingHTTPServer

for path in [Path('.env'), Path('.env.local')]:
    if path.is_file():
        for line in path.read_text().splitlines():
            if line.strip() and not line.lstrip().startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('\"').strip("'"))

from api.index import handler

if __name__ == '__main__':
    port = int(os.getenv('PORT', '8011'))
    print(f'Практика: http://127.0.0.1:{port}', flush=True)
    ThreadingHTTPServer(('127.0.0.1', port), handler).serve_forever()
