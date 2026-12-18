"""The data store: every observation the dashboard uses, as long-format CSV under data/obs/.

    data/obs/
      catalog.csv                  one line per series: id, frequency, source, units, description
      daily/prices/YYYY.csv        date,ticker,close,volume,close_unadj   (close as fetched; see adjustments)
      daily/series/YYYY.csv        date,series,value                      (vix, vxn, ust10y, gold, btc, dxy, wti, brent, natgas, put/call ...)
      weekly/series.csv            date,series,value,released             (claims, CFTC, NAAIM)
      monthly/series.csv           date,series,value,released             (date = YYYY-MM)
      quarterly/series.csv         date,series,value,released             (date = YYYY-Qn)
      quarterly/income/YYYY.csv    quarterly statements, one row per ticker and fiscal quarter
      irregular/gdpnow.csv         published,quarter,value                (every GDPNow nowcast)
      irregular/gdp_advance_release.csv  quarter,released                 (BEA advance-estimate dates)
      adjustments/close.csv        ticker,through,factor                  (dividend/split rescales)

Rules that keep daily git growth small: rows are sorted (date, then series or ticker), numbers are written
in one fixed format, and a file is rewritten only when its content changes, so unchanged lines stay
byte-identical. Values are the latest revised figures; `released` is the date a period's figure was first
published (set once from the rules below, never changed by a revision).

Adjusted close = stored close x every factor logged in adjustments/close.csv whose `through` date is on or
after that day. update.py logs a factor instead of rewriting the ticker's history when FMP's dividend-adjusted
prices change.
"""
import csv, datetime as dt, glob, io, os

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'obs')
D = dt.date.fromisoformat
PRICE_FIELDS = ('close', 'volume', 'close_unadj')
INCOME_FIELDS = ('date', 'ticker', 'filingDate', 'acceptedDate', 'period', 'fiscalYear', 'reportedCurrency',
                 'netIncome', 'revenue', 'weightedAverageShsOutDil', 'weightedAverageShsOut')


def path(*p):
    return os.path.join(DIR, *p)


def num(v):
    """One text form per number: up to 12 significant digits, no trailing '.0' (ints stay ints)."""
    if v is None or v == '':
        return ''
    v = float(v)
    if v != v:  # NaN
        return ''
    return f'{v:.12g}'


def write_if_changed(fp, text):
    """Write only when the content differs; returns True when it did."""
    if os.path.exists(fp) and open(fp, newline='').read() == text:
        return False
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    with open(fp, 'w', newline='') as f:
        f.write(text)
    return True


def to_csv(header, rows):
    b = io.StringIO()
    w = csv.writer(b, lineterminator='\n')
    w.writerow(header)
    w.writerows(rows)
    return b.getvalue()


def read_csv(fp):
    if not os.path.exists(fp):
        return []
    with open(fp, newline='') as f:
        return list(csv.DictReader(f))


# ----------------------------------------------------------------- release dates (first publication)
def _next_month(ym):
    y, m = int(ym[:4]), int(ym[5:7])
    return (y + 1, 1) if m == 12 else (y, m + 1)


def _day_of_next_month(day):
    return lambda ym: '%04d-%02d-%02d' % (*_next_month(ym), day)


def last_day_of_next_month(ym):  # BEA's personal income and outlays (PCE): late in the next month, at most its last day
    y, m = _next_month(ym)
    return (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)).isoformat()


def first_friday_after(ym):  # the jobs report: first Friday of the next month
    d = dt.date(*_next_month(ym), 1)
    while d.weekday() != 4:
        d += dt.timedelta(days=1)
    return d.isoformat()


def _days_after(n):
    return lambda day: (D(day) + dt.timedelta(days=n)).isoformat()


def quarter_end(q):  # '2026-Q3' -> '2026-09-30'
    y, n = int(q[:4]), int(q[6])
    nxt = dt.date(y + (n == 4), 1 if n == 4 else 3 * n + 1, 1)
    return (nxt - dt.timedelta(days=1)).isoformat()


def gdp_released(q):
    """BEA's advance estimate: the Atlanta Fed's list of release dates (2011 on), else the 30th of the month
    after the quarter."""
    qe = quarter_end(q)
    rel = {r['quarter']: r['released'] for r in read_csv(path('irregular', 'gdp_advance_release.csv'))
           if r['released'] > r['quarter']}
    if qe in rel:
        return rel[qe]
    d = D(qe) + dt.timedelta(days=1)
    return dt.date(d.year, d.month, 30).isoformat()


