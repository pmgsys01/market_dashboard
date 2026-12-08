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
| `pipeline/store.py` | Reads and writes `data/obs/`; the only code that knows the file layout |
| `data/obs/` | Every observation, as long-format CSV (below). `catalog.csv` lists each series: frequency, source, units, release rule |
| `data/reference/` | Holdings lists (sp500, lists = QQQ/DIA, universe) and SK Hynix / Cerebras prices |
| `data/state/` | `full_refetch.json`: the month each FMP macro series last had its whole history refetched |
| `data/out/` | Outputs the page reads: `history.json`, `scores.json`, `signals.json` |

### Data store (`data/obs/`)

| File | Columns |
|---|---|
| `daily/prices/YYYY.csv` | `date,ticker,close,volume,close_unadj`, 532 tickers from 1990 (`tickers.csv` keeps their order) |
| `adjustments/close.csv` | `ticker,through,factor`: adjusted close = close × every factor whose `through` is on or after the date |
| `daily/series/YYYY.csv` | `date,series,value`: vix, vxn, ust10y, gold, pc_calls, pc_puts, idx_gspc/dji/ixic/rut |
| `weekly/series.csv` | `date,series,value,released`: claims, cftc_*, naaim |
| `monthly/series.csv` | `date,series,value,released` (date `YYYY-MM`): fed_funds, cpi, ppi_fd, ppi_fg, unrate, payrolls, indpro, margin_debt |
| `quarterly/series.csv` | `date,series,value,released` (date `YYYY-Qn`): gdp |
| `quarterly/income/YYYY.csv` | quarterly statements per ticker (FMP field names) |
| `irregular/gdpnow.csv`, `gdp_advance_release.csv` | every GDPNow nowcast; BEA advance-estimate dates |

Rules: values are the latest revised figures, overwritten in place (git history keeps the old ones); `released` is the
first-publication date, set once from the rules in `store.RELEASE`; rows stay sorted and numbers use one format, so a
normal day appends a few hundred lines (about 25 KB). Adding a ticker or a series adds rows, never columns.
When FMP's adjusted prices change for a dividend or split, `update.py` logs one factor line instead of rewriting history.
| `page/artifact_page.html` | The page's source as it runs in the Claude dashboard artifact type |

## Data sources and quirks

- **Prices, statements, VIX, gold, fed funds, CPI, unemployment, payrolls, 10y yield:** Financial Modeling Prep (Starter plan). Starter can't serve ^NDX, ^SOX or ^TNX; batch quotes are blocked. Each economic-indicator call returns about a year.
- **Dividends:** FMP's adjusted history changes whenever a stock pays one. `update.py` compares the day before the last stored day with FMP's current value and logs the ratio in `data/obs/adjustments/close.csv`; stored closes are never rewritten.
- **Survivorship:** breadth and valuation use today's holdings for every past date. RSP and SOXX before launch are equal-weighted survivors.
- **Valuation:** non-USD reporters (TSM, ASML, UMC, ASX, CCEP) and stocks with stale filings are dropped; GOOG, NWS and FOX are excluded so each company counts once.
- **PPI:** FRED PPIFIS (final demand) from Nov 2010, WPSFD49207 (finished goods) before.
- **Release timing:** monthly figures apply from about their release date (CPI/PPI 15th of next month, jobs first Friday, margin debt 20th); CFTC from the Friday after each Tuesday report.
- **Oct 2025:** no CPI or unemployment was published (shutdown); Oct 2026 CPI y/y uses the Sep/Nov 2025 average as its base.
- **Margin debt:** FINRA's margin-statistics.xlsx (history first read via thetrading.tools' copy, last year checked against finra.org).
- **CFTC:** Traders in Financial Futures, E-mini S&P 500 (code 13874A), leveraged funds long − short as % of open interest. Public API: publicreporting.cftc.gov.
- **Labor market:** unemployment rate, nonfarm payrolls and weekly initial claims from FMP (claims from 1989); payrolls shown as a 3-month average change, claims as a 4-week average. The Sahm Rule is computed in `pipeline/add_labor.py` from the revised unemployment rate (3-month average minus the lowest 3-month average of the prior 12 months).
- **Output and growth:** real GDP and industrial production from FMP (from 1989); GDPNow and BEA's advance-release dates from the Atlanta Fed's GDPTrackingModelDataAndForecasts.xlsx (every nowcast since Aug 2011), downloaded on every run.
- **Revisions:** macro values are overwritten with the latest revised figure. FMP series (fed funds, CPI, unemployment, payrolls, claims, GDP, industrial production) refetch the current and previous calendar years on every run, and their whole history on the first run of each month (recorded in `data/state/full_refetch.json`; force it with `--full-macro`), which picks up annual revisions. PPI refetches FRED's full series and margin debt FINRA's whole workbook on every run; CFTC rechecks the last 26 weeks.
- **FRED:** unreachable from some networks (connection resets); only the PPI step depends on it.
- **Put/call:** Cboe equity-option put/call volumes, Nov 2006 on: Cboe's free archive to Oct 2019, then Cboe's daily market statistics page (cboe.com/markets/us/options/market-statistics/daily?dt=YYYY-MM-DD), one page per trading day. `update.py` fetches every weekday since the last saved day and stops at the first failed request, so the next run resumes without leaving a gap.
- **NAAIM:** free public table only (index.naaim.org/embeddable/table: about the latest 2.5 years, ~3 months behind). `update.py` merges new weeks into the `naaim` series on every run, so new readings appear once NAAIM releases them to the free table; older history needs a NAAIM subscription.

## Publishing

The page currently runs inside a Claude "dashboard" artifact, which supplies `dash.data` / `dash.draw` / `dash.calc`,
the theme variables and d3. To publish elsewhere (e.g. GitHub Pages), add a small shim that loads
`data/out/*.json` and provides those three functions, plus the CSS variables.
