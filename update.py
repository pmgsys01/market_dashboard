#!/usr/bin/env python3
"""Incremental data update for the market health dashboard.

Fetches only what is new since the last run, straight from each source's API
(no Claude, no tokens), then rebuilds every output with the pipeline.

    export FMP_API_KEY=...        # or put it in .env as FMP_API_KEY=...
    python update.py              # fetch new data + rebuild
    python update.py --no-fetch   # rebuild only

Outputs land in data/out/ (history.json, scores.json, signals.json).
NOTE: written in a sandbox that could not reach these APIs, so the fetchers
are untested against live responses. Run once with --verbose and check the
log before trusting a scheduled run.
"""
import argparse, csv, datetime as dt, gzip, io, json, os, subprocess, sys, time
import urllib.request, urllib.parse

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, 'data')
PIPE = os.path.join(ROOT, 'pipeline')
STEPS = ['dash90', 'export90', 'build_history90', 'backtest', 'valuation', 'add_valuation',
         'add_macro', 'add_macro2', 'add_macro3', 'add_macro4', 'add_macro5', 'add_labor', 'build_signals', 'build_scores']
FMP = 'https://financialmodelingprep.com/stable/'
UA = {'User-Agent': 'Mozilla/5.0 (market-health-dashboard updater)'}
VERBOSE = False


def log(*a):
    print(*a, flush=True)


def progress(step, i, n, t):
    if VERBOSE:
        log(f'  {step} {i}/{n} {t}')


def load_env():
    p = os.path.join(ROOT, '.env')
    if os.path.exists(p):
        for line in open(p):
            if '=' in line and not line.lstrip().startswith('#'):
                k, v = line.strip().split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"\''))


def get(url, params=None, as_json=True, tries=3):
    if params:
        url += ('&' if '?' in url else '?') + urllib.parse.urlencode(params)
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                b = r.read()
            return json.loads(b) if as_json else b
        except Exception as e:  # noqa: BLE001
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))


_last_call = [0.0]