RELEASE = {  # series -> period label -> approximate first-publication date
    'fed_funds': _day_of_next_month(1),      # monthly average, known once the month ends
    'cpi': _day_of_next_month(15), 'ppi_fd': _day_of_next_month(15), 'ppi_fg': _day_of_next_month(15),
    'pce': last_day_of_next_month, 'pce_core': last_day_of_next_month,
    'uranium': _day_of_next_month(15),     # IMF primary commodity prices: monthly averages, mid next month
    'unrate': first_friday_after, 'payrolls': first_friday_after,
    'indpro': _day_of_next_month(17), 'margin_debt': _day_of_next_month(20),
    'claims': _days_after(5),                # week ends Saturday, released the next Thursday
    'naaim': _days_after(1),                 # survey closes Wednesday, published Thursday
    'gdp': gdp_released,
}
for _f in ('oi', 'lev_long', 'lev_short', 'am_long', 'am_short'):
    RELEASE['cftc_' + _f] = _days_after(3)   # positions as of Tuesday, released Friday


# ----------------------------------------------------------------- weekly / monthly / quarterly series
def _series_file(freq):
    return path(freq, 'series.csv')


_cache = {}


def _load_series(freq):
    if freq not in _cache:
        _cache[freq] = {(r['series'], r['date']): r for r in read_csv(_series_file(freq))}
    return _cache[freq]


def read(freq, series, released=False):
    """{period: value}, or {period: (value, released)} with released=True. freq: daily, weekly, monthly, quarterly."""
    if freq == 'daily':
        return read_daily(series)
    out = {}
    for (s, d), r in _load_series(freq).items():
        if s == series and r['value'] != '':
            v = float(r['value'])
            out[d] = (v, r['released']) if released else v
    return dict(sorted(out.items()))


def write(freq, series, values):
    """Merge {period: value} into a weekly/monthly/quarterly series. New periods get their release date from
    RELEASE; revised values keep the release date they already had. Returns (added, revised)."""
    rows = _load_series(freq)
    added = revised = 0
    for d, v in values.items():
        k = (series, d)
        if k not in rows:
            rel = RELEASE[series](d) if series in RELEASE else ''
            rows[k] = {'date': d, 'series': series, 'value': num(v), 'released': rel}
            added += 1
        elif rows[k]['value'] != num(v):
            rows[k]['value'] = num(v)
            revised += 1
    text = to_csv(['date', 'series', 'value', 'released'],
                  [[r['date'], r['series'], r['value'], r['released']] for _, r in
                   sorted(rows.items(), key=lambda kv: (kv[0][1], kv[0][0]))])
    write_if_changed(_series_file(freq), text)
    return added, revised


# ----------------------------------------------------------------- daily series (one file per year)
def live():
    """Today's provisional values while the market is open: {'date', 'close': {ticker: price}, 'volume': {ticker: so far}, 'daily': {series: value}}.
    live.py writes them to a scratch file named by MHD_LIVE and runs the scoring steps on top of the stored data;
    without that variable (every daily run) there are none. They are never written to data/obs."""
    if 'live' not in _cache:
        import json
        fp = os.environ.get('MHD_LIVE')
        _cache['live'] = json.load(open(fp)) if fp else None
    return _cache['live']


def _daily_files():
    return sorted(glob.glob(path('daily', 'series', '[0-9][0-9][0-9][0-9].csv')))


def _load_daily():
    if 'daily' not in _cache:
        rows = {}
        for fp in _daily_files():
            for r in read_csv(fp):
                rows[(r['series'], r['date'])] = r['value']
        for s, v in (live() or {}).get('daily', {}).items():
            rows[(s, live()['date'])] = v
        _cache['daily'] = rows
    return _cache['daily']


def read_daily(series):
    return dict(sorted((d, float(v)) for (s, d), v in _load_daily().items() if s == series and v != ''))


def write_daily(series, values):
    """Merge {date: value} into a daily series; rewrites only the year files that change. Returns (added, revised)."""
    rows = _load_daily()
    added = revised = 0
    years = set()
    for d, v in values.items():
        k, t = (series, d), num(v)
        if t == '':
            continue
        if k not in rows:
            added += 1
        elif rows[k] != t:
            revised += 1
        else:
            continue
        rows[k] = t
        years.add(d[:4])
    for y in years:
        text = to_csv(['date', 'series', 'value'],
                      sorted([d, s, v] for (s, d), v in rows.items() if d[:4] == y))
        write_if_changed(path('daily', 'series', y + '.csv'), text)
    return added, revised


