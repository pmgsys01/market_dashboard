#!/usr/bin/env python3
"""Incremental data update for the market health dashboard.

Fetches only what is new since the last run, straight from each source's API
(no Claude, no tokens), then rebuilds every output with the pipeline.

    export FMP_API_KEY=...        # or put it in .env as FMP_API_KEY=...
    python update.py              # fetch new data + rebuild
    python update.py --no-fetch   # rebuild only
    python update.py --probe      # is there new data? (used by the scheduled workflow)

Outputs land in data/out/ (history.json, scores.json, signals.json).
NOTE: written in a sandbox that could not reach these APIs, so the fetchers
are untested against live responses. Run once with --verbose and check the
log before trusting a scheduled run.
"""
import argparse, csv, datetime as dt, io, json, os, re, subprocess, sys, time
import urllib.request, urllib.parse

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, 'data')
PIPE = os.path.join(ROOT, 'pipeline')
sys.path.insert(0, PIPE)
import store  # noqa: E402  data/obs reader and writer, shared with the pipeline
STEPS = ['dash90', 'export90', 'build_history90', 'backtest', 'valuation', 'add_valuation',
         'add_macro', 'add_macro2', 'add_macro3', 'add_macro4', 'add_macro5', 'add_labor', 'build_signals', 'build_scores']
FMP = 'https://financialmodelingprep.com/stable/'
UA = {'User-Agent': 'Mozilla/5.0 (market-health-dashboard updater)'}
VERBOSE = False


def log(*a):
    print(*a, flush=True)


def warn(msg):
    """Log a problem someone should look at, and show it on the GitHub run's summary page."""
    log('!!', msg)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as f:
            f.write(f'**Warning:** {msg}\n\n')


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
def closed_through():
    """Latest date whose US market close (4:00pm New York, plus 10 minutes) has passed. A bar for a later date is
    still forming during the session (FMP serves it with partial volume and the latest trade), so it's never stored."""
    from zoneinfo import ZoneInfo
    now = dt.datetime.now(ZoneInfo('America/New_York'))
    d = now.date() if now.time() >= dt.time(16, 10) else now.date() - dt.timedelta(days=1)
    return d.isoformat()


def factor_after(adj, d):
    """Product of the logged rescale factors that apply to date d (those with through >= d)."""
    f = 1.0
    for through, k in adj:
        if d <= through:
            f *= k
    return f


def update_prices():
    """Dividend-adjusted closes and volume (FMP), appended to data/obs/daily/prices. When FMP's adjusted history
    has changed since the last run (a dividend or split), the ratio is logged once in adjustments/close.csv
    instead of rewriting the ticker's history. The ratio is taken on the day before the last stored day, so a
    revised last close is not mistaken for a dividend. The last stored day is fetched again and corrected when
    FMP's close or volume for it has changed (a bar stored early, before FMP finished the day)."""
    adj = store.prices('close')
    vol = store.prices('volume')
    factors = store.adjustments()
    cut = closed_through()
    updates, rescaled, failed, fixed = {}, [], [], []
    cur = [t for t in holdings() if t in adj.columns]   # former index members are never refetched
    for i, t in enumerate(cur, 1):
        progress('prices', i, len(cur), t)
        s = adj[t].dropna()
        if s.empty:
            continue
        last = s.index[-1]
        frm = (dt.date.fromisoformat(last) - dt.timedelta(days=10)).isoformat()
        try:
            rows = fmp('historical-price-eod/dividend-adjusted', symbol=t, **{'from': frm, 'to': cut})
        except Exception as e:  # noqa: BLE001
            failed.append(t)
            if VERBOSE:
                log('  price fail', t, e)
            continue
        if not rows:
            continue
        m = {r['date']: r for r in rows if r['date'] <= cut}
        overlap = sorted(d for d in m if d in s.index and d <= last)
        k = 1.0
        if overlap:
            d0 = overlap[-2] if len(overlap) > 1 else overlap[-1]
            k = m[d0]['adjClose'] / s[d0]
            if abs(k - 1) > 1e-4:
                rescaled.append((t, last, float(k)))
            else:
                k = 1.0
        for d, r in m.items():
            if d > last:
                updates[(d, t)] = {'close': r['adjClose'], 'volume': r.get('volume')}
        if len(overlap) > 1 and last in m:   # the last stored day, checked against FMP's finished bar
            r, v0 = m[last], vol[t].get(last) if t in vol.columns else None
            moved = abs(r['adjClose'] / (s[last] * k) - 1) > 1e-6
            vmoved = r.get('volume') is not None and v0 == v0 and v0 is not None and abs(r['volume'] - v0) > 0.5
            if moved or vmoved:
                # stored closes are raw; a factor logged through `last` (old or the one just found) applies to it
                f = factor_after(factors.get(t, []), last) * k
                updates[(last, t)] = {'close': r['adjClose'] / f, 'volume': r.get('volume')}
                fixed.append(t)
    store.add_adjustments(rescaled)
    store.write_prices(updates)
    log(f'prices through {cut}: +{len({d for d, t in updates if t not in fixed})} days ({len(updates) - len(fixed)} rows), '
        f'last day corrected for {len(fixed)} {fixed[:10]}, {len(rescaled)} rescaled for dividends '
        f'{[(t, round(float(k), 5)) for t, _, k in rescaled][:10]}, {len(failed)} failed {failed[:15]}')


