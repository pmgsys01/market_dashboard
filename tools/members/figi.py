"""CUSIP -> ticker via OpenFIGI (no key: 25 requests/min, 10 per request) -> dl_sec/figi.json"""
import json, os, time, urllib.request
H = os.path.dirname(os.path.abspath(__file__))
n = json.load(open(os.path.join(H, 'dl_sec/nport.json')))
cus = sorted({h[0] for e in n.values() for v in e.values() for h in v if h[0] and h[0] != '000000000'})
fp = os.path.join(H, 'dl_sec/figi.json')
out = json.load(open(fp)) if os.path.exists(fp) else {}
todo = [c for c in cus if c not in out]
print(len(cus), 'cusips', len(todo), 'to map')
for i in range(0, len(todo), 10):
    batch = todo[i:i + 10]
    body = json.dumps([{'idType': 'ID_CUSIP', 'idValue': c} for c in batch]).encode()
    req = urllib.request.Request('https://api.openfigi.com/v3/mapping', data=body, headers={'Content-Type': 'application/json'})
    r = json.load(urllib.request.urlopen(req, timeout=60))
    for c, x in zip(batch, r):
        rows = x.get('data', [])
        us = [d for d in rows if d.get('exchCode') == 'US'] or rows
        out[c] = [us[0].get('ticker'), us[0].get('name')] if us else None
    json.dump(out, open(fp, 'w'), indent=0)
    time.sleep(2.6)
print('unmapped', [c for c in cus if not out.get(c)])
