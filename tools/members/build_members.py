"""One-off: build data/reference/members/*.csv (ticker,added,removed,fmp).

sp500: fja05680/sp500 daily snapshots (hist.csv), 1996-01-02 .. last snapshot.
dow:   Wikipedia 'Historical components of the Dow Jones Industrial Average', from the Mar 17, 1997 composition.
ndx, soxx: today's hand-kept lists only (history not built yet): added = list date.
"""
import csv, json, os, sys

REPO = sys.argv[1]
SCR = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(REPO, 'data/reference/members')
os.makedirs(OUT, exist_ok=True)


def write(name, rows, note):
    rows = sorted(rows, key=lambda r: (r[0], r[1]))
    with open(os.path.join(OUT, name + '.csv'), 'w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['ticker', 'added', 'removed', 'fmp'])
        w.writerows(rows)
    print(name, len(rows), 'rows,', sum(1 for r in rows if not r[2]), 'current', note)


# S&P 500
snaps = list(csv.DictReader(open(os.path.join(SCR, 'dl_sp500/hist.csv'))))
runs, open_ = [], {}
prev = set()
for s in snaps:
    cur = {t.replace('.', '-') for t in s['tickers'].split(',') if t}
    for t in cur - prev:
        open_[t] = s['date']
    for t in prev - cur:
        runs.append([t, open_.pop(t), s['date'], ''])
    prev = cur
runs += [[t, a, '', ''] for t, a in open_.items()]
# Renames: a ticker removed the day its new symbol was added (per FMP's symbol-change list) is priced under the
# symbol FMP uses now, following later renames too (CBS -> VIAC -> PARA -> PSKY).
chg = {}
for x in json.load(open(os.path.join(SCR, 'dl_fmp/symchg.json'))):
    chg.setdefault(x['oldSymbol'], []).append((x['date'], x['newSymbol']))
added_on = {}
for r in runs:
    added_on.setdefault(r[1], set()).add(r[0])


def near(a, b, days=31):
    import datetime as dt
    return abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days) <= days


def final(sym, after):
    seen = {sym}
    while True:
        nxt = [n for d, n in chg.get(sym, []) if d >= after and n not in seen]
        if not nxt:
            return sym
        sym = nxt[0]; seen.add(sym)


renamed = []
for r in runs:
    if not r[2]:
        continue
    for d, n in chg.get(r[0], []):
        if near(d, r[2]) and any(n in added_on.get(day, ()) for day in added_on if near(day, r[2], 3)):
            r[3] = final(n, d)
            renamed.append(f'{r[0]}->{r[3]}')
            break
print('renames', len(renamed), renamed)
write('sp500', runs, f'(fja05680 snapshots {snaps[0]["date"]}..{snaps[-1]["date"]})')

# Dow Jones Industrial Average. ticker = symbol at the time; fmp = FMP symbol with its price history, '-' = none.
D0 = '1997-03-17'
dow = [
    # the Mar 17, 1997 composition
    ('ALD', D0, '2008-02-19', 'HON'),    # AlliedSignal, renamed Honeywell Dec 1999
    ('AA', D0, '2013-09-23', 'HWM'),     # old Alcoa; legal successor Arconic -> Howmet
    ('AXP', D0, '', ''), ('BA', D0, '', ''), ('CAT', D0, '', ''), ('KO', D0, '', ''), ('DIS', D0, '', ''),
    ('IBM', D0, '', ''), ('JNJ', D0, '', ''), ('MCD', D0, '', ''), ('MRK', D0, '', ''), ('MMM', D0, '', ''),
    ('PG', D0, '', ''), ('WMT', D0, '', ''),
    ('T', D0, '2004-04-08', '-'),        # AT&T Corp; FMP's T before 2005 is SBC's history
    ('CHV', D0, '1999-11-01', 'CVX'),    # Chevron
    ('DD', D0, '2017-09-01', ''),        # DuPont
    ('DWDP', '2017-09-01', '2019-04-02', 'DD'),  # DowDuPont (renamed DuPont de Nemours, DD)
    ('EK', D0, '2004-04-08', '-'),       # Eastman Kodak (bankrupt 2012)
    ('XON', D0, '2020-08-31', 'XOM'),    # Exxon, ExxonMobil from Nov 1999
    ('GE', D0, '2018-06-26', ''),
    ('GM', D0, '2009-06-08', '-'),       # old General Motors (Motors Liquidation)
    ('GT', D0, '1999-11-01', ''),
    ('HWP', D0, '2013-09-23', 'HPQ'),    # Hewlett-Packard
    ('IP', D0, '2004-04-08', ''),
    ('JPM', D0, '', ''),                 # J.P. Morgan & Co.; FMP's JPM before 2001 is Chase Manhattan's
    ('MO', D0, '2008-02-19', ''),        # Philip Morris, Altria from 2003
    ('S', D0, '1999-11-01', '-'),        # Sears Roebuck
    ('TRV', D0, '2009-06-08', 'C'),      # Travelers Group, Citigroup from Oct 1998
    ('UK', D0, '1999-11-01', '-'),       # Union Carbide
    ('UTX', D0, '2020-08-31', 'RTX'),    # United Technologies, Raytheon Technologies from Apr 2020
    # later changes
    ('MSFT', '1999-11-01', '', ''), ('INTC', '1999-11-01', '2024-11-08', ''), ('HD', '1999-11-01', '', ''),
    ('SBC', '1999-11-01', '2015-03-19', 'T'),   # SBC Communications, AT&T Inc. from 2005
    ('AIG', '2004-04-08', '2008-09-22', ''), ('PFE', '2004-04-08', '2020-08-31', ''),
    ('VZ', '2004-04-08', '2026-06-29', ''),
    ('CVX', '2008-02-19', '', ''), ('BAC', '2008-02-19', '2013-09-23', ''),
    ('KFT', '2008-09-22', '2012-09-24', 'MDLZ'),  # Kraft Foods Inc., renamed Mondelez Oct 2012
    ('TRV', '2009-06-08', '', ''), ('CSCO', '2009-06-08', '', ''),
    ('UNH', '2012-09-24', '', ''),
    ('GS', '2013-09-23', '', ''), ('NKE', '2013-09-23', '', ''), ('V', '2013-09-23', '', ''),
    ('AAPL', '2015-03-19', '', ''),
    ('WBA', '2018-06-26', '2024-02-26', ''),
    ('DOW', '2019-04-02', '2024-11-08', ''),
    ('AMGN', '2020-08-31', '', ''), ('HON', '2020-08-31', '', ''), ('CRM', '2020-08-31', '', ''),
    ('AMZN', '2024-02-26', '', ''), ('NVDA', '2024-11-08', '', ''), ('SHW', '2024-11-08', '', ''),
    ('GOOGL', '2026-06-29', '', ''),
]
write('dow', [list(r) for r in dow], '(Wikipedia, from the Mar 17, 1997 composition)')
cur = sorted(r[0] for r in dow if not r[2])
assert len(cur) == 30, len(cur)
L = json.load(open(os.path.join(REPO, 'data/reference/lists.json')))
print('  dow current vs lists.json dia: added', sorted(set(cur) - set(L['dia'])), 'dropped', sorted(set(L['dia']) - set(cur)))

# Nasdaq-100 and SOXX: today's lists only until their histories are built
LIST_DATE = '2026-11-23'
write('ndx', [[t, LIST_DATE, '', ''] for t in L['qqq'] if t not in ('WBD', 'EA')], '(current list only)')
write('soxx', [[t, LIST_DATE, '', '-' if t in L['no_fmp'] else ''] for t in L['soxx']], '(current list only)')