def update_unadjusted_prices():
    """Unadjusted closes (FMP 'light') used for market caps in the valuation panel."""
    px = store.prices('close_unadj')
    cut = closed_through()
    updates = {}
    cur = [t for t in holdings() if t in px.columns]
    for i, t in enumerate(cur, 1):
        progress('unadjusted prices', i, len(cur), t)
        s = px[t].dropna()
        if s.empty:
            continue
        last = s.index[-1]
        try:
            rows = fmp('historical-price-eod/light', symbol=t, **{'from': last, 'to': cut})
        except Exception:  # noqa: BLE001
            continue
        for r in rows or []:   # the last stored day too, in case it was stored before FMP finished it
            if last <= r['date'] <= cut and 'price' in r and (r['date'] > last or abs(r['price'] - s[last]) > 1e-9):
                updates[(r['date'], t)] = {'close_unadj': r['price']}
    store.write_prices(updates)
    log(f'unadjusted prices through {cut}: {len(updates)} rows added or corrected')


def update_vix_and_indexes():
    last = max(store.read_daily('vix'))
    cut = closed_through()
    rows = fmp('historical-price-eod/light', symbol='^VIX', **{'from': last, 'to': cut}) or []
    added, revised = store.write_daily('vix', {r['date']: r['price'] for r in rows if r['date'] <= cut})
    log(f'VIX: +{added} days, {revised} revised')


def update_income():
    """Pull the latest 8 quarters for every current holding (200 for one whose stored quarters stop over a year
    ago: a former member that came back); merge by period end date."""
    old = iso(dt.date.today() - dt.timedelta(days=365))
    inc = store.read_income()
    keep = INCOME_KEEP
    changed = 0
    cur = [t for t in holdings() if t in inc]
    for i, t in enumerate(cur, 1):
        q = inc[t]
        progress('quarterly statements', i, len(cur), t)
        try:
            rows = fmp('income-statement', symbol=t, period='quarter',
                       limit=8 if q and max(x['date'] for x in q) > old else 200)
        except Exception:  # noqa: BLE001
            continue
        have = {x['date']: x for x in q}
        for r in rows or []:
            slim = {k: r.get(k) for k in keep if k in r}
            if have.get(r['date']) != slim:
                have[r['date']] = slim
                changed += 1
        inc[t] = sorted(have.values(), key=lambda x: x['date'], reverse=True)
    store.write_income(inc)
    log(f'quarterly statements: {changed} new or revised quarters')


# ---------------------------------------------------------------- holdings
ETFS = ['SPY', 'RSP', 'QQQ', 'DIA', 'SOXX', 'IWM']
INCOME_KEEP = ('date', 'filingDate', 'acceptedDate', 'period', 'fiscalYear', 'reportedCurrency', 'netIncome',
               'revenue', 'weightedAverageShsOutDil', 'weightedAverageShsOut')


# ---- member lists, checked against the funds' own published holdings
SSGA = 'https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/holdings-daily-us-en-'
INVESCO = 'https://dng-api.invesco.com/cache/v1/accounts/en_US/shareclasses/%s/holdings/fund?idType=cusip&productType=ETF'
ISHARES = 'https://www.ishares.com/us/products/239705/ishares-semiconductor-etf/latest-holdings.csv'


def ssga_holdings(etf):
    """(as-of date, tickers) from State Street's daily holdings workbook."""
    import openpyxl
    ws = openpyxl.load_workbook(io.BytesIO(get(SSGA + etf.lower() + '.xlsx', as_json=False)), data_only=True).active
    rows = [[str(c).strip() if c is not None else '' for c in r] for r in ws.iter_rows(values_only=True)]
    asof = next(m.group(1) for r in rows for c in r if (m := re.search(r'As of (\d+-\w+-\d{4})', c)))
    h = next(i for i, r in enumerate(rows) if 'Ticker' in r)
    k = rows[h].index('Ticker')
    return dt.datetime.strptime(asof, '%d-%b-%Y').date(), [r[k] for r in rows[h + 1:]]


def invesco_holdings(cusip):
    d = get(INVESCO % cusip)
    return (dt.date.fromisoformat(d['effectiveDate'][:10]),
            [r['ticker'] or '' for r in d['holdings'] if r['securityTypeCode'] in ('COM', 'ADR', 'DRNY', 'REIT')])


def ishares_holdings():
    rows = list(csv.reader(io.StringIO(get(ISHARES, as_json=False).decode('utf-8-sig'))))
    asof = next(r[1] for r in rows if r and r[0].startswith('Fund Holdings as of'))
    h = next(i for i, r in enumerate(rows) if r and r[0] == 'Ticker')
    k = rows[h].index('Asset Class')
    return (dt.datetime.strptime(asof, '%b %d, %Y').date(),
            [r[0] for r in rows[h + 1:] if len(r) > k and r[k] == 'Equity'])


# index: (fewest and most stocks a sound file can list, the funds that hold it)
MEMBER_SOURCES = {
    'sp500': (495, 510, {'SPY': lambda: ssga_holdings('SPY'), 'RSP': lambda: invesco_holdings('46137V357')}),
    'ndx': (98, 106, {'QQQ': lambda: invesco_holdings('46090E103')}),
    'dow': (30, 30, {'DIA': lambda: ssga_holdings('DIA')}),
    'soxx': (27, 35, {'SOXX': ishares_holdings}),
}
MEMBER_FIELDS = ['ticker', 'added', 'removed', 'fmp']


def fund_members(etf, source, lo, hi):
    """(first day the list applies to, set of tickers). A fund trades at the close before an index change takes
    effect, so its holdings as of one day are the members from the next weekday on."""
    asof, raw = source()
    if not 0 <= (dt.date.today() - asof).days <= 7:
        raise ValueError(f'{etf} holdings file is dated {asof}')
    # cash and merger leftovers have no ticker or one with digits (2602335D); share classes are BRK-B in our files
    tick = {re.sub(r'[./ ]', '-', t.strip()) for t in raw}
    tick = {t for t in tick if re.fullmatch(r'[A-Z]+(-[A-Z]+)?', t)}
    if not lo <= len(tick) <= hi:
        raise ValueError(f'{etf} holdings file lists {len(tick)} stocks, expected {lo} to {hi}')
    eff = asof + dt.timedelta(days=1)
    while eff.weekday() > 4:
        eff += dt.timedelta(days=1)
    return iso(eff), tick


