import base64
import time
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parents[1]
ref = Path(__file__).resolve().parent / 'assets' / 'avtr1_ref_900x636.png'
b64 = base64.b64encode(ref.read_bytes()).decode('ascii')
payload = {'text': 'Sag mir bitte ganz kurz: Der Video-Test läuft.',
           'reference': 'data:image/png;base64,' + b64}
with httpx.Client(timeout=30.0) as c:
    r = c.post('http://127.0.0.1:8765/api/video', json=payload)
    print('POST', r.status_code, r.text[:300], flush=True)
    r.raise_for_status()
    job = r.json()['job']
    t0 = time.time()
    while True:
        s = c.get(f'http://127.0.0.1:8765/api/video/{job}').json()
        print(round(time.time() - t0, 1), s.get('status'), s.get('progress'), s.get('error', ''), flush=True)
        if s.get('status') in ('done', 'error') or time.time() - t0 > 150:
            print('FINAL', s, flush=True)
            break
        time.sleep(0.7)
