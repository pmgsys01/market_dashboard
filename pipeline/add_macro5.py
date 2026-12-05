import json, csv, bisect, datetime as dt
# Output and growth (coincident): real GDP growth, Atlanta Fed GDPNow, industrial production.
# Each figure applies from about the day it was released, so the chart never shows a number early.
D = dt.date.fromisoformat


def qlabel(qe):  # '2026-09-30' -> '2026 Q3'
    return f'{qe[:4]} Q{(int(qe[5:7]) + 2) // 3}'


def qend(start):  # FMP dates quarters by their first day: '2026-07-01' -> '2026-09-30'
    y, m = int(start[:4]), int(start[5:7]) + 2
    nxt = dt.date(y + (m == 12), 1 if m == 12 else m + 1, 1)
    return (nxt - dt.timedelta(days=1)).isoformat()


# Real GDP, % change from the previous quarter at an annual rate (BEA's headline figure).
gdp = {qend(x['date'][:10]): float(x['value']) for x in json.load(open('macro/gdp.json'))}
qs = sorted(gdp)
gdpQ = {q: round(100 * ((gdp[q] / gdp[p]) ** 4 - 1), 2) for p, q in zip(qs, qs[1:])}
# BEA advance-estimate dates from the GDPNow workbook (2011 on, including the 2025 shutdown delays);
# otherwise, or where a listed date is not after the quarter end, the 30th of the month after the quarter.
rel = {q: r for q, r in csv.reader(open('macro/gdp_release.csv')) if r > q}


def gdp_rel(q):
    if q in rel:
        return rel[q]
    d = D(q) + dt.timedelta(days=1)
    return dt.date(d.year, d.month, 30).isoformat()


# Industrial production index (Federal Reserve G.17), % change from a year earlier; released about the 16th of
# the next month (we use the 17th).
ip = {x['date'][:7]: float(x['value']) for x in json.load(open('macro/indpro.json'))}
ipY = {}
for k, v in ip.items():
    p = f'{int(k[:4]) - 1}{k[4:]}'
    if p in ip:
        ipY[k] = round(100 * (v / ip[p] - 1), 2)


def ip_rel(ym):
    y, m = int(ym[:4]), int(ym[5:7])
    y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return f'{y:04d}-{m:02d}-17'


# GDPNow: the latest published nowcast on each day, for the quarter it was forecasting.
now = sorted((d, q, float(v)) for d, q, v in csv.reader(open('macro/gdpnow.csv')) if d[:2] == '20')

S = {
    'gdpQ': sorted((gdp_rel(q), qlabel(q), v) for q, v in gdpQ.items()),
    'ipY': sorted((ip_rel(k), k, v) for k, v in ipY.items()),
    'gnow': [(d, qlabel(q), round(v, 2)) for d, q, v in now],
}
K = {f: [e[0] for e in ev] for f, ev in S.items()}
h = json.load(open('out/history.json'))
for r in h['rows']:
    d = r['date']
    for f, ev in S.items():
        i = bisect.bisect_right(K[f], d) - 1
        ok = i >= 0 and (f != 'gnow' or (D(d) - D(ev[i][0])).days <= 45)  # GDPNow starts Aug 2011
        r[f] = ev[i][2] if ok else None
        r[f + 'M'] = ev[i][1] if ok else None
m = h['meta']
note = (" Output and growth: real GDP growth is BEA's quarter-over-quarter change at an annual rate (FMP realGDP, today's "
        "revised figures), shown from the advance-estimate date (Atlanta Fed's list of BEA release dates from 2011, "
        "else the 30th of the month after the quarter); GDPNow is the Atlanta Fed's nowcast for the quarter being "
        "forecast, each value from the day it was published (Aug 2011 on); industrial production is the Federal "
        "Reserve's index (FMP), % change from a year earlier, shown from the 17th of the next month.")
for e in m:
    if e.get('label', '').lower().startswith('input') and 'Output and growth' not in e['value']:
        e['value'] += note
json.dump(h, open('out/history.json', 'w'), separators=(',', ':'))
x = [r for r in h['rows'] if r['view'] == 'SPY']
for d in ['1991-01-02', '2008-12-01', '2020-08-03', '2025-12-24', x[-1]['date']]:
    r = next(r for r in x if r['date'] >= d)
    print(r['date'], {k: r.get(k) for k in ['gdpQ', 'gdpQM', 'gnow', 'gnowM', 'ipY', 'ipYM']})