def check_index(idx):
    """Compare one index's member file with the funds' holdings and write the changes. Returns a description."""
    lo, hi, funds = MEMBER_SOURCES[idx]
    lists = [fund_members(etf, src, lo, hi) for etf, src in funds.items()]
    eff = max(e for e, _ in lists)
    fp = os.path.join(DATA, 'reference/members', idx + '.csv')
    rows = store.read_csv(fp)
    # the list as of that day, so an older file never undoes a later change
    ours = {r['ticker'] for r in rows if r['added'] <= eff and not (r['removed'] and r['removed'] <= eff)}
    # a change counts only when every fund on the index shows it
    new = set.intersection(*(t for _, t in lists)) - ours
    gone = ours - set.union(*(t for _, t in lists))
    # funds can settle a trade a day or two late: leave a ticker alone for a week after its last change
    week = iso(dt.date.fromisoformat(eff) - dt.timedelta(days=7))
    recent = {r['ticker'] for r in rows if max(r['added'], r['removed']) > week}
    new, gone = sorted(new - recent), sorted(gone - recent)
    if not (new or gone):
        return f'{idx} {len(ours)} unchanged'
    what = f'{idx} from {eff}: added {", ".join(new) or "none"}; removed {", ".join(gone) or "none"}'
    if max(len(new), len(gone)) > max(5, 0.15 * len(ours)) or not lo <= len(ours) + len(new) - len(gone) <= hi:
        raise ValueError(f'too many changes at once, not applied: {what}')
    renamed = {}
    if new and gone:
        try:
            renamed = {r['oldSymbol']: r['newSymbol'] for r in fmp('symbol-change', invalid='false', limit=3000) or []
                       if r['oldSymbol'] in gone and r['newSymbol'] in new}
        except Exception as e:  # noqa: BLE001  without it a rename is one removal and one addition, same prices
            log('  symbol changes unavailable:', e)
    reused = [t for t in new if any(r['ticker'] == t for r in rows)]
    for r in rows:
        if r['ticker'] in gone and not r['removed']:
            r['removed'] = eff
            r['fmp'] = r['fmp'] or renamed.get(r['ticker'], '')
    rows += [{'ticker': t, 'added': eff, 'removed': '', 'fmp': ''} for t in new]
    rows.sort(key=lambda r: (r['ticker'], r['added']))
    store.write_if_changed(fp, store.to_csv(MEMBER_FIELDS, [[r[k] for k in MEMBER_FIELDS] for r in rows]))
    if renamed:
        what += '; renamed ' + ', '.join(f'{a} to {b}' for a, b in renamed.items())
    if reused:
        what += f'; {", ".join(reused)} was a member before (check that it is the same company)'
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as f:
            f.write(f'Member change: {what}\n\n')
    return what


def update_members():
    """Check every index's member list against the funds' published holdings, before any prices are fetched, so a
    new member gets its history in the same run. A list that can't be checked stays as it is, with a warning."""
    for idx in MEMBER_SOURCES:
        try:
            log('members:', check_index(idx))
        except Exception as e:  # noqa: BLE001
            warn(f'member list {idx} not checked, kept as it was: {e!r}')


def holdings():
    """Every ticker the daily updates fetch: today's members of each index in data/reference/members (by the FMP
    symbol that carries their prices) plus the ETFs themselves. Members FMP doesn't carry ('-') are left out.
    A removed member stays for 5 more days, so its last closes as a member are stored."""
    out = list(ETFS)
    keep = iso(dt.date.today() - dt.timedelta(days=5))
    for idx in sorted(set(store.config()['members'].values())):
        for _, _, removed, sym in store.members(idx):
            if (removed is None or removed > keep) and sym and sym not in out:
                out.append(sym)
    return out


def former_windows():
    """{FMP symbol: (from, to)} for former members that aren't current holdings: their membership years plus
    config lookback_days before (for 200-day averages and 52-week highs)."""
    cur, lb, out = set(holdings()), store.config()['lookback_days'], {}
    for idx in sorted(set(store.config()['members'].values())):
        for _, added, removed, sym in store.members(idx):
            if sym and removed and sym not in cur:
                a = (dt.date.fromisoformat(added) - dt.timedelta(days=lb)).isoformat()
                f, t = out.get(sym, (a, removed))
                out[sym] = (min(f, a), max(t, removed))
    return out


def fmp_history(path, t, start='1990-01-01', end=None):
    """Daily history from FMP in 15-year chunks (one call returns at most 5,000 days), finished
    trading days only."""
    end = min(end or '9999', closed_through())
    rows, y0, y1 = {}, int(start[:4]), int(end[:4])
    for y in range(y0, y1 + 1, 15):
        frm, to = max(start, f'{y}-01-01'), min(end, f'{min(y + 14, y1)}-12-31')
        for r in fmp(path, symbol=t, **{'from': frm, 'to': to}) or []:
            rows[r['date']] = r
    return rows


EMPTY = os.path.join(DATA, 'state/fmp_empty.json')   # {field: [former-member symbols FMP returned nothing for]}