# ----------------------------------------------------------------- daily prices (all tickers, one file per year)
def _price_files():
    return sorted(glob.glob(path('daily', 'prices', '[0-9][0-9][0-9][0-9].csv')))


def read_prices():
    """Long table of every stored price row: DataFrame with date, ticker, close, volume, close_unadj."""
    import pandas as pd
    if 'prices' not in _cache:
        fs = _price_files()
        _cache['prices'] = pd.concat([pd.read_csv(f, dtype={'date': str, 'ticker': str}, keep_default_na=False,
                                                  na_values=['']) for f in fs], ignore_index=True) if fs else \
            pd.DataFrame(columns=['date', 'ticker', *PRICE_FIELDS])
        if live():
            px, vol = live()['close'], live()['volume']
            _cache['prices'] = pd.concat([_cache['prices'], pd.DataFrame(
                {'date': live()['date'], 'ticker': list(px), 'close': list(px.values()),
                 'volume': [vol.get(t) for t in px]})], ignore_index=True)
    return _cache['prices']


def tickers(field='close'):
    """Tickers in their stored order (data/obs/daily/prices/tickers.csv) that have the field."""
    return [r['ticker'] for r in read_csv(path('daily', 'prices', 'tickers.csv')) if r[field] == '1']


def prices(field, adjusted=True):
    """Wide DataFrame (date x ticker) of one price field. For close, adjusted=True applies the logged factors."""
    lt = read_prices()
    w = lt.pivot(index='date', columns='ticker', values=field)
    cols = tickers(field)
    w = w.reindex(columns=cols + [c for c in w.columns if c not in cols])
    w = w.dropna(how='all', axis=1) if field == 'close_unadj' else w
    w.index.name = 'date'
    w.columns.name = None
    if field == 'close' and adjusted:
        for t, adj in adjustments().items():
            if t not in w.columns:
                continue
            f = w[t].copy() * 0 + 1
            for through, k in adj:
                f[f.index <= through] *= k
            w[t] = w[t] * f
    return w


def write_prices(updates):
    """Merge {(date, ticker): {field: value}} into the price files; rewrites only the years that change."""
    import pandas as pd
    if not updates:
        return 0
    lt = read_prices()
    years = sorted({d[:4] for d, _ in updates})
    for y in years:
        fp = path('daily', 'prices', y + '.csv')
        rows = {(r['date'], r['ticker']): r for r in read_csv(fp)}
        for (d, t), vals in updates.items():
            if d[:4] != y:
                continue
            r = rows.setdefault((d, t), {'date': d, 'ticker': t, **{f: '' for f in PRICE_FIELDS}})
            for f, v in vals.items():
                if num(v) != '':
                    r[f] = num(v) if f != 'volume' else '%d' % round(float(v))
        text = to_csv(['date', 'ticker', *PRICE_FIELDS],
                      [[r['date'], r['ticker'], *(r[f] for f in PRICE_FIELDS)] for _, r in sorted(rows.items())])
        write_if_changed(fp, text)
    # new tickers join the end of the stored order
    tk = read_csv(path('daily', 'prices', 'tickers.csv'))
    have = {r['ticker']: r for r in tk}
    for (_, t), vals in updates.items():
        r = have.get(t)
        if r is None:
            r = have[t] = {'ticker': t, **{f: '0' for f in PRICE_FIELDS}}
            tk.append(r)
        for f in vals:
            r[f] = '1'
    write_if_changed(path('daily', 'prices', 'tickers.csv'),
                     to_csv(['ticker', *PRICE_FIELDS], [[r['ticker'], *(r[f] for f in PRICE_FIELDS)] for r in tk]))
    _cache.pop('prices', None)
    return len(updates)


def adjustments():
    """{ticker: [(through, factor), ...]} from adjustments/close.csv."""
    out = {}
    for r in read_csv(path('adjustments', 'close.csv')):
        out.setdefault(r['ticker'], []).append((r['through'], float(r['factor'])))
    return out


