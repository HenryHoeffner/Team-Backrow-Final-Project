# CRSP monthly stock data

Pulled from WRDS on 2026-11-13 with legacy CRSP monthly tables (`crsp.msf`, `msenames`, `msedelist`, `msi`). Code: `pull_crsp_monthly.do` (WRDS pull) and `make_parquet.py` (filters, Shumway rule, parquet).

## Sample

- NYSE (EXCHCD 1), AMEX (2) and NASDAQ (3) common stocks, SHRCD 10 or 11. Exchange and share code are taken as of each month from the CRSP names history, so a stock appears only in months when it met the filters.
- Month-ends from 2000-01 through 2024-12 (end of the legacy CRSP monthly file).
- Rows with a price below $1 are dropped, as are rows with a missing price. The price is `abs(prc)` at that month-end. This filter also removes some delisting months of penny stocks, so the sample is slightly more favorable than the full population.
- Result: 1,232,467 rows, 12,774 PERMNOs, no duplicate PERMNO-month rows. Exchange counts: NASDAQ 749,055, NYSE 410,308, AMEX 73,104.

## Files

Both files go in `data/`, which git ignores, so they are never committed. Each teammate gets their own copy from the course or WRDS.

| File | Contents |
|---|---|
| `crsp_monthly_nyse_amex_nasdaq_2000plus.parquet` | The stock-month panel |
| `crsp_monthly_market.csv` | CRSP index returns and market totals by month, 2000 on (300 months) |

### Two more files for the full sample (`config_full.yaml`)

Both go in `data/`, are git-ignored, and are never committed.

| File | Columns | Needed for |
|---|---|---|
| `cik_link.csv` | `permno, cik`, optional `link_start, link_end` | Finding each firm's 10-Ks on EDGAR. Built from public SEC data by `make full-universe`; a WRDS link in the same format also works (the step won't overwrite it). Must be a historical link: a list of today's companies drops every firm that has left |
| `crsp_delist.csv` | `permno, dlstdt, dlstcd, dlret` | Delisting returns the parquet lost. Without it, firms that leave are assumed to earn `unverified_exit_return` (0%), which understates losses of failed firms |

A run with its own universe can keep its own link file (`link_file` in its config); the fixed 2014 cohort uses `data/cohort2015/cik_link.csv`.

### Loughran-McDonald Master Dictionary (optional)

`data/lm/Loughran-McDonald_MasterDictionary_1993-2025.csv`, from https://sraf.nd.edu/loughranmcdonald-master-dictionary/ (free for academic research; commercial use needs a license). `make lm-dictionary` downloads it; when Google Drive refuses ("Quota exceeded"), download it in a browser and save it there. It is git-ignored and `make check-data` blocks committing it, like the CRSP files. Only scores computed from it are committed.

Queries to start from on WRDS (not tested from this repo; check the table names your subscription has):

```sql
-- crsp_delist.csv
select permno, dlstdt, dlstcd, dlret from crsp.msedelist where dlstdt >= '2000-01-01';

-- cik_link.csv. comp.company.cik is each company's latest CIK; a company that changed CIK
-- (e.g. Google to Alphabet) needs its earlier one added by hand.
select l.lpermno as permno, c.cik, l.linkdt as link_start, l.linkenddt as link_end
from crsp.ccmxpf_lnkhist l join comp.company c using (gvkey)
where l.linktype in ('LU', 'LC') and l.linkprim in ('P', 'C') and c.cik is not null;
```

## Columns that were added or changed

| Column | Meaning |
|---|---|
| `prc` | **Absolute value of CRSP PRC.** CRSP stores a bid/ask midpoint as a negative number on days with no closing trade. |
| `prc_raw` | The original CRSP PRC, signed |
| `mktcap` | `prc * shrout`, in thousands of dollars |
| `dlret_filled` | Delisting return after the Shumway rule (below) |
| `dlret_shumway` | True when `dlret_filled` was imputed (3,541 rows) |
| `ret_adj` | **Return including delistings where the file has them** (see the known problem below). Use this for returns. |

## Shumway (1997) delisting rule

CRSP `ret` does not include delisting returns. For each delisting month:
- If CRSP supplies `dlret`, use it.
- If `dlret` is missing and the delisting code is performance-related (500, 520-584), use -30%.
- If `dlret` is missing and the code is anything else (mergers, exchanges, liquidations), use 0%. Code 100 (still trading at the end of the file) is also treated as 0%.

Then `ret_adj = (1 + ret) * (1 + dlret_filled) - 1`. If `ret` is missing in the delisting month, `ret_adj = dlret_filled`. Months without a delisting have `ret_adj = ret`. The original `ret`, `retx`, `dlret` and `dlretx` are kept unchanged. 6,298 rows have a missing `ret_adj`, mostly the first month of a listing.

**Known problem: most delisting returns are missing from the parquet.** CRSP usually has no price in the delisting month, and rows with a missing price were dropped, taking the delisting return with them. Of 9,243 PERMNOs whose rows end before December 2024, 989 (11%) have a delisting code on their last row. Among the 500 largest companies each year, Silicon Valley Bank ends in February 2023 at $288 with no delisting return. So `ret_adj` does **not** include delistings for most firms that leave. The 19 pilot firms all trade through December 2024 and are unaffected. For the full sample, add `crsp_delist.csv` (below).

The -30% figure comes from Shumway's NYSE/AMEX evidence. Shumway and Warther (1999) argue for a larger loss, about -55%, for NASDAQ performance delistings. Check that the results hold under that alternative before relying on the NASDAQ rows.

## Other notes

- `cusip` is the 8-character CUSIP as of the date and is never missing. `ncusip` is CRSP's NCUSIP and is often blank. Both are stored as text.
- The share price/share adjustment factors (`cfacpr`, `cfacshr`) are included for adjusting prices across splits.
- Not applied: any market-cap filter, minimum listing history, or exclusion of financials and utilities.

## Licensing

CRSP data is licensed to Lehigh users. Do not post the raw files in a public repository or in anything people can download. Aggregated results are fine.

This repo is public, so anything committed is published. The two CRSP files stay in `data/` on each teammate's laptop, and so do the files the pipeline builds from them: `data/prices_monthly.csv` (a monthly return index per firm), `data/prices_monthly.source.txt` and `data/returns.parquet`. All of these are git-ignored. Results computed from CRSP, such as `app_data/`, the coverage report and the figures, are committed.

To keep it that way:

- **Pre-commit hook.** Run `make hooks` once per laptop (`make setup` also does it). After that, `git commit` refuses to commit any of the files above, any data file with "crsp" or "wrds" in its name, or any table with CRSP columns (`permno`, `ret_adj`, `dlret`, `vwretd`, ...) or price/return-series columns (`adj_close`, `prc`, `ret`).
- **Check.** `make check-data` runs the same check, and `make test` includes it (`tests/test_licensing.py`).

The check can't recognize CRSP numbers saved under other column names. Any new code that reads CRSP must write its output to git-ignored files.