def backfill_new_tickers():
    """Tickers the store lacks get their history once: current holdings from 1990, former index members for
    their membership years (former_windows). Dividend-adjusted closes and volume, unadjusted closes, and up to
    200 quarters of statements. After a membership edit this runs once per new symbol; the daily updates then
    carry on for current holdings only."""
    want = {t: ('1990-01-01', None) for t in holdings()}
    for t, w in former_windows().items():
        want.setdefault(t, w)
    have_c, have_u, inc = set(store.tickers('close')), set(store.tickers('close_unadj')), store.read_income()
    # former members FMP had nothing for are recorded in data/state/fmp_empty.json and not asked again
    gone = json.load(open(EMPTY)) if os.path.exists(EMPTY) else {}
    skip = lambda f, t: t in want and want[t][1] is not None and t in gone.get(f, [])
    new_c = [t for t in want if t not in have_c and not skip('close', t)]
    new_u = [t for t in want if t not in have_u and t not in ETFS and not skip('close_unadj', t)]   # for market caps
    new_i = [t for t in want if t not in inc and t not in ETFS and not skip('income', t)]
    if not (new_c or new_u or new_i):
        log('holdings: every index member FMP can price is in the store')
        return
    updates, empty = {}, []
    for i, t in enumerate(new_c, 1):
        progress('backfill prices', i, len(new_c), t)
        rows = fmp_history('historical-price-eod/dividend-adjusted', t, *want[t])
        empty += [] if rows else [t + ' (prices)']
        for d, r in rows.items():
            updates[(d, t)] = {'close': r['adjClose'], 'volume': r.get('volume')}
    for i, t in enumerate(new_u, 1):
        progress('backfill unadjusted prices', i, len(new_u), t)
        rows = fmp_history('historical-price-eod/light', t, *want[t])
        empty += [] if rows else [t + ' (unadjusted)']
        for d, r in rows.items():
            if 'price' in r:
                updates.setdefault((d, t), {})['close_unadj'] = r['price']
    store.write_prices(updates)
    for i, t in enumerate(new_i, 1):
        progress('backfill statements', i, len(new_i), t)
        try:
            rows = fmp('income-statement', symbol=t, period='quarter', limit=200) or []
        except Exception:  # noqa: BLE001
            rows = []
        f, to = want[t]
        rows = [r for r in rows if r.get('date') and f <= r['date'] and (to is None or r['date'] <= to)]
        empty += [] if rows else [t + ' (statements)']
        if rows:
            inc[t] = sorted(({k: r.get(k) for k in INCOME_KEEP if k in r} for r in rows),
                            key=lambda x: x['date'], reverse=True)
    if new_i:
        store.write_income(inc)
    have_c, have_u = set(store.tickers('close')), set(store.tickers('close_unadj'))
    for f, new, have in (('close', new_c, have_c), ('close_unadj', new_u, have_u), ('income', new_i, inc)):
        gone[f] = sorted(set(gone.get(f, [])) | {t for t in new if t not in have and want[t][1] is not None})
    store.write_if_changed(EMPTY, json.dumps(gone, indent=0) + '\n')
    log(f'holdings backfill: prices for {len(new_c)}, unadjusted for {len(new_u)}, statements for {len(new_i)} '
        f'symbols; FMP returned nothing for {len(empty)}' + (f': {empty[:40]}' if VERBOSE else ''))


def check_stale(days=5):
    """Warn about holdings with no close in the last `days` trading days (renamed, delisted, or dropped by FMP):
    edit data/reference/members when one appears. Holdings FMP doesn't carry are checked against reference/skcb.json."""
    close = store.prices('close')
    idx = list(close.index)
    stale = []
    for t in holdings():
        s = close[t].dropna() if t in close.columns else close.iloc[:0, 0]
        if s.empty:
            stale.append(f'{t} (no prices)')
        elif len(idx) - 1 - idx.index(s.index[-1]) >= days:
            stale.append(f'{t} (last {s.index[-1]})')
    sk = json.load(open(os.path.join(DATA, 'reference/skcb.json')))
    for t, rows in sk.items():
        last = max(d for d, _ in rows)
        if len([d for d in idx if d > last]) >= days:
            stale.append(f'{t} (last {last}, reference/skcb.json, updated by hand)')
    if stale:
        warn(f'holdings with no price for {days}+ trading days (check data/reference): ' + ', '.join(stale))
    else:
        log(f'holdings: every holding has a price within the last {days} trading days')


# ---------------------------------------------------------------- macro
FULL_STAMP = os.path.join(DATA, 'state/full_refetch.json')  # {FMP indicator: 'YYYY-MM' of its last full refetch}
FULL_MACRO = False  # --full-macro: refetch every macro series' whole history now


def fmp_period(freq, date):
    """FMP's date for a period -> our label: monthly '2026-10', weekly '2026-11-28', quarterly '2026-Q3'."""
    if freq == 'monthly':
        return date[:7]
    if freq == 'quarterly':  # FMP dates quarters by their first day
        return f'{date[:4]}-Q{(int(date[5:7]) + 2) // 3}'
    return date[:10]


def econ(name, series, freq, years=2):
    """FMP economic indicator (one call per year; FMP caps each call to about a year) into data/obs/<freq>.
    Every run refetches the current and previous calendar years, which covers routine revisions.
    Once a month (first run of the month, or with --full-macro) it refetches the series' whole history,
    which picks up annual revisions: GDP's September update, CPI/unemployment/claims seasonal factors,
    the payrolls benchmark. Values are overwritten in place; periods FMP doesn't return are kept."""
    have = store.read(freq, series)
    stamps = json.load(open(FULL_STAMP)) if os.path.exists(FULL_STAMP) else {}
    month = dt.date.today().strftime('%Y-%m')
    full = FULL_MACRO or stamps.get(name) != month
    y = dt.date.today().year
    first = int(min(have)[:4]) if full and have else y - years + 1
    got = {}
    for yr in range(first, y + 1):
        for r in fmp('economic-indicators', name=name, **{'from': f'{yr}-01-01', 'to': f'{yr}-12-31'}) or []:
            got[fmp_period(freq, r['date'])] = r['value']
        progress(name, yr - first + 1, y - first + 1, yr)
    added, revised = store.write(freq, series, got)
    if full:  # only after every year came back, so a failed run retries the full refetch next time
        stamps[name] = month
        os.makedirs(os.path.dirname(FULL_STAMP), exist_ok=True)
        json.dump(stamps, open(FULL_STAMP, 'w'), indent=1, sort_keys=True)
    log(f'{name}: latest {max(store.read(freq, series))}, +{added} new, {revised} revised'
        + (f' (full refetch from {first})' if full else ''))


