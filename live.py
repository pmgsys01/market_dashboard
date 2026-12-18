#!/usr/bin/env python3
"""Live values while the market is open: today's scores, breadth and prices, recalculated every 5 minutes.

    python live.py                 # one update, written to data/live/live.json (for the local page)
    python live.py --loop          # every 5 minutes until the market closes
    python live.py --loop --publish --until 13:00   # what the live workflow runs (New York time)

Each update fetches one quote per holding, adds them to the stored daily history in memory as today's
provisional close, and runs the same scoring steps as the daily update. The result is one small file with
today's values only (the latest ones, plus the day's points for the Today chart). It overwrites the previous one: --publish force-pushes it as the only commit on the `live`
branch, so nothing accumulates. data/obs is never written. Once the daily update has stored the final close, the
page uses that and keeps only the 5-minute points, until the next session's first update overwrites the file.
"""
import argparse, concurrent.futures as cf, datetime as dt, json, os, shutil, statistics, subprocess, sys, tempfile, threading, time
from zoneinfo import ZoneInfo

import update
from update import DATA, PIPE, ROOT, log, store

NY = ZoneInfo('America/New_York')
EVERY = 300          # seconds between the starts of two updates
CALL_GAP = 0.21      # seconds between calls (Starter plan: 300 calls/min)
MIN_QUOTED = 0.97    # publish only when at least this share of the holdings has a fresh quote
STEPS = ['dash90', 'export90', 'build_history90', 'build_signals', 'build_scores']
SERIES = {'^VIX': 'vix', 'BTCUSD': 'btc', 'GCUSD': 'gold'}
OUT = os.path.join(DATA, 'live', 'live.json')

_lock, _next = threading.Lock(), [0.0]


def call(path, **params):
    with _lock:
        at = max(time.time(), _next[0])
        _next[0] = at + CALL_GAP
    time.sleep(max(0, at - time.time()))
    return update.get(update.FMP + path, {**params, 'apikey': os.environ['FMP_API_KEY']}, tries=2)


def quote(sym):
    try:
        q = call('quote', symbol=sym)[0]
        return sym, q if q.get('price') and q.get('previousClose') else None
    except Exception as e:  # noqa: BLE001
        # never the URL, which carries the key
        return sym, None if update.VERBOSE is False else log('  no quote', sym, type(e).__name__)


def market_open():
    return bool(call('exchange-market-hours', exchange='NYSE')[0]['isMarketOpen'])


def build(workdir):
    """One update. Returns the live document, or None when today is already in the daily data."""
    today = dt.datetime.now(NY).date().isoformat()
    syms = update.holdings() + list(SERIES)
    with cf.ThreadPoolExecutor(8) as ex:
        q = {s: r for s, r in ex.map(quote, syms) if r}
    asof = dt.datetime.now(dt.timezone.utc)
    close = store.prices('close')
    last = close['SPY'].last_valid_index()
    if last >= today:
        log(f'live: the daily data already has {last}')
        return None
    day = lambda r: dt.datetime.fromtimestamp(r['timestamp'], NY).date().isoformat()
    hold = [s for s in syms if s not in SERIES]
    px = {}
    for s in hold:
        if s not in q or day(q[s]) != today:
            continue
        # today's change on the stored close: FMP's previousClose already allows for a split or dividend going ex today
        old = close[s].get(last) if s in close.columns else None
        px[s] = old * q[s]['price'] / q[s]['previousClose'] if old is not None and old == old else q[s]['price']
    if len(px) < MIN_QUOTED * len(hold) or any(e not in px for e in update.ETFS):
        raise RuntimeError(f'fresh quotes for only {len(px)} of {len(hold)} holdings')
    daily = {SERIES[s]: q[s]['price'] for s in SERIES if s in q and day(q[s]) == today}
    vxn = store.read_daily('vxn')
    if 'vix' in daily and vxn:   # no live source: the last VXN close, moved by the VIX's change today
        daily['vxn'] = vxn[max(vxn)] * q['^VIX']['price'] / q['^VIX']['previousClose']

    # the scoring steps read data/reference and write to work/ and out/ of the folder they run in
    for d in ('work', 'out'):
        os.makedirs(os.path.join(workdir, d), exist_ok=True)
    if not os.path.exists(os.path.join(workdir, 'reference')):
        shutil.copytree(os.path.join(DATA, 'reference'), os.path.join(workdir, 'reference'))
        for name, meta in json.load(open(os.path.join(DATA, 'reference', 'meta.json'))).items():
            json.dump({'rows': [], 'meta': meta}, open(os.path.join(workdir, 'out', name + '.json'), 'w'))
    feed = os.path.join(workdir, 'quotes.json')
    vol = {s: q[s].get('volume') for s in px}
    json.dump({'date': today, 'close': px, 'volume': vol, 'daily': daily}, open(feed, 'w'))
    for s in STEPS:
        r = subprocess.run([sys.executable, os.path.join(PIPE, s + '.py')], cwd=workdir, capture_output=True, text=True,
                           env={**os.environ, 'MHD_LIVE': feed})
        if r.returncode:
            raise RuntimeError(f'{s} failed: {r.stderr[-1500:]}')
    return document(workdir, today, asof, last, daily)


def sigma(scores):
    """The last score's distance from its 1-year average in standard deviations, as export90 computes it, to two
    decimals: the one-decimal value in the history moves in steps over a single day."""
    w = [s for s in scores[-252:] if s is not None]
    if len(w) < 200 or scores[-1] is None:
        return None
    return round((w[-1] - statistics.mean(w)) / statistics.stdev(w), 2)


