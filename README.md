# Market health dashboard

Daily scorecard for SPY, RSP, SOXX, QQQ and DIA: trend, breadth and momentum scores (0–100) with their σ,
"where we are" quadrant charts, $1M backtests, holdings valuation (CAPE / P/S with percentile bands),
macro (fed funds, gold, CPI, PPI), labor market (payrolls, unemployment, Sahm Rule, jobless claims),
output and growth (real GDP, GDPNow, industrial production), leverage (FINRA margin debt, CFTC hedge-fund futures positioning)
and sentiment (put/call, NAAIM). History back to 1991.

Live page (Claude artifact): https://claude.ai/artifact/A9mV6H8Dvwqox3xWcAuAz9

## Update

```bash
pip install -r requirements.txt
cp .env.example .env          # add your FMP API key
python update.py              # fetch only what's new, then rebuild data/out/*
python update.py --no-fetch   # rebuild from what's already in data/
```

`update.py` talks to each source directly, so routine updates use no Claude tokens.
The fetchers were written in a sandbox without internet access to these APIs: run once with
`--verbose` and check the log before scheduling it.

## Scheduled updates (GitHub Actions)

`.github/workflows/update.yml` runs Mon–Fri at 22:30 UTC (or by hand from the Actions tab): it runs
`update.py`, builds `site/index.html` with `site/build.py`, and force-pushes the page and
`data/out/{history,scores,signals}.json` to the `gh-pages` branch, which GitHub Pages serves.
It needs a repository secret `FMP_API_KEY`. The fetched data is carried between runs in the
Actions cache, not committed; when the cache is missing or older than the committed `data/`,
the run starts from the committed data and catches up.

## Layout

| Path | What |
|---|---|
| `update.py` | Incremental fetch + rebuild |
| `pipeline/` | Build steps, run in this order from `data/`: dash90 → export90 → build_history90 → backtest → valuation → add_valuation → add_macro → add_macro2 → add_macro3 → add_macro4 → add_macro5 → add_labor → build_signals → build_scores |
| `data/store/close.csv.gz`, `volume.csv.gz` | Dividend-adjusted daily close and volume, 532 tickers, 1990 → (FMP) |
| `data/store/px_unadj.csv.gz` | Unadjusted closes for market caps (FMP "light") |
| `data/store/income_quarterly.json.gz` | Quarterly net income, revenue, diluted shares, filing dates (FMP) |
| `data/proxy/IDX_*.json` | ^GSPC, ^DJI, ^IXIC, ^RUT, ^VIX used before each ETF existed |
| `data/fund/` | CPI index, 10-year Treasury yield |
| `data/macro/` | Fed funds, gold, unemployment, payrolls, initial claims, PPI, real GDP, industrial production, GDPNow (+ BEA release dates), margin debt, CFTC, Cboe put/call, NAAIM |
| `data/*.json` | Holdings lists (sp500, lists = QQQ/DIA, universe), VIX history, proxy start dates |
| `data/out/` | Outputs the page reads: `history.json`, `scores.json`, `signals.json` |
| `page/artifact_page.html` | The page's source as it runs in the Claude dashboard artifact type |

## Data sources and quirks

- **Prices, statements, VIX, gold, fed funds, CPI, unemployment, payrolls, 10y yield:** Financial Modeling Prep (Starter plan). Starter can't serve ^NDX, ^SOX or ^TNX; batch quotes are blocked. Each economic-indicator call returns about a year.
- **Dividends:** adjusted history changes whenever a stock pays one. `update.py` rescales the stored history on the overlapping date.
- **Survivorship:** breadth and valuation use today's holdings for every past date. RSP and SOXX before launch are equal-weighted survivors.
- **Valuation:** non-USD reporters (TSM, ASML, UMC, ASX, CCEP) and stocks with stale filings are dropped; GOOG, NWS and FOX are excluded so each company counts once.
- **PPI:** FRED PPIFIS (final demand) from Nov 2010, WPSFD49207 (finished goods) before.
- **Release timing:** monthly figures apply from about their release date (CPI/PPI 15th of next month, jobs first Friday, margin debt 20th); CFTC from the Friday after each Tuesday report.
- **Oct 2025:** no CPI or unemployment was published (shutdown); Oct 2026 CPI y/y uses the Sep/Nov 2025 average as its base.
- **Margin debt:** FINRA's margin-statistics.xlsx (history first read via thetrading.tools' copy, last year checked against finra.org).
- **CFTC:** Traders in Financial Futures, E-mini S&P 500 (code 13874A), leveraged funds long − short as % of open interest. Public API: publicreporting.cftc.gov.
- **Labor market:** unemployment rate, nonfarm payrolls and weekly initial claims from FMP (claims from 1989); payrolls shown as a 3-month average change, claims as a 4-week average. The Sahm Rule is computed in `pipeline/add_labor.py` from the revised unemployment rate (3-month average minus the lowest 3-month average of the prior 12 months).
- **Output and growth:** real GDP and industrial production from FMP (from 1989); GDPNow and BEA's advance-release dates from the Atlanta Fed's GDPTrackingModelDataAndForecasts.xlsx (every nowcast since Aug 2011), downloaded on every run.
- **Revisions:** macro values are overwritten with the latest revised figure. FMP series (fed funds, CPI, unemployment, payrolls, claims, GDP, industrial production) refetch the current and previous calendar years on every run, and their whole history on the first run of each month (recorded in `data/macro/full_refetch.json`; force it with `--full-macro`), which picks up annual revisions. PPI refetches FRED's full series and margin debt FINRA's whole workbook on every run; CFTC rechecks the last 26 weeks.
- **FRED:** unreachable from some networks (connection resets); only the PPI step depends on it.
- **Put/call:** Cboe equity-option put/call volumes, Nov 2006 on: Cboe's free archive to Oct 2019, then Cboe's daily market statistics page (cboe.com/markets/us/options/market-statistics/daily?dt=YYYY-MM-DD), one page per trading day. `update.py` fetches every weekday since the last saved day and stops at the first failed request, so the next run resumes without leaving a gap.
- **NAAIM:** free public table only (index.naaim.org/embeddable/table: about the latest 2.5 years, ~3 months behind). `update.py` merges new weeks into `data/macro/naaim_raw.txt` on every run, so new readings appear once NAAIM releases them to the free table; older history needs a NAAIM subscription.

## Publishing

The page currently runs inside a Claude "dashboard" artifact, which supplies `dash.data` / `dash.draw` / `dash.calc`,
the theme variables and d3. To publish elsewhere (e.g. GitHub Pages), add a small shim that loads
`data/out/*.json` and provides those three functions, plus the CSS variables.