def update_vxn():
    """Cboe Nasdaq-100 Volatility Index (VXN), full daily history from Sep 2009, used for the QQQ tab's
    volatility signals. Cboe's file is the whole history; we keep the daily close."""
    b = get('https://cdn.cboe.com/api/global/us_indices/daily_prices/VXN_History.csv', as_json=False).decode()
    rows = [r for r in csv.reader(io.StringIO(b)) if r]
    if not rows or rows[0][:5] != ['DATE', 'OPEN', 'HIGH', 'LOW', 'CLOSE']:
        raise RuntimeError('VXN file layout changed: ' + str(rows[:1]))
    vals = {}
    for r in rows[1:]:
        m, d, y = r[0].split('/')
        vals[f'{y}-{m}-{d}'] = float(r[4])
    old = len(store.read_daily('vxn'))
    if len(vals) < old:
        raise RuntimeError(f'VXN file shorter than ours ({len(vals)} < {old} days); kept ours')
    added, revised = store.write_daily('vxn', vals)
    log(f'VXN: +{added} days, {revised} revised, latest {max(vals)}')


def update_treasury():
    last = max(store.read_daily('ust10y'))
    rows = fmp('treasury-rates', **{'from': last, 'to': iso(dt.date.today())}) or []
    added, revised = store.write_daily('ust10y', {r['date']: r['year10'] for r in rows if r.get('year10') is not None})
    log(f'10y Treasury: +{added} days, {revised} revised')


def update_gold():
    last = max(store.read_daily('gold'))
    rows = fmp('historical-price-eod/light', symbol='GCUSD', **{'from': last, 'to': iso(dt.date.today())}) or []
    added, revised = store.write_daily('gold', {r['date']: r['price'] for r in rows})
    log(f'gold: +{added} days, {revised} revised')


def fmp_daily_closes(symbol, start):
    """{date: close} for an FMP symbol from start to today, fetched in 10-year windows (FMP caps a reply at 5000 rows)."""
    out, a, end = {}, dt.date.fromisoformat(start), dt.date.today()
    while a <= end:
        b = min(end, a.replace(year=a.year + 10) - dt.timedelta(days=1))
        for r in fmp('historical-price-eod/light', symbol=symbol, **{'from': iso(a), 'to': iso(b)}) or []:
            out[r['date']] = r['price']
        a = b + dt.timedelta(days=1)
    return out


def since(series, first, back=7):
    """Where to resume a daily series: a week before its last stored day (to pick up revisions), or first if empty."""
    have = store.read_daily(series)
    return iso(dt.date.fromisoformat(max(have)) - dt.timedelta(days=back)) if have else first


def update_btc():
    """Bitcoin in US dollars (FMP BTCUSD), daily close (00:00 UTC), every calendar day. Starts 2010-07-17, when
    Mt. Gox opened as the first exchange; FMP's earlier values are scattered forum trades."""
    v = fmp_daily_closes('BTCUSD', since('btc', '2010-07-17'))
    added, revised = store.write_daily('btc', {d: x for d, x in v.items() if d >= '2010-07-17'})
    log(f'bitcoin: +{added} days, {revised} revised')


# ICE US Dollar Index (DXY) formula: 50.14348112 x product of each pair's rate raised to its weight.
DXY_W = {'EURUSD': -0.576, 'USDJPY': 0.136, 'GBPUSD': -0.119, 'USDCAD': 0.091, 'USDSEK': 0.042, 'USDCHF': 0.036}


def update_dxy():
    """US Dollar Index computed from FMP's daily rates for its six currencies (FMP Starter can't serve DXY itself).
    Only days when all six pairs have a rate; starts 1999-01-04, when the euro, DXY's largest weight, began."""
    start = since('dxy', '1999-01-04')
    fx = {s: fmp_daily_closes(s, start) for s in DXY_W}
    days = set.intersection(*(set(v) for v in fx.values()))
    vals = {}
    for d in days:
        if d < '1999-01-04' or dt.date.fromisoformat(d).weekday() >= 5:
            continue
        x = 50.14348112
        for s, w in DXY_W.items():
            x *= fx[s][d] ** w
        vals[d] = round(x, 3)
    added, revised = store.write_daily('dxy', vals)
    log(f'US dollar index: +{added} days, {revised} revised')


def update_ppi():
    """FRED PPI final demand (PPIFIS), full history on every run. Finished goods (WPSFD49207, used through
    Oct 2010) no longer changes and is stored as ppi_fg."""
    b = get('https://fred.stlouisfed.org/graph/fredgraph.csv?id=PPIFIS', as_json=False).decode()
    vals = {}
    for row in csv.reader(io.StringIO(b)):
        if row and row[0][:2] == '20' and row[1] not in ('', '.'):
            vals[row[0][:7]] = float(row[1])
    added, revised = store.write('monthly', 'ppi_fd', vals)
    log(f'PPI: latest {max(vals)}, +{added} new, {revised} revised (full PPIFIS history refetched)')


def update_pce():
    """FRED PCE price index (PCEPI) and core PCE, excluding food and energy (PCEPILFE), monthly from 1959, full
    history on every run (BEA revises past months). Each new month counts from the last day of the next month."""
    for fid, name in (('PCEPI', 'pce'), ('PCEPILFE', 'pce_core')):
        b = get('https://fred.stlouisfed.org/graph/fredgraph.csv?id=' + fid, as_json=False).decode()
        vals = {row[0][:7]: float(row[1]) for row in csv.reader(io.StringIO(b))
                if len(row) > 1 and row[0][:4].isdigit() and row[1] not in ('', '.')}
        added, revised = store.write('monthly', name, vals)
        log(f'{fid}: latest {max(vals)}, +{added} new, {revised} revised')