def add_adjustments(entries):
    """Append (ticker, through, factor) rescales. Existing lines never change."""
    if not entries:
        return
    fp = path('adjustments', 'close.csv')
    rows = [[r['ticker'], r['through'], r['factor']] for r in read_csv(fp)]
    rows += [[t, d, f'{k:.10g}'] for t, d, k in entries]
    write_if_changed(fp, to_csv(['ticker', 'through', 'factor'], rows))


# ----------------------------------------------------------------- quarterly statements
def read_income():
    """{ticker: [quarter dicts, newest first]} with the FMP field names the valuation step uses."""
    out = {}
    for fp in sorted(glob.glob(path('quarterly', 'income', '[0-9][0-9][0-9][0-9].csv'))):
        for r in read_csv(fp):
            x = {}
            for k in INCOME_FIELDS:
                v = r[k]
                if k == 'ticker':
                    continue
                if k in ('netIncome', 'revenue', 'weightedAverageShsOutDil', 'weightedAverageShsOut'):
                    v = None if v == '' else (int(v) if v.lstrip('-').isdigit() else float(v))
                elif v == '':
                    v = None
                x[k] = v
            out.setdefault(r['ticker'], []).append(x)
    for t in out:
        out[t].sort(key=lambda x: x['date'], reverse=True)
    return out


def write_income(inc):
    """Write {ticker: [quarter dicts]}; one file per calendar year of the quarter's end date."""
    by_year = {}
    for t, qs in inc.items():
        for x in qs:
            row = [x.get(k) if k != 'ticker' else t for k in INCOME_FIELDS]
            row = ['' if v is None else str(v) for v in row]
            by_year.setdefault(x['date'][:4], []).append(row)
    n = 0
    for y, rows in by_year.items():
        rows.sort(key=lambda r: (r[0], r[1]))
        n += write_if_changed(path('quarterly', 'income', y + '.csv'), to_csv(list(INCOME_FIELDS), rows))
    return n


# ----------------------------------------------------------------- GDPNow and BEA release dates
def read_gdpnow():
    """[(published, quarter end, nowcast)] sorted by publication date."""
    return sorted((r['published'], r['quarter'], float(r['value'])) for r in read_csv(path('irregular', 'gdpnow.csv')))


def write_gdpnow(rows):
    """rows: {published: (quarter end, nowcast text)}."""
    write_if_changed(path('irregular', 'gdpnow.csv'),
                     to_csv(['published', 'quarter', 'value'], [[d, *rows[d]] for d in sorted(rows)]))


def write_gdp_release(pairs):
    write_if_changed(path('irregular', 'gdp_advance_release.csv'), to_csv(['quarter', 'released'], sorted(pairs)))


# ----------------------------------------------------------------- configuration and index membership
REF = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'reference')
CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'config.json')


def config():
    """config.json at the repo root: holdings_min_coverage, the index each ETF holds, lookback_days."""
    import json
    return json.load(open(CONFIG))


def members(index):
    """Dated membership of an index, from data/reference/members/<index>.csv:
    [(ticker, added, removed or None, price symbol or None)]. A ticker is a member from `added` up to the day
    before `removed`. The price symbol is the FMP symbol carrying its history (the ticker itself unless the
    file names another, e.g. after a rename); None means FMP has no prices for it."""
    out = []
    for r in read_csv(os.path.join(REF, 'members', index + '.csv')):
        sym = None if r['fmp'] == '-' else (r['fmp'] or r['ticker'])
        out.append((r['ticker'], r['added'], r['removed'] or None, sym))
    return out


def etf_members(etf):
    return members(config()['members'][etf])


def last_price_date(ticker, field='close'):
    """Latest stored date with a value of `field` for one ticker, reading only the newest year files (fast)."""
    for fp in reversed(_price_files()):
        ds = [r['date'] for r in read_csv(fp) if r['ticker'] == ticker and r[field] != '']
        if ds:
            return max(ds)
    return None


def coverage_start(bad, min_dip):
    """Index of the first day signals may use, given a bool array of days below the coverage cutoff: the day
    after the last run of at least `min_dip` days below it (shorter dips, e.g. a few stale prices, don't reset
    the start). None if the latest run of bad days reaches today and is that long."""
    start, run = 0, 0
    for i, b in enumerate(bad):
        run = run + 1 if b else 0
        if run >= min_dip or (b and i < min_dip and run == i + 1):
            start = i + 1
    if start >= len(bad):
        return None
    return start
