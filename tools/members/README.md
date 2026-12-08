# How data/reference/members/ was built (Dec 2026)

One-off scripts, kept as a record. They expect their downloads in folders next to them (`dl_sp500/`, `dl_dow/`,
`dl_ndx/`, `dl_sec/`, `dl_fmp/`, `sec_cache/`; not committed). Day-to-day, edit the CSV files by hand instead.

| Step | Script | Input |
|---|---|---|
| S&P 500, Dow (and the first placeholder lists) | `build_members.py` | fja05680/sp500 `hist.csv`; FMP `symbol-change` (renames); the Dow rows are written out in the script from Wikipedia's *Historical components of the Dow Jones Industrial Average* |
| Nasdaq-100 changes | `parse_ndx.py` | Wikipedia *Historical components of the Nasdaq-100* (wikitext) |
| SOXX quarter-end holdings 2006–2019 | `soxx_old.py` (uses `sec.py`) | iShares Trust N-Q / N-CSR filings for series S000004354 |
| QQQ and SOXX holdings 2019 on | `nport.py` | N-PORT-P filings (QQQ CIK 1067839, SOXX series S000004354) |
| CUSIP to ticker | `figi.py` | OpenFIGI mapping API |
| ndx.csv, soxx.csv | `build_ndx_soxx.py` | all of the above |
| Tickers later reused by another company | `fix_reuse.py` | FMP `symbol-change` |

SEC requests need a User-Agent with a contact address: set `SEC_USER_AGENT` before running `sec.py`'s callers.