def fred_csv(fid):
    """{date: value} from a FRED series' full CSV ('.' marks a day with no value and is skipped)."""
    b = get('https://fred.stlouisfed.org/graph/fredgraph.csv?id=' + fid, as_json=False).decode()
    return {row[0]: float(row[1]) for row in csv.reader(io.StringIO(b))
            if len(row) > 1 and row[0][:4].isdigit() and row[1] not in ('', '.')}


def update_energy():
    """Oil, natural gas and uranium for the energy panel. FMP Starter serves ICE Brent futures (BZUSD, from
    2006-05-25) but not WTI or natural gas futures, so those come from EIA's daily spot prices via FRED: WTI at
    Cushing (DCOILWTICO, 1986 on) and Henry Hub natural gas (DHHNGSP, 1997 on), full history on every run (EIA
    revises). Uranium: IMF monthly average spot price (FRED PURANUSDM, 1992 on), stored by month."""
    v = fmp_daily_closes('BZUSD', since('brent', '2006-05-25'))
    added, revised = store.write_daily('brent', v)
    log(f'Brent: +{added} days, {revised} revised')
    for fid, name in (('DCOILWTICO', 'wti'), ('DHHNGSP', 'natgas')):
        vals = fred_csv(fid)
        added, revised = store.write_daily(name, vals)
        log(f'{fid}: latest {max(vals)}, +{added} days, {revised} revised')
    vals = {d[:7]: v for d, v in fred_csv('PURANUSDM').items()}
    added, revised = store.write('monthly', 'uranium', vals)
    log(f'PURANUSDM: latest {max(vals)}, +{added} new, {revised} revised')


def update_cftc():
    """CFTC Traders in Financial Futures, E-mini S&P 500. Refetches the last 26 weeks on every run, so
    corrected reports overwrite the saved ones."""
    since = (dt.date.fromisoformat(max(store.read('weekly', 'cftc_oi'))) - dt.timedelta(weeks=26)).isoformat()
    url = ('https://publicreporting.cftc.gov/resource/gpe5-46if.json?cftc_contract_market_code=13874A'
           f"&$where=report_date_as_yyyy_mm_dd>'{since}T00:00:00'&$order=report_date_as_yyyy_mm_dd&$limit=5000")
    got = get(url.replace(' ', '%20').replace("'", '%27').replace('>', '%3E'))
    fields = {'oi': 'open_interest_all', 'lev_long': 'lev_money_positions_long',
              'lev_short': 'lev_money_positions_short', 'am_long': 'asset_mgr_positions_long',
              'am_short': 'asset_mgr_positions_short'}
    added = revised = 0
    for f, src in fields.items():
        a, r = store.write('weekly', 'cftc_' + f, {x['report_date_as_yyyy_mm_dd'][:10]: x[src] for x in got})
        added, revised = max(added, a), revised + r
    log(f'CFTC: +{added} weeks, {revised} values revised (rechecked since {since}), '
        f'latest {max(store.read("weekly", "cftc_oi"))}')


def update_margin():
    """FINRA margin statistics workbook; needs openpyxl. Falls back silently if the layout changed."""
    import pandas as pd
    url = 'https://www.finra.org/sites/default/files/2021-03/margin-statistics.xlsx'
    try:
        df = pd.read_excel(io.BytesIO(get(url, as_json=False)))
    except Exception as e:  # noqa: BLE001
        log('margin debt: skipped (', e, ') - add the new month to data/obs/monthly/series.csv by hand')
        return
    dcol = next(c for c in df.columns if 'debit' in str(c).lower())
    mcol = df.columns[0]
    vals = {}
    for _, r in df.iterrows():  # every month in FINRA's workbook overwrites ours, so revisions are picked up
        try:
            vals[pd.to_datetime(str(r[mcol])).strftime('%Y-%m')] = int(float(r[dcol]))
        except Exception:  # noqa: BLE001
            continue
    added, revised = store.write('monthly', 'margin_debt', vals)
    log(f'margin debt: latest {max(store.read("monthly", "margin_debt"))}, +{added} new, {revised} revised'
        + (f' (workbook covers {min(vals)} to {max(vals)})' if vals else ' (workbook had no rows)'))


# Cboe put/call products: page heading -> series prefix (series <prefix>_calls and <prefix>_puts).
# Equity keeps its original names pc_calls / pc_puts.
PC_KINDS = {'EQUITY OPTIONS': 'pc', 'SUM OF ALL PRODUCTS': 'pc_tot', 'INDEX OPTIONS': 'pc_idx',
            'EXCHANGE TRADED PRODUCTS': 'pc_etp'}
PC_ARCHIVE = {'pc_tot': 'totalpc', 'pc_idx': 'indexpc', 'pc_etp': 'etppc'}   # Cboe's free files, Nov 2006 - Oct 4 2019
PC_PAGES_FROM = '2019-10-07'    # first day on the daily market statistics pages
PC_BACKFILL = 300               # days of total/index/ETP history filled per run until complete


def cboe_pc_day(day):
    """{prefix: (call volume, put volume)} for each Cboe product on one day's market statistics page, or None when
    the page has no data (weekend, holiday, not yet published)."""
    import re
    b = get('https://www.cboe.com/markets/us/options/market-statistics/daily?dt=' + day, as_json=False)
    s = b.decode('utf-8', 'replace').replace('\\"', '"')
    out = {}
    for head, pre in PC_KINDS.items():
        m = re.search(re.escape('"' + head + '"') + r':\[\{"name":"VOLUME","call":(\d+),"put":(\d+)', s)
        if m:
            out[pre] = (int(m[1]), int(m[2]))
    return out if out.get('pc', (0,))[0] > 0 else None