def document(workdir, today, asof, last, daily):
    """Today's values out of the scoring steps' full outputs."""
    load = lambda n: json.load(open(os.path.join(workdir, 'out', n + '.json')))['rows']
    extra = {k: round(daily[k], 2) for k in ('btc', 'gold') if k in daily}
    hist, overall = load('history'), {}
    for r in hist:   # each tab's rows are in date order
        overall.setdefault(r['view'], []).append(r['Overall'])
    return {'date': today, 'asof': asof.isoformat(timespec='seconds'), 'after': last,
            'history': [{**r, **extra, 'zOverall2': sigma(overall[r['view']])} for r in hist if r['date'] == today],
            'scores': load('scores'),
            'signals': [{'view': r['view'], 'id': r['id'], **{k: r[k][-1] for k in 'svhl' if k in r}} for r in load('signals')]}


def publish(text):
    """Make live.json the only file of the only commit on the live branch."""
    git = lambda *a, stdin=None: subprocess.run(['git', *a], cwd=ROOT, input=stdin, check=True, capture_output=True, text=True,
                                                env={**os.environ, **{f'GIT_{w}_{k}': v for w in ('AUTHOR', 'COMMITTER') for k, v in (
                                                    ('NAME', 'github-actions[bot]'),
                                                    ('EMAIL', '41898282+github-actions[bot]@users.noreply.github.com'))}}).stdout.strip()
    blob = git('hash-object', '-w', '--stdin', stdin=text)
    tree = git('mktree', stdin=f'100644 blob {blob}\tlive.json\n')
    git('push', '-q', '-f', 'origin', git('commit-tree', tree, '-m', 'Live values') + ':refs/heads/live')


def earlier_points(today, pub):
    """Today's points so far, {tab: [[minute, price, b20, b50, overall, overall σ], ...]}: from the last file written here, or,
    when this job has just taken over from another one, from the published file."""
    if os.path.exists(OUT):
        d = json.load(open(OUT))
        if d['date'] == today:
            return d.get('today', {})
    if pub:
        git = lambda *a: subprocess.run(['git', *a], cwd=ROOT, capture_output=True, text=True)
        if git('fetch', '-q', '--depth', '1', 'origin', 'live').returncode == 0:
            d = json.loads(git('show', 'FETCH_HEAD:live.json').stdout or '{}')
            if d.get('date') == today:
                return d.get('today', {})
    return {}


def add_point(doc, before):
    """Append this update to today's points. `minute` is New York time in minutes after midnight."""
    at = dt.datetime.fromisoformat(doc['asof']).astimezone(NY)
    m = at.hour * 60 + at.minute
    doc['today'] = {r['view']: [p for p in before.get(r['view'], []) if p[0] < m]
                    + [[m, r['price'], r['b20'], r['b50'], r['Overall'], r['zOverall2']]] for r in doc['history']}


def once(workdir, pub):
    t = time.time()
    doc = build(workdir)
    if doc is None:
        return False
    try:
        before = earlier_points(doc['date'], pub)
    except Exception as e:  # noqa: BLE001  the latest values matter more than the day's earlier points
        log("!! today's earlier points unavailable:", type(e).__name__)
        before = {}
    add_point(doc, before)
    text = json.dumps(doc, separators=(',', ':'))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT + '.tmp', 'w') as f:
        f.write(text)
    os.replace(OUT + '.tmp', OUT)
    if pub:
        publish(text)
    spy = next(r for r in doc['history'] if r['view'] == 'SPY')
    log(f"live {doc['asof']}: SPY {spy['price']}, overall {spy['Overall']}, {len(text) // 1024} KB, {time.time() - t:.0f}s")
    return True


def loop(workdir, pub, until):
    """From the open to the close (holidays and early closes follow FMP's market hours), or to `until` New York time."""
    now = lambda: dt.datetime.now(NY)
    start = now().replace(hour=9, minute=31, second=0, microsecond=0)
    if now() < start:
        log(f'live: waiting for the open, {(start - now()).seconds // 60} minutes')
        time.sleep((start - now()).total_seconds())
    closed = 0
    while True:
        t = time.time()
        if until and now().strftime('%H:%M') >= until:
            log('live: handing over')
            return
        try:
            is_open = market_open()
        except Exception as e:  # noqa: BLE001
            log('!! market hours unavailable:', type(e).__name__)
            is_open = now().time() < dt.time(16, 0)
        closed = 0 if is_open else closed + 1
        if closed and not (os.path.exists(OUT) and json.load(open(OUT))['date'] == now().date().isoformat()):
            if closed >= 3:   # a holiday, or started after the close
                log('live: the market is closed today')
                return
        else:
            try:
                if not once(workdir, pub):
                    return
                if closed:
                    log('live: closing prices are in')
                    return
            except Exception as e:  # noqa: BLE001
                log('!! live update failed, trying again at the next one:', str(e) or type(e).__name__)
                if closed >= 3:
                    return
        time.sleep(max(5, EVERY - (time.time() - t)))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--loop', action='store_true', help='repeat every 5 minutes until the market closes')
    ap.add_argument('--publish', action='store_true', help='push each update to the live branch')
    ap.add_argument('--until', help='stop at this New York time, HH:MM')
    a = ap.parse_args()
    update.load_env()
    if not os.environ.get('FMP_API_KEY'):
        sys.exit('Set FMP_API_KEY (environment or .env file).')
    with tempfile.TemporaryDirectory() as wd:
        loop(wd, a.publish, a.until) if a.loop else once(wd, a.publish)
