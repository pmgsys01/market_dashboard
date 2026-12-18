# Market health dashboard

Daily scorecard for SPY, RSP, SOXX, QQQ and DIA: trend, breadth and momentum scores (0–100) with their σ,
"where we are" quadrant charts, $1M backtests, holdings valuation (CAPE / P/S with percentile bands),
macro (fed funds, gold, bitcoin, the US dollar index, oil, natural gas, uranium, CPI, PPI, PCE), labor market (payrolls, unemployment, Sahm Rule, jobless claims),
output and growth (real GDP, GDPNow, industrial production), leverage (FINRA margin debt, CFTC hedge-fund futures positioning)
and sentiment (put/call, NAAIM). Each ETF's history starts the day it launched.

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

`.github/workflows/update.yml` runs on weekdays from the 1pm Pacific close. A quick probe (`update.py --probe`,
no installs) runs every 20 minutes from 20:07 to 23:47 UTC: as soon as FMP has the day's close, or a daily source
(VIX, 10-year yield, Cboe put/call) still lags, the run fetches, rebuilds, commits `data/obs` and `data/state` to
`main` as "Data through YYYY-MM-DD", and publishes the page and `data/out/{history,scores,signals}.json` to the
`gh-pages` branch, which GitHub Pages serves. Two more runs at 01:37 and 04:37 UTC pick up sources published
late. `data/state/ready.json` records when each source first had each day, to set the schedule to when the
data is really there. Run it by hand from the Actions tab (tick *force* to update even when the probe finds
nothing). It needs a repository secret `FMP_API_KEY`.

**One copy of the data.** The repo on GitHub is the only place daily data is written, and both pages read the
same published files: GitHub Pages reads its own `data/out/`, and a local copy of `site/index.html` loads them
from `https://pmgsys01.github.io/market_dashboard/data/out/`. Add `?data=local` to the local page's URL to read
a local build (`data/out/`, not tracked in git) instead, for testing pipeline changes before they ship.

Working rules:
- Run `git pull` before local work: the workflow commits to `main` every weekday.
- Don't commit data from local fetches; the workflow is the only writer of daily data. A data format change is
  one commit with the code and the converted data together; the next run carries on from it.
- `python update.py --no-fetch` rebuilds `data/out/` locally for testing.

## Live values while the market is open

`.github/workflows/live.yml` runs `live.py` from 9:31am to just after 4pm New York time (6:31am to 1pm Pacific), weekdays:

