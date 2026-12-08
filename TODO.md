# TODO: one data copy on GitHub, persisted daily, minimal growth

**Goal.** The repo on GitHub holds the only copy of the data. The nightly workflow commits each day's data to
`main`, so every day is in git history. The GitHub Pages site and the local page read the same published data.
Daily repo growth stays as small as possible: target under 50 KB a day.

**Measured (Dec 4, 2026).** Committing today's changes as stored now costs about 40 MB a day (~10 GB a year),
because the price tables are gzip-compressed (git can't store just the change) and dividend rescaling
rewrites each ticker's full history. Stored uncompressed, a day costs volume +3 KB, unadjusted prices +2 KB,
statements +1 KB, adjusted close +2.3 MB (all from rescaling).

## 1. Make the stored data git-friendly (done Dec 7, 2026)
- [x] Long-format CSV store in `data/obs/` (see README "Data store"): prices split by year, one row per date and
      ticker; weekly, monthly and quarterly series one row per period with a `released` date; `catalog.csv` lists every series.
- [x] Stop rewriting price history on dividends: `update_prices` appends raw rows only and logs each rescale in
      `data/obs/adjustments/close.csv`; the ratio is taken on the day before the last stored day, so a revised
      last close is no longer mistaken for a dividend.
- [x] One shared reader and writer, `pipeline/store.py`, used by `update.py` and every pipeline step.
- [x] Quarterly statements as `data/obs/quarterly/income/YYYY.csv`.
- [x] Rows sorted and one number format, files rewritten only when their content changes.
- [x] Converted the data through Dec 4 and rebuilt: `history.json`, `scores.json`, `signals.json` match the
      pre-conversion build exactly. A full fetch on Dec 7 changed ~550 lines (~25 KB).

## 2. Stop tracking generated outputs (done Dec 7, 2026)
- [x] Add `data/out/` to `.gitignore` and remove it from tracking (`git rm -r --cached data/out`). Every run rebuilds it,
      and the published copy lives on `gh-pages`.

## 3. Workflow: commit the data instead of caching it (done Dec 7, 2026; runs from the 1pm PT close, see README)
- [x] Remove the Actions cache steps (restore, merge, save) and the full-history checkout.
- [x] After a successful update and rebuild, commit `data/` to `main` as `github-actions[bot]`: "Data through YYYY-MM-DD".
      Skip the commit when nothing changed (holidays).
- [x] Before pushing, `git pull --rebase` so a code push made during the run doesn't block it; retry once on conflict.
- [x] Commit data only when the rebuild succeeded; deploy to `gh-pages` after the commit.

## 4. One published data source for both pages (done Dec 7, 2026)
- [x] Site shim: by default, the local page loads `history`, `scores` and `signals` from
      `https://pmgsys01.github.io/market_dashboard/data/out/` (CORS allowed, ~6 MB compressed per load).
      On GitHub Pages it uses the same files via the relative path.
- [x] Add `?data=local` to load `data/out/` from a local build instead, for testing pipeline changes before they ship.

## 5. Working rules and docs (done Dec 7, 2026)
- [x] README: the nightly workflow is the only writer of daily data; run `git pull` before local work.
- [x] README: a data format change is one commit with the code and the converted data together; the next run carries on from it.
- [x] README: local `python update.py --no-fetch` rebuilds `data/out/` for testing; local full fetches are for testing, not for committing.

## 6. Cleanup and follow-up
- [x] Remove the committed `.venv/` (`git rm -r --cached .venv`, add it to `.gitignore`).
- [ ] After a week of nightly commits, check growth with `git count-objects -vH` against the 50 KB/day target.
- [ ] After a week of runs, read `data/state/ready.json` and move the schedule to when every source is ready.

## 7. Bitcoin and the dollar next to gold (done Dec 7, 2026)
- [x] Bitcoin (FMP BTCUSD) as daily series `btc`, from 2010-07-17 (Mt. Gox opening; FMP's earlier values are forum trades).
- [x] US dollar index as daily series `dxy`: FMP Starter can't serve DXY (402), so it's computed from the six FMP
      exchange rates with ICE's formula, from 1999-01-04 (euro launch). Matches published closes (e.g. 114.16 on 2022-09-27).
- [x] The "Fed funds & gold" panel is now "Fed funds, gold, bitcoin & dollar": a second band shows bitcoin
      (log scale, left) and DXY (right), with readings and hover values.
