# TODO: one data copy on GitHub, persisted daily, minimal growth

**Goal.** The repo on GitHub holds the only copy of the data. The nightly workflow commits each day's data to
`main`, so every day is in git history. The GitHub Pages site and the local page read the same published data.
Daily repo growth stays as small as possible: target under 50 KB a day.

**Measured (Dec 4, 2026).** Committing today's changes as stored now costs about 40 MB a day (~10 GB a year),
because the price tables are gzip-compressed (git can't store just the change) and dividend rescaling
rewrites each ticker's full history. Stored uncompressed, a day costs volume +3 KB, unadjusted prices +2 KB,
statements +1 KB, adjusted close +2.3 MB (all from rescaling).

## 1. Make the stored data git-friendly
- [ ] Store `data/store/close`, `volume`, `px_unadj` as plain `.csv` instead of `.csv.gz` (appending a day is then a few KB in git).
- [ ] Stop rewriting price history on dividends: `update_prices` appends raw rows only, and logs each rescale as one line
      in `data/store/close_adjustments.csv` (ticker, applied through date, factor).
- [ ] Add one shared loader that returns the adjusted close (raw × the factors logged after each date), and use it
      everywhere `close.csv.gz` is read today (`update.py` and the pipeline steps).
- [ ] Store `income_quarterly.json.gz` as `income_quarterly.jsonl`: one quarter per line, sorted by ticker and date.
- [ ] Check the other data files for full rewrites that could be appends (econ JSON files, gold, CFTC, put/call, NAAIM);
      keep row order and number formats stable so unchanged lines stay byte-identical.
- [ ] Convert the current local data (through Dec 4) once, rebuild, and confirm `history.json`, `scores.json` and
      `signals.json` match the pre-conversion build exactly.

## 2. Stop tracking generated outputs
- [ ] Add `data/out/` to `.gitignore` and remove it from tracking (`git rm -r --cached data/out`). Every run rebuilds it,
      and the published copy lives on `gh-pages`.

## 3. Workflow: commit the data instead of caching it
- [ ] Remove the Actions cache steps (restore, merge, save) and the full-history checkout.
- [ ] After a successful update and rebuild, commit `data/` to `main` as `github-actions[bot]`: "Data through YYYY-MM-DD".
      Skip the commit when nothing changed (holidays).
- [ ] Before pushing, `git pull --rebase` so a code push made during the run doesn't block it; retry once on conflict.
- [ ] Commit data only when the rebuild succeeded; deploy to `gh-pages` after the commit.

## 4. One published data source for both pages
- [ ] Site shim: by default, the local page loads `history`, `scores` and `signals` from
      `https://pmgsys01.github.io/market_dashboard/data/out/` (CORS allowed, ~6 MB compressed per load).
      On GitHub Pages it uses the same files via the relative path.
- [ ] Add `?data=local` to load `data/out/` from a local build instead, for testing pipeline changes before they ship.

## 5. Working rules and docs
- [ ] README: the nightly workflow is the only writer of daily data; run `git pull` before local work.
- [ ] README: a data format change is one commit with the code and the converted data together; the next run carries on from it.
- [ ] README: local `python update.py --no-fetch` rebuilds `data/out/` for testing; local full fetches are for testing, not for committing.

## 6. Cleanup and follow-up
- [ ] Remove the committed `.venv/` (`git rm -r --cached .venv`, add it to `.gitignore`).
- [ ] After a week of nightly commits, check growth with `git count-objects -vH` against the 50 KB/day target.