def fmp(path, **params):
    """FMP call with a gentle rate limit (Starter plan: 300 calls/min)."""
    params['apikey'] = os.environ['FMP_API_KEY']
    wait = 0.21 - (time.time() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.time()
    d = get(FMP + path, params)
    if isinstance(d, dict) and ('Error Message' in d or 'error' in d):
        raise RuntimeError(f'FMP {path} {params.get("symbol", "")}: {d}')
    return d


def iso(d):
    return d.isoformat() if isinstance(d, (dt.date, dt.datetime)) else str(d)[:10]


# ---------------------------------------------------------------- prices
def update_prices():
    import pandas as pd
    cp = os.path.join(DATA, 'store/close.csv.gz')
    vp = os.path.join(DATA, 'store/volume.csv.gz')
    close = pd.read_csv(cp, index_col=0)
    vol = pd.read_csv(vp, index_col=0)
    today = dt.date.today()
    newc, newv, rescaled, failed = {}, {}, [], []
    for i, t in enumerate(close.columns, 1):
        progress('prices', i, len(close.columns), t)
        s = close[t].dropna()
        if s.empty:
            continue
        last = s.index[-1]
        frm = (dt.date.fromisoformat(last) - dt.timedelta(days=10)).isoformat()
        try:
            rows = fmp('historical-price-eod/dividend-adjusted', symbol=t, **{'from': frm, 'to': iso(today)})
        except Exception as e:  # noqa: BLE001
            failed.append(t)
            if VERBOSE:
                log('  price fail', t, e)
            continue
        if not rows:
            continue
        m = {r['date']: r for r in rows}
        # dividends/splits since last run change FMP's adjusted history: rescale ours on the overlap
        overlap = [d for d in m if d in s.index and d <= last]
        if overlap:
            d0 = max(overlap)
            k = m[d0]['adjClose'] / s[d0]
            if abs(k - 1) > 1e-4:
                close[t] = close[t] * k
                rescaled.append((t, round(k, 5)))
        for d, r in m.items():
            if d > last:
                newc.setdefault(d, {})[t] = r['adjClose']
                newv.setdefault(d, {})[t] = r.get('volume')
    if newc:
        add_c = pd.DataFrame.from_dict(newc, orient='index').reindex(columns=close.columns)
        add_v = pd.DataFrame.from_dict(newv, orient='index').reindex(columns=vol.columns)
        # merge, don't replace: a backfill for one ticker must keep the other tickers' values on those dates
        close = add_c.combine_first(close).reindex(columns=close.columns).sort_index()
        vol = add_v.combine_first(vol).reindex(columns=vol.columns).sort_index()
        close.index.name = vol.index.name = 'date'
        close.to_csv(cp, float_format='%.10g')
        vol.to_csv(vp, float_format='%.0f')
    log(f'prices: +{len(newc)} days, {len(rescaled)} rescaled for dividends, {len(failed)} failed {failed[:15]}')


def update_unadjusted_prices():
    """Unadjusted closes (FMP 'light') used for market caps in the valuation panel."""
    import pandas as pd
    p = os.path.join(DATA, 'store/px_unadj.csv.gz')
    px = pd.read_csv(p, index_col=0)
    new = {}
    for i, t in enumerate(px.columns, 1):
        progress('unadjusted prices', i, len(px.columns), t)
        s = px[t].dropna()
        if s.empty:
            continue
        last = s.index[-1]
        try:
            rows = fmp('historical-price-eod/light', symbol=t, **{'from': last, 'to': iso(dt.date.today())})
        except Exception:  # noqa: BLE001
            continue
        for r in rows or []:
            if r['date'] > last and 'price' in r:
                new.setdefault(r['date'], {})[t] = r['price']
    if new:
        add = pd.DataFrame.from_dict(new, orient='index').reindex(columns=px.columns)
        px = add.combine_first(px).reindex(columns=px.columns).sort_index()
        px.index.name = 'date'
        px.to_csv(p, float_format='%.10g')
    log(f'unadjusted prices: +{len(new)} days')


def update_vix_and_indexes():
    p = os.path.join(DATA, 'vix_full.json')
    v = json.load(open(p))  # newest first
    last = v[0]['date']
    rows = fmp('historical-price-eod/light', symbol='^VIX', **{'from': last, 'to': iso(dt.date.today())})
    add = sorted([r for r in rows if r['date'] > last], key=lambda r: r['date'], reverse=True)
    json.dump(add + v, open(p, 'w'))
    log(f'VIX: +{len(add)} days')


def update_income():
    """Pull the latest 8 quarters for every holding; merge by period end date."""
    p = os.path.join(DATA, 'store/income_quarterly.json.gz')
    inc = json.load(gzip.open(p, 'rt'))
    keep = ('date', 'filingDate', 'acceptedDate', 'period', 'fiscalYear', 'reportedCurrency', 'netIncome',
            'revenue', 'weightedAverageShsOutDil', 'weightedAverageShsOut')
    changed = 0
    for i, (t, q) in enumerate(inc.items(), 1):
        progress('quarterly statements', i, len(inc), t)
        try:
            rows = fmp('income-statement', symbol=t, period='quarter', limit=8)
        except Exception:  # noqa: BLE001
            continue
        have = {x['date']: x for x in q}
        for r in rows or []:
            slim = {k: r.get(k) for k in keep if k in r}
            if have.get(r['date']) != slim:
                have[r['date']] = slim
                changed += 1
        inc[t] = sorted(have.values(), key=lambda x: x['date'], reverse=True)
    json.dump(inc, gzip.open(p, 'wt'), separators=(',', ':'))
    log(f'quarterly statements: {changed} new or revised quarters')


# ---------------------------------------------------------------- macro
FULL_STAMP = os.path.join(DATA, 'macro/full_refetch.json')  # {series: 'YYYY-MM' of its last full refetch}
FULL_MACRO = False  # --full-macro: refetch every macro series' whole history now


def econ(name, path, years=2):
    """FMP economic indicator (one call per year; FMP caps each call to about a year).
    Every run refetches the current and previous calendar years, which covers routine revisions.
    Once a month (first run of the month, or with --full-macro) it refetches the series' whole history,
    which picks up annual revisions: GDP's September update, CPI/unemployment/claims seasonal factors,
    the payrolls benchmark. Values are overwritten in place; points FMP doesn't return are kept."""
    fp = os.path.join(DATA, path)
    cur = json.load(open(fp))
    have = {x['date'][:10]: x for x in cur}
    stamps = json.load(open(FULL_STAMP)) if os.path.exists(FULL_STAMP) else {}
    month = dt.date.today().strftime('%Y-%m')
    full = FULL_MACRO or stamps.get(name) != month
    y = dt.date.today().year
    first = int(min(have)[:4]) if full and have else y - years + 1
    changed = added = 0
    for yr in range(first, y + 1):
        for r in fmp('economic-indicators', name=name, **{'from': f'{yr}-01-01', 'to': f'{yr}-12-31'}) or []:
            k = r['date'][:10]
            if k not in have:
                added += 1
            elif float(have[k]['value']) != float(r['value']):
                changed += 1
            have[k] = r
        progress(name, yr - first + 1, y - first + 1, yr)
    out = sorted(have.values(), key=lambda x: x['date'], reverse=True)
    json.dump(out, open(fp, 'w'))
    if full:  # only after every year came back, so a failed run retries the full refetch next time
        stamps[name] = month
        json.dump(stamps, open(FULL_STAMP, 'w'), indent=1, sort_keys=True)
    log(f'{name}: latest {out[0]["date"][:10]}, +{added} new, {changed} revised'
        + (f' (full refetch from {first})' if full else ''))


def update_vxn():
    """Cboe Nasdaq-100 Volatility Index (VXN), full daily history from Sep 2009, used for the QQQ tab's
    volatility signals. Cboe's file is the whole history, so it replaces data/vxn.csv when it is at least as long."""
    b = get('https://cdn.cboe.com/api/global/us_indices/daily_prices/VXN_History.csv', as_json=False).decode()
    rows = [r for r in csv.reader(io.StringIO(b)) if r]
    if not rows or rows[0][:5] != ['DATE', 'OPEN', 'HIGH', 'LOW', 'CLOSE']:
        raise RuntimeError('VXN file layout changed: ' + str(rows[:1]))
    fp = os.path.join(DATA, 'vxn.csv')
    old = sum(1 for _ in open(fp)) if os.path.exists(fp) else 0
    if len(rows) < old:
        raise RuntimeError(f'VXN file shorter than ours ({len(rows)} < {old} lines); kept ours')
    csv.writer(open(fp, 'w', newline='')).writerows(rows)
    log(f'VXN: +{len(rows) - old} days, latest {rows[-1][0]}')


def update_treasury():
    fp = os.path.join(DATA, 'fund/t10.json')
    cur = json.load(open(fp))
    have = {x['date']: x for x in cur}
    last = max(have)
    rows = fmp('treasury-rates', **{'from': last, 'to': iso(dt.date.today())}) or []
    for r in rows:
        have[r['date']] = {'date': r['date'], 'year10': r.get('year10')}
    json.dump(sorted(have.values(), key=lambda x: x['date']), open(fp, 'w'))
    log(f'10y Treasury: +{len([r for r in rows if r["date"] > last])} days')


def update_gold():
    import glob
    have = {}
    for f in glob.glob(os.path.join(DATA, 'macro/gold_*.json')):
        for r in json.load(open(f)):
            have[r['date']] = r
    last = max(have)
    rows = fmp('historical-price-eod/light', symbol='GCUSD', **{'from': last, 'to': iso(dt.date.today())}) or []
    fp = os.path.join(DATA, 'macro/gold_update.json')
    old = json.load(open(fp)) if os.path.exists(fp) else []
    add = [r for r in rows if r['date'] > last]
    json.dump(old + add, open(fp, 'w'))
    log(f'gold: +{len(add)} days')


def update_ppi():
    """FRED PPI final demand (PPIFIS), appended to macro/ppi_src.txt rows 'FD YEAR v1..v12'."""
    b = get('https://fred.stlouisfed.org/graph/fredgraph.csv?id=PPIFIS', as_json=False).decode()
    vals = {}
    for row in csv.reader(io.StringIO(b)):
        if row and row[0][:2] == '20' and row[1] not in ('', '.'):
            vals[row[0][:7]] = float(row[1])
    fp = os.path.join(DATA, 'macro/ppi_src.txt')
    lines = [ln for ln in open(fp).read().splitlines() if not ln.startswith('FD ')]
    years = sorted({k[:4] for k in vals})
    for y in years:
        cells = [f'{vals[f"{y}-{m:02d}"]:g}' if f'{y}-{m:02d}' in vals else 'na' for m in range(1, 13)]
        lines.append(f'FD {y} ' + ' '.join(cells))
    open(fp, 'w').write('\n'.join(lines) + '\n')
    log(f'PPI: latest {max(vals)} (full PPIFIS history refetched)')


def update_cftc():
    """CFTC Traders in Financial Futures, E-mini S&P 500. Refetches the last 26 weeks on every run, so
    corrected reports overwrite the saved ones."""
    fp = os.path.join(DATA, 'macro/cftc_es_clean.csv')
    rows = list(csv.reader(open(fp)))
    head, body = rows[0], {r[0]: r for r in rows[1:]}
    since = (dt.date.fromisoformat(max(body)) - dt.timedelta(weeks=26)).isoformat()
    url = ('https://publicreporting.cftc.gov/resource/gpe5-46if.json?cftc_contract_market_code=13874A'
           f"&$where=report_date_as_yyyy_mm_dd>'{since}T00:00:00'&$order=report_date_as_yyyy_mm_dd&$limit=5000")
    got = get(url.replace(' ', '%20').replace("'", '%27').replace('>', '%3E'))
    added = changed = 0
    for r in got:
        row = [r['report_date_as_yyyy_mm_dd'][:10], r['open_interest_all'], r['lev_money_positions_long'],
               r['lev_money_positions_short'], r['asset_mgr_positions_long'], r['asset_mgr_positions_short']]
        if row[0] not in body:
            added += 1
        elif [float(x) for x in body[row[0]][1:]] != [float(x) for x in row[1:]]:
            changed += 1
        body[row[0]] = row
    w = csv.writer(open(fp, 'w', newline=''))
    w.writerow(head)
    w.writerows(body[k] for k in sorted(body))
    log(f'CFTC: +{added} weeks, {changed} revised (rechecked since {since}), latest {max(body)}')


def update_margin():
    """FINRA margin statistics workbook; needs openpyxl. Falls back silently if the layout changed."""
    import pandas as pd
    url = 'https://www.finra.org/sites/default/files/2021-03/margin-statistics.xlsx'
    try:
        df = pd.read_excel(io.BytesIO(get(url, as_json=False)))
    except Exception as e:  # noqa: BLE001
        log('margin debt: skipped (', e, ') - add the new month to data/macro/margin_raw.txt by hand')
        return
    dcol = next(c for c in df.columns if 'debit' in str(c).lower())
    mcol = df.columns[0]
    fp = os.path.join(DATA, 'macro/margin_raw.txt')
    have = dict(ln.split() for ln in open(fp) if ln.strip())
    added = changed = 0
    span = []
    for _, r in df.iterrows():  # every month in FINRA's workbook overwrites ours, so revisions are picked up
        try:
            k = pd.to_datetime(str(r[mcol])).strftime('%Y-%m')
            v = str(int(float(r[dcol])))
        except Exception:  # noqa: BLE001
            continue
        span.append(k)
        added += k not in have
        changed += k in have and have[k] != v
        have[k] = v
    open(fp, 'w').write(''.join(f'{k} {have[k]}\n' for k in sorted(have)))
    log(f'margin debt: latest {max(have)}, +{added} new, {changed} revised'
        + (f' (workbook covers {min(span)} to {max(span)})' if span else ' (workbook had no rows)'))


def cboe_pc_day(day):
    """Cboe equity-option call and put volume for one day from Cboe's daily market statistics page,
    or None when the page has no data (weekend, holiday, not yet published)."""
    import re
    b = get('https://www.cboe.com/markets/us/options/market-statistics/daily?dt=' + day, as_json=False)
    s = b.decode('utf-8', 'replace').replace('\\"', '"')
    m = re.search(r'"EQUITY OPTIONS":\[\{"name":"VOLUME","call":(\d+),"put":(\d+)', s)
    return (int(m[1]), int(m[2])) if m else None


def update_put_call():
    """Cboe equity put/call volumes, one page per weekday since the last saved day (macro/cboe_equity_pc_clean.csv:
    date,calls,puts). Stops at the first failed request so a gap is never skipped; the next run resumes there."""
    fp = os.path.join(DATA, 'macro/cboe_equity_pc_clean.csv')
    have = {r[0]: r for r in csv.reader(open(fp)) if r and r[0][:2] in ('19', '20')}

    def save():
        w = csv.writer(open(fp, 'w', newline=''))
        w.writerows(have[k] for k in sorted(have))

    d = dt.date.fromisoformat(max(have)) + dt.timedelta(days=1)
    added = 0
    while d <= dt.date.today():
        if d.weekday() < 5:
            day = d.isoformat()
            try:
                v = cboe_pc_day(day)
            except Exception as e:  # noqa: BLE001
                log(f'  put/call: stopped at {day} ({e}); resumes there next run')
                break
            if v and v[0] > 0:
                have[day] = [day, str(v[0]), str(v[1])]
                added += 1
                if VERBOSE:
                    log(f'  put/call {day} {v[1] / v[0]:.2f}')
                if added % 50 == 0:
                    save()
            time.sleep(0.5)
        d += dt.timedelta(days=1)
    save()
    log(f'put/call (Cboe): +{added} days, latest {max(have)}')


def update_naaim():
    """NAAIM Exposure Index from the public embeddable table (about the latest 2.5 years, ~3 months behind).
    Merged into macro/naaim_raw.txt, newest first, as 'MM/DD/YYYY value'."""
    import html, re
    b = get('https://index.naaim.org/embeddable/table', as_json=False).decode('utf-8', 'replace')
    rows = []
    for tr in re.findall(r'<tr[^>]*>(.*?)</tr>', b, re.S):
        cells = [html.unescape(re.sub(r'<[^>]+>', '', c)).strip() for c in re.findall(r'<t[hd][^>]*>(.*?)</t[hd]>', tr, re.S)]
        rows.append(cells)
    if not rows or rows[0][:2] != ['Date', 'NAAIM Number']:
        raise RuntimeError('NAAIM table layout changed: ' + str(rows[:1]))
    fp = os.path.join(DATA, 'macro/naaim_raw.txt')
    have = dict(ln.split() for ln in open(fp) if ln.strip())
    before = set(have)
    for c in rows[1:]:
        if len(c) >= 2 and re.fullmatch(r'\d{2}/\d{2}/\d{4}', c[0]):
            have[c[0]] = f'{float(c[1]):.2f}'
    key = lambda d: d[6:] + d[:2] + d[3:5]
    days = sorted(have, key=key, reverse=True)
    open(fp, 'w').write(''.join(f'{d} {have[d]}\n' for d in days))
    log(f'NAAIM: +{len(set(have) - before)} weeks, latest {days[0]}')


def update_gdpnow():
    """Atlanta Fed GDPNow: every published nowcast since Aug 2011 (archive sheets) plus the current quarter's,
    and BEA's advance-release dates (TrackRecord). Writes macro/gdpnow.csv (date,quarter,nowcast) and
    macro/gdp_release.csv (quarter end,release date)."""
    import pandas as pd
    url = ('https://www.atlantafed.org/-/media/Project/Atlanta/FRBA/Documents/research-and-data/data/gdpnow/'
           'GDPTrackingModelDataAndForecasts.xlsx')
    x = pd.ExcelFile(io.BytesIO(get(url, as_json=False)))
    fp = os.path.join(DATA, 'macro/gdpnow.csv')
    have = {r[0]: r for r in csv.reader(open(fp)) if r and r[0][:2] == '20'} if os.path.exists(fp) else {}
    n0 = len(have)
    for sh in ('TrackingDeepArchives', 'TrackingArchives'):
        d = pd.read_excel(x, sh)
        for _, r in d.dropna(subset=['Forecast Date', 'GDP Nowcast']).iterrows():
            day = pd.Timestamp(r['Forecast Date']).date().isoformat()
            have[day] = [day, pd.Timestamp(r['Quarter being forecasted']).date().isoformat(), f"{float(r['GDP Nowcast']):.4f}"]
    th = pd.read_excel(x, 'TrackingHistory', header=None)
    title = ' '.join(str(v) for v in th.iloc[:3, 0].tolist())
    q = __import__('re').search(r'(\d{4})q([1-4])', title)
    row = th[th.iloc[:, 0].astype(str).str.strip() == 'GDP']
    if q is None or row.empty:
        raise RuntimeError('GDPNow TrackingHistory layout changed')
    qe = pd.Timestamp(year=int(q[1]), month=3 * int(q[2]), day=1) + pd.offsets.MonthEnd(0)
    for c in range(2, th.shape[1]):
        dd, v = th.iloc[0, c], row.iloc[0, c]
        if pd.notna(dd) and pd.notna(v):
            day = pd.Timestamp(dd).date().isoformat()
            have[day] = [day, qe.date().isoformat(), f'{float(v):.4f}']
    w = csv.writer(open(fp, 'w', newline=''))
    w.writerows(have[k] for k in sorted(have))
    tr = pd.read_excel(x, 'TrackRecord').iloc[:, [0, 3]].dropna()
    rel = sorted((pd.Timestamp(a).date().isoformat(), pd.Timestamp(b).date().isoformat()) for a, b in tr.itertuples(index=False))
    csv.writer(open(os.path.join(DATA, 'macro/gdp_release.csv'), 'w', newline='')).writerows(rel)
    log(f'GDPNow: +{len(have) - n0} nowcasts, latest {max(have)} ({have[max(have)][1]}: {float(have[max(have)][2]):.1f}%)')


def fetch_all():
    if not os.environ.get('FMP_API_KEY'):
        sys.exit('Set FMP_API_KEY (environment or .env file).')
    for f in (update_prices, update_unadjusted_prices, update_vix_and_indexes, update_income,
              lambda: econ('federalFunds', 'macro/ff.json'), lambda: econ('CPI', 'fund/cpi.json'),
              lambda: econ('unemploymentRate', 'macro/unrate.json'),
              lambda: econ('totalNonfarmPayroll', 'macro/payems.json'),
              lambda: econ('initialClaims', 'macro/claims.json'),
              lambda: econ('realGDP', 'macro/gdp.json'),
              lambda: econ('industrialProductionTotalIndex', 'macro/indpro.json'),
              update_gdpnow,
              update_vxn, update_treasury, update_gold, update_ppi, update_cftc, update_margin, update_put_call,
              update_naaim):
        try:
            f()
        except Exception as e:  # noqa: BLE001
            log('!!', getattr(f, '__name__', 'step'), 'failed:', e)


def rebuild():
    os.makedirs(os.path.join(DATA, 'work'), exist_ok=True)
    for s in STEPS:
        log('==', s)
        r = subprocess.run([sys.executable, os.path.join(PIPE, s + '.py')], cwd=DATA, capture_output=True, text=True)
        if r.returncode:
            sys.exit(f'{s} failed:\n{r.stderr[-3000:]}')
        if VERBOSE:
            log(r.stdout[-1500:])


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-fetch', action='store_true')
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('--full-macro', action='store_true', help="refetch every macro series' whole history now")
    a = ap.parse_args()
    VERBOSE = a.verbose
    FULL_MACRO = a.full_macro
    load_env()
    if not a.no_fetch:
        fetch_all()
    rebuild()
    log('done: data/out/history.json, scores.json, signals.json')