def pc_backfill_left():
    """Trading days since the pages began that still lack total/index/ETP volumes."""
    have = store.read_daily('pc_tot_calls')
    return sorted(d for d in store.read_daily('pc_calls') if d >= PC_PAGES_FROM and d not in have)


def update_put_call():
    """Cboe put/call volumes for equity, total, index and ETP options. Total, index and ETP history to Oct 2019
    comes from Cboe's archive files (loaded once); after that, one daily market statistics page per weekday.
    New days are fetched since the last saved one, stopping at the first failed request so a gap is never
    skipped. Days since Oct 2019 that still lack total/index/ETP are filled PC_BACKFILL per run, newest first."""
    from concurrent.futures import ThreadPoolExecutor
    got = {pre: ({}, {}) for pre in PC_KINDS.values()}

    def keep(day, v):
        for pre, (c, p) in v.items():
            got[pre][0][day], got[pre][1][day] = c, p

    def save():
        for pre, (c, p) in got.items():
            store.write_daily(pre + '_calls', c)
            store.write_daily(pre + '_puts', p)

    for pre, f in PC_ARCHIVE.items():
        if store.read_daily(pre + '_calls'):
            continue
        b = get(f'https://cdn.cboe.com/resources/options/volume_and_call_put_ratios/{f}.csv', as_json=False).decode()
        c, p = {}, {}
        for r in csv.reader(io.StringIO(b)):
            if len(r) >= 3 and r[0].count('/') == 2 and r[1].strip().isdigit():
                m, d, y = r[0].strip().split('/')
                day = f'{y}-{int(m):02d}-{int(d):02d}'
                if day < PC_PAGES_FROM and int(r[1]) > 0:
                    c[day], p[day] = int(r[1]), int(r[2])
        store.write_daily(pre + '_calls', c)
        store.write_daily(pre + '_puts', p)
        log(f'put/call {pre}: {len(c)} days from Cboe archive {f}.csv ({min(c)} to {max(c)})')

    new = 0
    d = dt.date.fromisoformat(max(store.read_daily('pc_calls'))) + dt.timedelta(days=1)
    while d <= dt.date.today():
        if d.weekday() < 5:
            day = d.isoformat()
            try:
                v = cboe_pc_day(day)
            except Exception as e:  # noqa: BLE001
                log(f'  put/call: stopped at {day} ({e}); resumes there next run')
                break
            if v:
                keep(day, v)
                new += 1
                if VERBOSE:
                    log(f'  put/call {day} equity {v["pc"][1] / v["pc"][0]:.2f}')
            time.sleep(0.5)
        d += dt.timedelta(days=1)

    left = pc_backfill_left()
    todo = left[-PC_BACKFILL:]   # newest first, so current readings show from the first run
    if todo:
        def one(day):
            try:
                return day, cboe_pc_day(day)
            except Exception:  # noqa: BLE001
                return day, None
        with ThreadPoolExecutor(4) as ex:
            for day, v in ex.map(one, todo):
                if v and 'pc_tot' in v:
                    keep(day, {k: x for k, x in v.items() if k != 'pc'})
    save()
    log(f'put/call (Cboe): +{new} days, latest {max(store.read_daily("pc_calls"))}; total/index/ETP backfill '
        f'{len(todo)} tried, {len(pc_backfill_left())} days still to fill')


def update_naaim():
    """NAAIM Exposure Index from the public embeddable table (about the latest 2.5 years, ~3 months behind),
    merged into the weekly series naaim (dated by the Wednesday survey)."""
    import html, re
    b = get('https://index.naaim.org/embeddable/table', as_json=False).decode('utf-8', 'replace')
    rows = []
    for tr in re.findall(r'<tr[^>]*>(.*?)</tr>', b, re.S):
        cells = [html.unescape(re.sub(r'<[^>]+>', '', c)).strip() for c in re.findall(r'<t[hd][^>]*>(.*?)</t[hd]>', tr, re.S)]
        rows.append(cells)
    if not rows or rows[0][:2] != ['Date', 'NAAIM Number']:
        raise RuntimeError('NAAIM table layout changed: ' + str(rows[:1]))
    vals = {}
    for c in rows[1:]:
        if len(c) >= 2 and re.fullmatch(r'\d{2}/\d{2}/\d{4}', c[0]):
            vals[f'{c[0][6:]}-{c[0][:2]}-{c[0][3:5]}'] = round(float(c[1]), 2)
    added, revised = store.write('weekly', 'naaim', vals)
    log(f'NAAIM: +{added} weeks, {revised} revised, latest {max(store.read("weekly", "naaim"))}')


def update_gdpnow():
    """Atlanta Fed GDPNow: every published nowcast since Aug 2011 (archive sheets) plus the current quarter's,
    and BEA's advance-release dates (TrackRecord), into data/obs/irregular/."""
    import pandas as pd
    url = ('https://www.atlantafed.org/-/media/Project/Atlanta/FRBA/Documents/research-and-data/data/gdpnow/'
           'GDPTrackingModelDataAndForecasts.xlsx')
    x = pd.ExcelFile(io.BytesIO(get(url, as_json=False)))
    have = {d: (q, f'{v:.4f}') for d, q, v in store.read_gdpnow()}
    n0 = len(have)
    for sh in ('TrackingDeepArchives', 'TrackingArchives'):
        d = pd.read_excel(x, sh)
        for _, r in d.dropna(subset=['Forecast Date', 'GDP Nowcast']).iterrows():
            day = pd.Timestamp(r['Forecast Date']).date().isoformat()
            have[day] = (pd.Timestamp(r['Quarter being forecasted']).date().isoformat(), f"{float(r['GDP Nowcast']):.4f}")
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
            have[day] = (qe.date().isoformat(), f'{float(v):.4f}')
    store.write_gdpnow(have)
    tr = pd.read_excel(x, 'TrackRecord').iloc[:, [0, 3]].dropna()
    store.write_gdp_release(sorted((pd.Timestamp(a).date().isoformat(), pd.Timestamp(b).date().isoformat())
                                   for a, b in tr.itertuples(index=False)))
    d = max(have)
    log(f'GDPNow: +{len(have) - n0} nowcasts, latest {d} ({have[d][0]}: {float(have[d][1]):.1f}%)')


