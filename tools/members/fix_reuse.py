"""Mark members whose ticker FMP now uses for a different company: if FMP's symbol-change list shows another
company renamed itself to symbol X on date c, FMP's history for X before c is that company's (e.g. Sovran
Self Storage became LSI in 2016, so LSI Corp, which left in 2014, has no FMP prices). Rows priced by their own
ticker whose membership ended on or before c get fmp '-'. Rows already given an explicit symbol are kept."""
import csv, json, os, sys
REPO = sys.argv[1]; H = os.path.dirname(os.path.abspath(__file__))
took = {}
for x in json.load(open(os.path.join(H, 'dl_fmp/symchg.json'))):
    took.setdefault(x['newSymbol'], []).append((x['date'], x['oldSymbol'], x['companyName']))
# the same company changing its own ticker (checked by hand): keep its prices
SAME = {'AN', 'CAR', 'EHC', 'GGP', 'HSH', 'KDP', 'PALM', 'PTC', 'VIAV', 'BVSN', 'DTV', 'FI', 'TCOM', 'WTW'}
# soxx is not checked here: its symbols were checked against the prices in the fund's own filings
for name in ('sp500', 'dow', 'ndx'):
    fp = os.path.join(REPO, 'data/reference/members', name + '.csv')
    rows = list(csv.DictReader(open(fp)))
    hit = []
    for r in rows:
        if r['ticker'] in SAME and r['fmp'] == '-' and name == 'sp500':
            r['fmp'] = ''   # undo an earlier run of this rule
        if r['fmp'] or not r['removed'] or r['ticker'] in SAME:
            continue
        for c, old, co in took.get(r['ticker'], []):
            if r['removed'] <= c and old not in [x['ticker'] for x in rows if x['ticker'] == old]:
                r['fmp'] = '-'; hit.append(f"{r['ticker']} ({r['added'][:4]}-{r['removed'][:4]}; {co} took it {c[:4]})"); break
    with open(fp, 'w', newline='') as f:
        w = csv.DictWriter(f, ['ticker', 'added', 'removed', 'fmp'], lineterminator='\n'); w.writeheader(); w.writerows(rows)
    print(name, len(hit), hit)