- **Every 5 minutes:** one FMP quote per holding (about 530, 2 minutes at the plan's 300 calls a minute), added in memory to the stored history as today's provisional close, then the daily scoring steps. A full update takes about 2 minutes 10 seconds.
- **Live:** ETF prices, bitcoin, gold, breadth, trend and momentum. The up-volume signal uses today's share so far, weighted like an average full day. VXN has no live source, so its last close is moved by the VIX's change today. Valuation and the other panels keep their last daily value.
- **Today chart:** each update also adds one point per tab (price, 20- and 50-day breadth, overall score and its σ) to the same file, about 79 by the close. They stay until the next session replaces them.
- **Storage:** one file of about 50 KB, `live.json`, overwritten each time as the only commit on the `live` branch. `data/obs` is never touched. Once the daily data has that day, the page uses only the file's 5-minute points, for the Today section, which stays up as "Last session" until the next trading day's first update overwrites the file.
- **If something fails:** an update needs fresh quotes for at least 97% of the holdings, otherwise the previous one stays up with its time shown. Holidays and early closes follow FMP's market hours.
- **Starting it:** a push to `trigger-live`, a manual run, or GitHub's own (often late) schedule.
- **Locally:** `python live.py` writes `data/live/live.json`, read by the page with `?data=local`.

## Layout

| Path | What |
|---|---|
| `update.py` | Incremental fetch + rebuild |
| `live.py` | Today's provisional values every 5 minutes while the market is open (below) |
| `pipeline/` | Build steps, run in this order from `data/`: dash90 → export90 → build_history90 → backtest → valuation → add_valuation → add_macro → add_macro2 → add_macro3 → add_macro4 → add_macro5 → add_labor → build_signals → build_scores |
| `pipeline/store.py` | Reads and writes `data/obs/`; the only code that knows the file layout |
| `data/obs/` | Every observation, as long-format CSV (below). `catalog.csv` lists each series: frequency, source, units, release rule |
| `config.json` | `holdings_min_coverage` (0.90): holdings signals and valuation start on the first day from which FMP prices at least this share of the day's index members; `coverage_dip_days`; the index each ETF holds; `lookback_days` fetched before a former member's first day |
| `data/reference/members/` | Dated index membership, `ticker,added,removed,fmp` (below) |
| `data/reference/skcb.json` | SK Hynix / Cerebras prices (SOXX holdings FMP doesn't carry), kept by hand |
| `data/state/` | `fmp_empty.json`: former members FMP has no data for (not asked again); `full_refetch.json`: the month each FMP macro series last had its whole history refetched; `ready.json`: when each daily source first had each day |
| `data/out/` | Outputs the page reads: `history.json`, `scores.json`, `signals.json` (built, not tracked; published on `gh-pages`) |

### Data store (`data/obs/`)

| File | Columns |
|---|---|
| `daily/prices/YYYY.csv` | `date,ticker,close,volume,close_unadj`, 532 tickers from 1990 (`tickers.csv` keeps their order) |
| `adjustments/close.csv` | `ticker,through,factor`: adjusted close = close × every factor whose `through` is on or after the date |
| `daily/series/YYYY.csv` | `date,series,value`: vix, vxn, ust10y, gold, btc, dxy, wti, brent, natgas, pc_calls, pc_puts (equity), pc_tot_*, pc_idx_*, pc_etp_* (total, index, ETF), idx_gspc/dji/ixic/rut |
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

- **Prices, statements, VIX, gold, bitcoin, Brent crude futures, exchange rates, fed funds, CPI, unemployment, payrolls, 10y yield:** Financial Modeling Prep (Starter plan). Starter can't serve ^NDX, ^SOX, ^TNX or the dollar index (DXY), so DXY is computed from its six exchange rates with ICE's formula; batch quotes are blocked. Each economic-indicator call returns about a year.
- **Oil, natural gas, uranium:** FMP Starter can't serve WTI or natural gas futures, so WTI (Cushing spot, `DCOILWTICO`) and Henry Hub natural gas (`DHHNGSP`) are EIA's daily spot prices from FRED; uranium is the IMF's monthly average spot price (`PURANUSDM`) from FRED, applied from the 15th of the next month.
- **Dividends:** FMP's adjusted history changes whenever a stock pays one. `update.py` compares the day before the last stored day with FMP's current value and logs the ratio in `data/obs/adjustments/close.csv`; stored closes are never rewritten.
- **No data before launch:** each tab starts the day its ETF launched (SPY Jan 1993, DIA Jan 1998, QQQ Mar 1999, SOXX Jul 2001, RSP May 2003); there are no index or survivor stand-ins.
- **Holdings history:** breadth, McClellan, the advance/decline and up-volume thrusts, and valuation count each day's actual index members, from `data/reference/members/` (`ticker,added,removed,fmp`; a member from `added` up to the day before `removed`; `fmp` names the FMP symbol carrying its prices when that differs, `-` means FMP has none or now uses the ticker for another company):
  - `sp500.csv` (SPY, RSP): fja05680/sp500 daily snapshots, Jan 1996 to Aug 2026; renames (FB → META ...) from FMP's symbol-change list.
  - `dow.csv` (DIA): Wikipedia's Dow component history from the Mar 1997 composition.
  - `ndx.csv` (QQQ): QQQ's Sep 2026 N-PORT holdings walked back through Wikipedia's dated Nasdaq-100 changes (Feb 2007 on); matches all 29 quarterly N-PORT filings since Sep 2019. Disney's 2019 purchase of 21st Century Fox, missing on Wikipedia, is entered by hand.
  - `soxx.csv` (SOXX): the fund's own holdings at each quarter end from its SEC filings (N-Q / N-CSR schedules Jan 2006 – Jun 2019, N-PORT from Sep 2019), so changes are dated at the next quarter end; each name-to-symbol match was checked against the price implied by the filing.
  - Tickers later taken by another company (LSI, SNDK, Q ...) get `-` so they aren't priced with the wrong stock.
  - Keeping them current: every full update first compares each list with the funds' published holdings (State Street for SPY and DIA, Invesco for QQQ and RSP, iShares for SOXX) and writes the changes, dated the weekday after the file's date; a new member's history is fetched in the same run. An S&P 500 change counts only when both SPY and RSP show it. If a file is missing, old, incomplete or shows too many changes at once, the list stays as it was and the run's summary shows a warning. A ticker is left alone for a week after its last change. Rows can still be edited by hand, and the stale-holding warning flags members that stop trading. The one-off builders are in `tools/members/`.
- **Coverage cutoff:** FMP has no prices for many stocks that left the index before about 2010. Holdings signals start on the first day from which FMP prices at least `holdings_min_coverage` of that day's members (and stays at or above it); valuation needs the same share with usable statements. Dips shorter than `coverage_dip_days` (63 trading days, e.g. a few stale prices) don't reset the start. Before the start, those signals, their section scores and the Overall score are blank: a section score needs all of its signals. Starts today: DIA Nov 1999, SPY/RSP Jul 2015, SOXX Sep 2015, QQQ Dec 2015.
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
- **Put/call:** Cboe put/call volumes for equity, index, ETF and total options, Nov 2006 on: Cboe's free archive files to Oct 2019, then Cboe's daily market statistics page (cboe.com/markets/us/options/market-statistics/daily?dt=YYYY-MM-DD), one page per trading day. `update.py` fetches every weekday since the last saved day and stops at the first failed request, so the next run resumes without leaving a gap. Total, index and ETF history since Oct 2019 was added later: each run fills 300 missing days (4 pages at a time, newest first), and the probe asks for a full run until none are left.
- **NAAIM:** free public table only (index.naaim.org/embeddable/table: about the latest 2.5 years, ~3 months behind). `update.py` merges new weeks into the `naaim` series on every run, so new readings appear once NAAIM releases them to the free table; older history needs a NAAIM subscription.

## Publishing

The page currently runs inside a Claude "dashboard" artifact, which supplies `dash.data` / `dash.draw` / `dash.calc`,
the theme variables and d3. To publish elsewhere (e.g. GitHub Pages), add a small shim that loads
`data/out/*.json` and provides those three functions, plus the CSS variables.