# ---------------------------------------------------------------- schedule support
READY = os.path.join(DATA, 'state/ready.json')   # {trading day: {source: first UTC time the store had it}}
READY_SOURCES = {'prices': lambda: store.last_price_date('SPY'), 'vix': lambda: max(store.read_daily('vix')),
                 'ust10y': lambda: max(store.read_daily('ust10y')), 'put_call': lambda: max(store.read_daily('pc_calls'))}


def probe():
    """Cheap check run before a scheduled update: is there anything to fetch? True when FMP has a newer finished
    SPY bar than the store, when FMP's bar for the store's last day differs from ours (stored before FMP finished
    it), or when a daily source still lags the store's last trading day."""
    have = store.last_price_date('SPY')
    cut = closed_through()
    frm = (dt.date.today() - dt.timedelta(days=10)).isoformat()
    rows = [r for r in fmp('historical-price-eod/dividend-adjusted', symbol='SPY', **{'from': frm}) or [] if r['date'] <= cut]
    fmp_last = max((r['date'] for r in rows), default='')
    ours = next((r for r in store.read_csv(store._price_files()[-1]) if r['ticker'] == 'SPY' and r['date'] == have), None)
    theirs = next((r for r in rows if r['date'] == have), None)
    differs = bool(ours and theirs and (
        abs(theirs['adjClose'] / (float(ours['close']) * factor_after(store.adjustments().get('SPY', []), have)) - 1) > 1e-6
        or (ours['volume'] != '' and theirs.get('volume') is not None and abs(float(ours['volume']) - theirs['volume']) > 0.5)))
    lagging = [k for k, f in READY_SOURCES.items() if k != 'prices' and f() < have]
    if pc_backfill_left():
        lagging.append('put_call backfill')
    new = fmp_last > have or differs or bool(lagging)
    log(f'probe: store has SPY through {have}, FMP through {fmp_last} (closed through {cut})'
        + ('; FMP changed our last day' if differs else '') + f'; lagging {lagging} -> ' + ('update' if new else 'nothing new'))
    return new


def record_ready():
    """Log when each daily source first had the latest trading day (UTC, to the scheduled run that saw it), so
    the schedule can be set to when the data is really there. Keeps the last 60 trading days."""
    day = store.last_price_date('SPY')
    r = json.load(open(READY)) if os.path.exists(READY) else {}
    now = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M')
    for k, f in READY_SOURCES.items():
        for d in sorted(r)[-5:] + [day]:   # also fill in sources that arrived late for recent days
            if f() >= d:
                r.setdefault(d, {}).setdefault(k, now)
    r = {d: r[d] for d in sorted(r)[-60:]}
    store.write_if_changed(READY, json.dumps(r, indent=1, sort_keys=True) + '\n')


def fetch_all():
    if not os.environ.get('FMP_API_KEY'):
        sys.exit('Set FMP_API_KEY (environment or .env file).')
    for f in (update_members, backfill_new_tickers, update_prices, update_unadjusted_prices, update_vix_and_indexes, update_income,
              update_gdpnow,  # before realGDP: new quarters take their release date from BEA's list
              lambda: econ('federalFunds', 'fed_funds', 'monthly'), lambda: econ('CPI', 'cpi', 'monthly'),
              lambda: econ('unemploymentRate', 'unrate', 'monthly'),
              lambda: econ('totalNonfarmPayroll', 'payrolls', 'monthly'),
              lambda: econ('initialClaims', 'claims', 'weekly'),
              lambda: econ('realGDP', 'gdp', 'quarterly'),
              lambda: econ('industrialProductionTotalIndex', 'indpro', 'monthly'),
              update_vxn, update_treasury, update_gold, update_btc, update_dxy, update_energy, update_ppi, update_pce, update_cftc, update_margin, update_put_call,
              update_naaim, check_stale, record_ready):
        try:
            f()
        except Exception as e:  # noqa: BLE001
            log('!!', getattr(f, '__name__', 'step'), 'failed:', e)


def rebuild():
    os.makedirs(os.path.join(DATA, 'work'), exist_ok=True)
    os.makedirs(os.path.join(DATA, 'out'), exist_ok=True)
    # data/out/ is not tracked; build_history90 and build_scores carry the previous build's meta forward,
    # so a fresh checkout starts from the seed in data/reference/meta.json.
    seed = json.load(open(os.path.join(DATA, 'reference', 'meta.json')))
    for name, meta in seed.items():
        f = os.path.join(DATA, 'out', name + '.json')
        if not os.path.exists(f):
            json.dump({'rows': [], 'meta': meta}, open(f, 'w'))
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
    ap.add_argument('--probe', action='store_true', help='only check whether there is new data (sets the new= output in GitHub Actions)')
    a = ap.parse_args()
    VERBOSE = a.verbose
    FULL_MACRO = a.full_macro
    load_env()
    if a.probe:
        new = probe()
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
                f.write(f'new={str(new).lower()}\n')
        sys.exit(0)
    if not a.no_fetch:
        fetch_all()
    rebuild()
    log('done: data/out/history.json, scores.json, signals.json')
