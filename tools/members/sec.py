"""Cached SEC EDGAR fetcher (User-Agent from SEC_USER_AGENT; <= 5 requests/s)."""
import hashlib, os, time, urllib.request
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sec_cache')
UA = os.environ['SEC_USER_AGENT']   # SEC requires a name and contact email, e.g. 'my-project me@example.com'
_last = [0.0]
def get(url):
    fp = os.path.join(CACHE, hashlib.sha1(url.encode()).hexdigest())
    if os.path.exists(fp):
        return open(fp, 'rb').read()
    for i in range(4):
        w = 0.2 - (time.time() - _last[0])
        if w > 0: time.sleep(w)
        _last[0] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=120) as r:
                b = r.read()
            open(fp, 'wb').write(b)
            return b
        except Exception as e:
            if i == 3: raise
            time.sleep(3 * (i + 1))
