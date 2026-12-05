import json, bisect, datetime as dt
# Labor market (coincident to lagging): nonfarm payrolls (3-month average change), unemployment rate,
# Sahm Rule indicator, initial jobless claims (4-week average). Each figure applies from about its release date.
D = dt.date.fromisoformat


def first_friday_after(ym):  # jobs report: first Friday of the next month
    y, m = int(ym[:4]), int(ym[5:7])
    y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    d = dt.date(y, m, 1)
    while d.weekday() != 4:
        d += dt.timedelta(days=1)
    return d.isoformat()


def prev_month(ym, k=1):
    y, m = int(ym[:4]), int(ym[5:7]) - k
    while m < 1:
        y, m = y - 1, m + 12
    return f'{y:04d}-{m:02d}'


un = {x['date'][:7]: float(x['value']) for x in json.load(open('macro/unrate.json'))}
pe = {x['date'][:7]: float(x['value']) for x in json.load(open('macro/payems.json'))}

# Payrolls: monthly change in jobs (thousands), averaged over the last 3 months.
chg = {k: pe[k] - pe[prev_month(k)] for k in pe if prev_month(k) in pe}
jobs3 = {k: round(sum(chg[prev_month(k, i)] for i in range(3)) / 3) for k in chg
         if all(prev_month(k, i) in chg for i in range(3))}

# Sahm Rule: 3-month average unemployment rate minus its lowest 3-month average over the previous 12 months.
# 0.50 points or more has marked the start of every US recession since 1970. Built from today's revised rates
# (the Fed's real-time version uses the rates as first published).
# Oct 2025 was never published (shutdown): a 3-month window missing a month averages the months it has.
u3 = {}
for k in un:
    w = [un[prev_month(k, i)] for i in range(3) if prev_month(k, i) in un]
    if len(w) >= 2:
        u3[k] = sum(w) / len(w)
sahm = {}
for k in u3:
    prior = [u3[prev_month(k, i)] for i in range(1, 13) if prev_month(k, i) in u3]
    if len(prior) >= 11:
        sahm[k] = round(u3[k] - min(prior), 2)

# Initial jobless claims (weekly, seasonally adjusted), 4-week average; each week (ending Saturday) is
# released the following Thursday.
cl = sorted((x['date'][:10], float(x['value'])) for x in json.load(open('macro/claims.json')))
claims4 = {}
for i in range(3, len(cl)):
    w = cl[i - 3:i + 1]
    if (D(w[-1][0]) - D(w[0][0])).days == 21:  # four consecutive weeks
        claims4[cl[i][0]] = round(sum(v for _, v in w) / 4 / 1000, 1)  # thousands

S = {
    'unr': sorted((first_friday_after(k), k, v) for k, v in un.items()),
    'jobs3': sorted((first_friday_after(k), k, v) for k, v in jobs3.items()),
    'sahm': sorted((first_friday_after(k), k, v) for k, v in sahm.items()),
    'claims4': sorted(((D(k) + dt.timedelta(days=5)).isoformat(), k, v) for k, v in claims4.items()),
}
K = {f: [e[0] for e in ev] for f, ev in S.items()}
h = json.load(open('out/history.json'))
for r in h['rows']:
    d = r['date']
    for f, ev in S.items():
        i = bisect.bisect_right(K[f], d) - 1
        ok = i >= 0 and (D(d) - D(ev[i][0])).days <= 70  # don't carry a reading past a long publication gap
        r[f] = ev[i][2] if ok else None
        r[f + 'M'] = ev[i][1] if ok else None
m = h['meta']
note = (" Labor market: unemployment rate, nonfarm payrolls (monthly change in jobs averaged over 3 months, thousands) "
        "and initial jobless claims (weekly, seasonally adjusted, 4-week average, thousands) are from FMP. The Sahm Rule "
        "indicator is computed here from the unemployment rate: its 3-month average minus the lowest 3-month average of "
        "the previous 12 months; 0.50 or more is the recession signal. Monthly figures apply from the first Friday of the "
        "next month (the jobs report), claims from the Thursday after each week ends. Values are today's revised figures.")
for e in m:
    if e.get('label', '').lower().startswith('input') and 'Labor market:' not in e['value']:
        e['value'] += note
json.dump(h, open('out/history.json', 'w'), separators=(',', ':'))
x = [r for r in h['rows'] if r['view'] == 'SPY']
for d in ['1991-01-02', '2001-04-02', '2008-06-02', '2020-04-20', '2024-08-05', x[-1]['date']]:
    r = next(r for r in x if r['date'] >= d)
    print(r['date'], {k: r.get(k) for k in ['unr', 'unrM', 'jobs3', 'jobs3M', 'sahm', 'sahmM', 'claims4', 'claims4M']})
