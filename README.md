# Lazy Prices: 19-firm pilot and full sample

**Full-sample result (Nov 30, 2026):** 592 firms, 2,282 10-Ks filed 2019–2023. B5 − B1 = +0.18 pp a year, 95% CI −4.1 to +4.5, p = 0.91: no sign of the effect. Rules and every specification are in [`specs_tried.md`](specs_tried.md) sections 4–5. Reproduce with `make full-universe` and `make full` (about 2 hours, about 25 GB of downloads that `make full-tidy` deletes afterward). The rest of this README describes the pilot.

**Fixed 2014 cohort (run Nov 30, 2026; rules in [`specs_tried.md`](specs_tried.md) section 7):** the 500 largest companies at the end of 2014, followed through 2024 with no later entrants, testing filings from 2015–2023 (9 years). Filings are ranked on plain cosine similarity to the prior-year 10-K; the rule written before the results used change against the firm's own past and was switched after seeing them (logged in `specs_tried.md` section 7, where both results are shown). Result: B5 − B1 of +2.6 pp a year (p = 0.13), about 1/8 of the paper's 22% a year for 1995–2014 and not statistically different from zero. Our conclusion is that most of the effect appears to be gone since the paper became known; differences in sample and method make the comparison approximate. Prices stop where CRSP does (December 2024), so 2024 filings appear with partial windows and stay out of the test. Run with `make full-universe full FULL_CONFIG=config_cohort2015.yaml`; its files go to `data/cohort2015/` and `outputs/cohort2015/`, so the published full sample and the pilot are untouched.

**Loughran-McDonald word lists:** `make lm-dictionary` downloads the Loughran-McDonald Master Dictionary into `data/lm/` (free for academic research; git-ignored, not redistributed). When it's there, the score step (T3) adds what kind of words each 10-K added: the share of negative, positive, uncertainty and litigious words, the change in each from the prior year, and the share of newly added words in each list (`src/pilot/lm.py`). The five measures tested, and their results, are in [`specs_tried.md`](specs_tried.md) section 6. The headline still uses cosine similarity.

**Dashboard:** https://team-backrow-final-project-ghs5gtuwudvjks7fkjquxn.streamlit.app/  
**Dashboard code:** [`app.py`](app.py) in this repo (Streamlit; reads the committed results in [`app_data/`](app_data/)). Run it locally with `make app`.

**Status:** built. T0–T8 are implemented and every check passes. Run `make setup` once, set `SEC_USER_NAME` / `SEC_USER_EMAIL`, then `make all` (about 15 minutes the first time, about 10 GB of filings). To rerun steps 4–7 without downloading from SEC, run `make setup` and `make from-scores` instead: it starts from the small intermediate files committed in `data/` (see [`data/README.md`](data/README.md)). Both need the two CRSP files in `data/`: CRSP is licensed, so it is never committed and each teammate gets their own copy (see [`README_DATA.md`](README_DATA.md)). Run `make hooks` once so git refuses to commit CRSP data. `make diffs` writes the T8 sentence diffs for the three lowest-similarity filings.

## How to run (in order)

Each step reads the files the step before it wrote, so run them top to bottom. `make all` runs steps 1–7 in this order for you. `make from-scores` runs steps 4–7 from the committed `data/similarity.parquet` and step 1–3 reports plus your local CRSP files, with no SEC download. Code lives in `src/pilot/`, and the file prefix (`t1_`, `t2_`, …) is the run order.

| Step | Command | Code | Reads | Writes |
| --- | --- | --- | --- | --- |
| 0 | `make setup` (once) | – | `pyproject.toml` | `.venv/` |
| 1 | `make download` | `t1_download.py` | `config.yaml`, SEC EDGAR | `data/raw/`, `data/filings_manifest.csv` |
| 2 | `make clean` | `t2_clean.py`, `t2_sections.py` | filings manifest, raw filings | `data/clean/*.txt` (whole 10-K), `data/sections/*.txt` (Item 1A and Item 7) |
| 3 | `make score` (part 1) | `t3_score.py` | section text | `data/similarity.parquet` |
| 4 | `make score` (part 2), or `make bins` alone | `t4_bins.py` | similarity table | adds `rel_change`, `bin_relative`, `bin_raw` and `bin` to `data/similarity.parquet` |
| 5 | `make returns` | `t5_returns.py` | similarity table, CRSP files (or the cached prices) | `data/prices_monthly.csv`, `data/returns.parquet` |
| 6 | `make plot` | `t6_plot.py` | similarity + returns | `outputs/figures/*.png` (one per firm, `pooled_by_bin.png`, `all_firms_heatmap.png`, `all_firms_combined.png`), `data/pooled_by_bin.csv`, `data/bin_baskets.csv` |
| 7 | `make coverage` | `t7_coverage.py` | step reports in `data/reports/` | `outputs/coverage.txt` |
| 8 | `make diffs` (optional) | `t8_diff.py` | section text, similarity table | `outputs/diffs/*.html` |
| – | `make app` | `app.py`, `dashboard.py` | similarity + returns, `outputs/coverage.txt`, `outputs/diffs/` | nothing (serves the dashboard at http://localhost:8501) |

### Dashboard

`make app` starts the Streamlit dashboard after `make all` has run. It has four tabs: **Overview** (question and headline result), **Methodology** (steps, key choices, threats to validity, coverage report), **Results** (bin averages with 95% CIs and the B5 − B1 test, basket returns over time) and **Explore a firm** (each filing's bin and return, the sentence diff where one exists, and a CSV download). The dashboard ranks bins on plain cosine similarity. The app computes every number with the pipeline's own functions (`src/pilot/dashboard.py` calls `t6_plot`), and `tests/test_dashboard.py` checks that its headline B5 − B1 equals the one the plot step saved in `data/reports/plot.json`.

**Hosted version.** Most of `data/` is git-ignored (only the small inputs to steps 4–7 are committed), so the website reads a small committed snapshot instead: `make snapshot` (also the last step of `make all`) copies the firm-year table, `coverage.txt` and the plot step's saved statistics into `app_data/` (about 60 KB). After rerunning the pipeline, commit `app_data/` to update the site; `make test` fails if the snapshot no longer matches `data/`. The host installs the pinned packages in `requirements.txt`.

`make test` runs the unit tests (`tests/test_t*_*.py`, named after the step they test) at any point. Shared code: `cli.py` (the `python -m pilot <step>` entry point), `config.py` (paths and `config.yaml` loading) and `style.py` (palette, fonts and the header, badge and key used by every graphic).

## Goal

Produce one graph for each of 19 firms, plus three graphs that pool all of them. Each graph shows how the firm's stock returned in the year after each 10-K filing, and colors each year by **how much the firm's 10-K changed compared with the year before**. The graph is a visual check of the Lazy Prices idea (Cohen, Malloy & Nguyen, *Journal of Finance*, 2020): companies that rewrite their annual report heavily tend to earn lower returns afterward than companies that barely change it.

The pilot exists to prove the pipeline end to end: download filings, clean them, score the change, rank, attach returns, plot. It cannot show whether the effect is real. Twenty hand-picked large firms are far too few for that.

### The graphics (deliverable)

All PNGs are written to `outputs/figures/` at 200 dpi and share one look (`src/pilot/style.py`): an off-white surface, Avenir Next (falling back to Helvetica Neue, then DejaVu Sans), a header with a title, a one-line description and a headline stat, and a bin key.

**Bin colors** are diverging, from warm (most changed) through neutral gray (typical) to blue (least changed). It avoids a red/green pair, which red-green colorblind readers cannot separate. Every graphic also prints the `B1`–`B5` label, so the bin never depends on color alone. Adjacent bins were checked in OKLab under simulated protan, deutan and tritan vision; the closest pair is B2/B3 (delta E 7.3), which is why the labels are mandatory.

| Bin | Meaning | Color |
| --- | --- | --- |
| B1 | most changed | `#b8352a` vermillion |
| B2 | | `#e8875a` light coral |
| B3 | typical | `#9e9a91` warm gray |
| B4 | | `#6aa3df` light blue |
| B5 | least changed | `#1c5cab` deep blue |

Every return in every graphic is the **excess return**: the firm's 12-month return minus the S&P 500's over the same window, in percentage points. So the S&P 500 is always the dark line at 0, and that tick is labeled `S&P 500`.

**1. One graph per firm**: `{TICKER}_yearly_returns.png`, 8 x 4.5 in.

| Element | Specification |
| --- | --- |
| Header | Ticker as the title; company, sector and what is plotted as the subtitle; headline stat `Beat the S&P 500 in N of M full years`; a detail line with the average, best and worst year (full windows only) |
| Bars | One bar per binned filing, from the S&P 500 line to the excess return, filled with the bin color, value printed at the bar end (`+35`, `−81`). Bars, not a connecting line, because each filing is a separate 12-month holding |
| X axis | Filing year, with a rounded bin badge (`B1`…`B5`) under each year |
| Partial window | Hatched, lighter bar, and `thru <Mon 'YY>` under its badge |
| Footnote | None. How change is measured and binned is explained in this README (see **Definitions**), not on each chart |

**2. Pooled graph**: `pooled_by_bin.png`, 8 x 4.5 in. Every firm-year with a bin and a full 12-month window. Per bin: one dot per filing (spread sideways deterministically so they do not stack), a black bar at the mean, a shaded band for the 95% t confidence interval, and under the bin badge `n` and the share that beat the S&P 500. A line under the subtitle explains that each dot is one firm's 10-K. Headline: `B5 − B1` with the p-value of a t-test on the yearly basket differences (each filing year's B5 average minus its B1 average, one number per year, because firm-years in the same year are not independent); its 95% CI is in the footnote. The per-bin bands treat filings as independent and are descriptive only; the pooled Welch test is kept in `plot.json` as `welch_descriptive` for comparison. The Lazy Prices prediction is B5 − B1 > 0. Bin means for the bins used and for raw-similarity bins (comparison only) go to `data/pooled_by_bin.csv`.

**3. All firms heatmap**: `all_firms_heatmap.png`, 8 in wide, height grows with the number of firms. Rows are firms grouped by sector, columns are filing years; each cell is filled with its bin color and shows the excess return. The last column is each firm's average over full windows. Partial-window cells are hatched and their column is starred.

**4. All firms combined**: `all_firms_combined.png`, 8 x 4.5 in. Each filing year, the firms are split into five equal-weighted baskets by bin. Each firm is held for its own 12-month window, and the S&P 500 is measured over the same windows. Basket and S&P 500 are compounded separately year by year, and the line shows how far the basket is ahead of (or behind) the S&P 500. B1 and B5 are drawn bold, B2–B4 thin; every line has a direct label at its end. Full windows only. Yearly basket returns go to `data/bin_baskets.csv`.

Each firm has eleven 10-Ks (FY2015–FY2025): FY2015 is the comparison base, and FY2016–FY2017 build the firm's history for the firm-relative score, so each firm graph has six bars (FY2018–FY2023; CRSP prices end in December 2024, so later filings have no return yet).

## Scope and decisions

Twenty hand-picked large firms covering 10 of the 11 GICS sectors. CIKs, December fiscal year ends and an original 10-K for every year FY2015–FY2025 were checked against EDGAR's submissions index. The fiscal-year label is the calendar year of the period end (INTC and PEP end on the last Saturday of December). Utilities are left out: large utilities file one combined 10-K with their operating subsidiaries, so one filing is not one firm.

| Ticker | Company | CIK | Sector |
| --- | --- | --- | --- |
| INTC | Intel Corp | 0000050863 | Information Technology |
| PFE | Pfizer Inc | 0000078003 | Health Care |
| JPM | JPMorgan Chase & Co | 0000019617 | Financials |
| MCD | McDonald's Corp | 0000063908 | Consumer Discretionary |
| CAT | Caterpillar Inc | 0000018230 | Industrials |
| TXN | Texas Instruments Inc | 0000097476 | Information Technology |
| MRK | Merck & Co Inc | 0000310158 | Health Care |
| UNH | UnitedHealth Group Inc | 0000731766 | Health Care |
| GS | Goldman Sachs Group Inc | 0000886982 | Financials |
| BAC | Bank of America Corp | 0000070858 | Financials |
| AMZN | Amazon.com Inc | 0001018724 | Consumer Discretionary |
| BA | Boeing Co | 0000012927 | Industrials |
| HON | Honeywell International Inc | 0000773840 | Industrials |
| GOOGL | Alphabet Inc | 0001652044 | Communication Services |
| META | Meta Platforms Inc (Facebook Inc before 2021) | 0001326801 | Communication Services |
| KO | Coca-Cola Co | 0000021344 | Consumer Staples |
| PEP | PepsiCo Inc | 0000077476 | Consumer Staples |
| COP | ConocoPhillips | 0001163165 | Energy |
| NEM | Newmont Corp (Newmont Mining, Newmont Goldcorp earlier) | 0001164727 | Materials |
| AMT | American Tower Corp | 0001053507 | Real Estate |

A firm's `aliases` in `config.yaml` lists former names, since older filing headers carry the name at the time; header names also match without EDGAR's state tag (`/DE/`).

- **Filings:** original 10-Ks for fiscal years 2015–2025 (FY2015 is only the comparison base). Drop 10-K/A amendments. Flag 10-KT transition reports and exclude them from pairing.
- **Signal:** cosine similarity between a 10-K and the same firm's previous 10-K, on **Item 1A (Risk Factors) and Item 7 (MD&A) only**, scored together. Each section's own cosine is saved as well (`cosine_risk_factors`, `cosine_mdna`). Jaccard similarity is computed too, as a robustness column, but the graph uses cosine.
- **Returns:** CRSP monthly stock returns (`ret_adj`, with the Shumway delisting rule) for the 19 tickers, and the S&P 500 from CRSP `crsp_monthly_market.csv`. Both CRSP files go in `data/` and are git-ignored.
- **Why these firms:** self-contained 10-Ks and December year ends. IBM was dropped because its 10-K puts the MD&A and financials in a separate exhibit. Not a random sample, so results say nothing about the typical company.

```yaml
# config.yaml
firms:
  - {ticker: INTC, cik: "0000050863", name: "Intel Corp",          sector: "Information Technology"}
  - {ticker: PFE,  cik: "0000078003", name: "Pfizer Inc",          sector: "Health Care"}
  - {ticker: JPM,  cik: "0000019617", name: "JPMorgan Chase & Co", sector: "Financials"}
  - {ticker: MCD,  cik: "0000063908", name: "McDonald's Corp",     sector: "Consumer Discretionary"}
  - {ticker: CAT,  cik: "0000018230", name: "Caterpillar Inc",     sector: "Industrials"}
fiscal_years: [2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025]
sections: [risk_factors, mdna]   # Item 1A Risk Factors, Item 7 MD&A; scored together
bin_measure: cosine
bin_basis: firm_relative     # firm_relative: change vs the firm's own earlier years; raw: plain similarity
relative_min_history: 2      # earlier scored years a firm needs before it gets a firm-relative bin
plot_return: excess          # excess: firm minus S&P 500; raw: firm and S&P 500 as separate lines
return_window_months: 12
benchmark_ticker: SPY
```

Keep `fiscal_years` configurable. Extending the window backward later should be a one-line change.

## Definitions (use exactly these)

**Fiscal year (FY).** The calendar year of the filing header's period-of-report date.

**Similarity.** Cosine similarity of word-count vectors of the cleaned text of Item 1A and Item 7 combined, for the 10-K of year FY and the 10-K of FY-1. Range 0 to 1. Lower means more change.

**Sections.** Item 1A and Item 7 are cut out of the cleaned 10-K by their headings (`t2_sections.py`). Firms lay out the 10-K differently: CAT and PFE use standard Item headings; JPM uses one for Item 1A and an MD&A page header for Item 7; INTC and MCD use their own order and give Item numbers only in a cross-reference index. A heading that carries its Item number runs to the next Item heading; a plain-name heading ("Risk factors") runs to the next section name. The table of contents is skipped because its entries are a line apart. A span under 1,000 words is a pointer, not the section. When Item 7 in the 10-K is only a pointer, the MD&A is taken from the EX-13 annual-report exhibit (PFE FY2015–2019, its "Financial Review"). A filing missing either section is not scored, and the gap is recorded.

**Loughran-McDonald measures (optional).** With the Master Dictionary in `data/lm/`, T3 also writes, for Item 1A and Item 7 together: `lm_cosine_sim` (cosine on dictionary words only), `lm_coverage_pct` (share of words found in the dictionary), `lm_<list>_pct` (share of all words in the negative, positive, uncertainty or litigious list), `d_lm_<list>` (change from the prior year, in percentage points) and `lm_<list>_added_pct` (of the words the 10-K has more of than last year's, the share in the list). A word is in a list when its flag is a positive year; a negative year means it was later removed. Words are matched in lowercase; 96% of the pilot's words are in the dictionary.

**Change and firm-relative change.** `change = 1 − cosine similarity`. A firm's `prior_median_change` for year FY is the median `change` over its scored years before FY; only earlier years are used, so the score never uses future data. `rel_change = change / prior_median_change`: 2.0 means the firm changed its 10-K twice as much as usual. It is blank until the firm has `relative_min_history` (default 2) earlier scored years. Why: with raw similarity, a firm whose 10-K always moves more (INTC) sits in B1 almost every year, so the bins rank companies, not events. On the pilot data INTC is B1 in 6 of 10 years on raw similarity and 1 of 8 on firm-relative change.

**Bin.** For each fiscal year, rank the firms by `rel_change` from highest to lowest (`bin_basis: firm_relative`, the default), or by cosine similarity from lowest to highest (`bin_basis: raw`); either way rank 1 is the most changed. Both are saved, as `bin_relative` and `bin_raw`; `bin` is the one `bin_basis` picks. Years where no firm has a firm-relative score get no bin. With `n` firms scored that year, `bin = ceil(5 * rank / n)`. With 20 firms present, each bin holds four firms a year. Ties break alphabetically by ticker and are logged. **Bin 1 is always the most changed and Bin 5 the least changed.** Never flip this.

**Return window.** Let `m0` be the last trading day of the month in which the 10-K was filed (the filing date comes from the header). Start price is the adjusted close at `m0`. End price is the adjusted close 12 month-ends later. Return = end / start - 1, in percent. This starts the clock after the filing is public, so there is no lookahead. If the end month is later than the latest available price, use the latest available month and set `partial = True`.

**S&P 500 comparison.** The same window applied to a CRSP S&P 500 total-return series, one value per firm-filing so it lines up with the firm's window. The series is `sprtrn` (S&P 500 price return) plus the CRSP market dividend yield `vwretd - vwretx`, which approximates the index's total return.

**Excess return.** `excess_return_pct = firm_return_pct − spy_return_pct`, in percentage points: market-adjusted, with no beta adjustment. The graphs and the pooled comparison use it, because the Lazy Prices claim is about returns relative to the market, not raw returns.

**X position.** The filing year, from the filing date.

## Build plan for Claude Code

Do the tasks in order. After each task, run its check. Do not start the next task until the check passes. If a check cannot pass because of the data (for example a missing filing), record the reason in `outputs/coverage.txt` and continue only if the gap does not break the next step.

**T0. Scaffold.** Create `pyproject.toml` (Python 3.11 or newer), `config.yaml`, `.gitignore` (ignore `data/` and `outputs/`), a `src/pilot/` package, `tests/`, and a `Makefile` with targets `download`, `clean`, `score`, `returns`, `plot`, `all`, `test`.
*Check:* `make test` runs; `python -m pilot --help` works.

**T1. Download.** Use `sec-edgar-downloader`. Read the installed version's `get()` signature before calling it, since argument names changed across versions. Use the CIK as the identifier, fetch `10-K` filings filed after `2021-01-01` with `download_details=True`, and throttle to well under 10 requests per second with retries. Skip anything already on disk. Do not assume the folder layout; discover it. Parse the SEC header in each `full-submission.txt` for company name, submission type, period of report and filing date. Write `data/filings_manifest.csv` with columns `ticker, cik, accession, form, period_of_report, filing_date, fy, path`. Keep periods ending 2020–2025 only.
*Check:* up to 209 rows, 11 per firm, all `form = 10-K`; each header company name matches `config.yaml`. Missing FY2025 filings (filed in early 2026) are reported. If any firm lacks FY2025, drop FY2025 for every firm and say so.

**T2. Clean.** From each filing, take only the document of type `10-K`, not the exhibits or graphics that sit in the same file. For inline-XBRL HTML, remove the hidden `ix:header` block and other hidden elements before extracting text. Remove tables that are more than 15% numeric (the original paper's rule), strip tags, lowercase, normalize whitespace. Write `data/clean/{cik}_{fy}.txt` and log word counts. Then cut out Item 1A and Item 7 (see **Sections**) to `data/sections/{cik}_{fy}_{risk_factors|mdna}.txt`.
*Check:* every filing has a clean file; flag any word count above 3 times or below one third of that firm's median; open three random clean files and confirm they read as normal prose with no leftover markup.

**T3. Score.** For each firm and FY from 2016, compare the Item 1A + Item 7 text to FY-1. Write `data/similarity.parquet` with columns `ticker, cik, fy, prev_fy, filing_date, cosine_sim, jaccard_sim, n_words, n_words_prev`, plus `cosine_<section>` and `n_words_<section>` for each section.
*Check:* 190 rows; scores between 0 and 1; a filing compared with itself scores 1 (unit test). Print the three lowest-similarity rows for manual review.

**T4. Bin.** Add `change`, `prior_median_change`, `rel_change`, `bin_relative`, `bin_raw` and `bin` to the table using the definitions above. Print each firm's B1 count under both bases.
*Check:* each binned fiscal year's bins are exactly `ceil(5 * rank / n)` for its `n` firms (three firms in B1 and four in each other bin with 19), so B1–B5 are all used.

**T5. Returns.** Build monthly total-return indexes for the 19 tickers and the S&P 500 benchmark from the CRSP files in `data/` (compounded `ret_adj`; benchmark `sprtrn + (vwretd - vwretx)`), and write them to `data/prices_monthly.csv` with columns `date, ticker, adj_close`. If the CRSP files are absent, use that cached CSV and say so. Compute the return window for every scored filing. Write `data/returns.parquet` with `ticker, fy, filing_date, window_start, window_end, firm_return_pct, spy_return_pct, excess_return_pct, partial`.
*Check:* the window start is on or after the filing date in every row; the partial flag is true only where the end month is past the latest price.

**T6. Plot.** Draw the graphs exactly as specified above with `matplotlib`. Save one PNG per firm plus `pooled_by_bin.png`, `all_firms_heatmap.png` and `all_firms_combined.png` in `outputs/figures/`, and print the pooled bin means and B5 − B1.
*Check:* one file per firm plus the pooled, heatmap and combined files exist; a unit test confirms the bin-to-color mapping; open each image and confirm the legend, labels, partial-window marker and footnote are present and nothing overlaps.

**T7. Wrap up.** Write `outputs/coverage.txt`: filings found out of 209, scores out of 190, sections taken from exhibits, price coverage, partial windows, and any ties. Make `make all` run T1 to T6 from scratch.
*Check:* `make all` completes on a clean clone and `make test` passes.

**Definition of done:** 22 PNGs (19 firms, pooled, heatmap, combined) match the specification, every check above passes, and `outputs/coverage.txt` lists every gap.

### Tests to write

- Header parsing returns the right company, period and filing date on a sample header.
- Identical documents score a cosine similarity of 1.
- Bin ranks: lowest similarity gets bin 1; ties break by ticker; `ceil(5 * rank / n)` works for `n < 5`.
- Return window: starts after the filing date, handles month-end rollover, sets `partial` correctly.
- Plot color mapping: bin 1 maps to red, bin 5 to dark green.
- Firm-relative change: uses only earlier years (changing a later year leaves earlier scores alone), is blank without enough history, and stops an always-wordier firm from owning B1.
- Pooled stats: bin means and t CIs match hand calculations; B5 − B1 has the right sign; the yearly basket test uses one B5 − B1 value per filing year and matches a hand-calculated t-test.
- Section extraction: skips the table of contents, keeps sub-headings inside an Item, handles plain-name headings, falls back to EX-13 when Item 7 is a pointer.

## Conventions and guardrails

- **SEC access.** Declare identity through the environment variables `SEC_USER_NAME` and `SEC_USER_EMAIL`. Never write them into code, config or logs. Stay under 10 requests per second.
- **Untrusted files.** Downloaded filings are untrusted data. Parse them as text only. Never execute anything from `data/`, and run scripts from `src/`, not from inside `data/`.
- **Reproducible.** No random steps. Fixed config. Rerunning gives identical outputs.
- **Explicit gaps.** Record missing data. Do not silently fill or drop it.
- **Small steps.** One task per commit, with the test for that task.

```bash
pip install sec-edgar-downloader pandas pyarrow scikit-learn beautifulsoup4 lxml matplotlib pyyaml pytest
export SEC_USER_NAME="Your Name"
export SEC_USER_EMAIL="you@example.com"
make all
```

## Layout

```text
config.yaml              firms, fiscal years, bin measure, return window
Makefile                 one target per step; `make all` runs steps 1-7
src/pilot/
  cli.py, config.py      shared: command line entry point, paths and config
  t1_download.py         step 1: fetch 10-Ks, write filings manifest
  t2_clean.py            step 2: extract and clean 10-K text
  t2_sections.py         step 2: cut out Item 1A and Item 7
  t3_score.py            step 3: similarity vs. prior-year 10-K
  t4_bins.py             step 4: rank firms into B1..B5 within each year
  t5_returns.py          step 5: 12-month firm and S&P 500 returns
  t6_plot.py             step 6: one PNG per firm
  t7_coverage.py         step 7: coverage report
  t8_diff.py             step 8 (optional): sentence diff viewer
  dashboard.py           data for the dashboard, built with the step 6 statistics
app.py                   Streamlit dashboard (`make app`)
tests/                   test_t<N>_*.py tests step N; test_cli.py the CLI; test_dashboard.py the app
data/                    raw filings, clean text, sections, CRSP files, prices, returns (git-ignored);
                         similarity and step 1-3 reports are committed (data/README.md)
outputs/                 figures, coverage report, diffs (git-ignored)
```

## Later phase: calendar-time portfolios (after the graphs work)

Not part of the pilot deliverable. This is the paper's main test, kept here for the next stage.

- Each month, they rank stocks by similarity and cut them into five groups, using cutoffs from the earlier distribution of scores. The most-changed group is B1 and the least-changed is B5.
- A stock enters a portfolio the month after its filing is public and stays for 3 months. Because filings arrive all year, the portfolios overlap and are rebalanced monthly.
- Each month the long-short return is B5 minus B1. That produces one time series of monthly returns, which they regress on risk factors: the market, size, value, momentum, liquidity, and later a five-factor set.
- The intercept of that regression is the alpha. A positive, significant alpha means the non-changers beat the changers by more than those known risk exposures explain. They report this both equal-weighted and value-weighted.

With 19 firms this would be one long-short trade of four stocks a side a year and is for testing code only. Use Ken French monthly factors (market, size, value, momentum, profitability, investment; the liquidity factor is not in that library), Newey–West standard errors, and run 3- and 12-month holds.

## Design choices and proposed changes

This project uses raw filings from EDGAR (so word order and sections are available), a recent window, and, in the full project, a comparison with other published predictors (Open Asset Pricing).

| # | Proposed change | Why | In this README |
| --- | --- | --- | --- |
| 1 | One bin convention, B1 most changed | Method text, charts and code all read bins the same way | Yes |
| 2 | Monthly returns with factor alphas and t-statistics | Raw averages cannot separate the signal from market exposure | Later phase |
| 3 | Compare post-2014 returns with in-sample and with other published predictors | Shows whether the effect outlasted publication and isn't a known predictor under another name | Full project |
| 4 | Rank within each year before binning | Cosine scores sit very close to 1 | Yes (bin definition) |
| 5 | Report uncertainty and word conclusions to match | Avoid claiming support without a test | Partly (pooled graph shows 95% CIs and a B5 − B1 p-value from yearly basket differences; factor test is later) |
| 4b | Rank change relative to each firm's own history | Raw similarity mostly ranks firms by writing style | Yes (`bin_basis: firm_relative`) |
| 4c | Use returns in excess of the S&P 500 | Raw returns mix in the market | Yes (`excess_return_pct`, `plot_return: excess`) |
| 6 | Point-in-time firm universe | Avoid survivorship bias | Full project |
| 7 | "What changed" viewer: sentences added and removed between two years | Lets a person check a low score by eye | Stretch, task T8 below |
| 8 | Section-level similarity for Risk Factors (Item 1A) | The paper's strongest results come from that section | Yes (Item 1A + Item 7 scored; per-section columns saved) |
| 9 | Sentiment, uncertainty and length controls | Tests whether tone explains the result | Stretch |
| 10 | Small Streamlit app | Easier to post and explore | Stretch |

**T8 (stretch): diff viewer.** For a chosen firm and year, write an HTML file listing sentences added and removed between the two cleaned 10-Ks, using `difflib`. Save to `outputs/diffs/{TICKER}_{FY}.html`. Use it to review the three lowest-similarity rows from T3.

## Threats to validity

The first three are the threats named in the proposal (`PROPOSAL.md`, §4), with the same checks. The rest come from building the pilot and from our self-audit (`audits/01_self_audit.md`). Every specification we have run is in `specs_tried.md`.

### Threats from the proposal

- **The benchmark assumes every firm has a beta of 1.** All 19 firms are in the S&P 500, and excess return subtracts the index's return, so low-beta firms such as Coca-Cola look weak in strong years without anything going wrong. If steady, low-beta firms tend to land in B5 and volatile firms in B1, the spread partly measures beta. *Check (planned):* estimate each firm's beta from the 36 months before each filing and rerun the bin comparison on beta-adjusted returns.
- **The 2020 Regulation S-K amendments.** The SEC's 2020 rules made most firms rewrite their Item 1A risk factors. Ranking within each year cancels the shared part of that shock, but the 2020 rewrite then sits in every firm's baseline (`prior_median_change`) from FY2021 on.
- **Small denominators in relative change.** `rel_change` divides this year's change by the firm's usual change. For a firm whose 10-K barely changes, both are close to zero, so a few edited sentences can produce a large ratio and put the firm in B1. *Check:* compare against bins on raw similarity, which has no denominator (done: B5 − B1 is +8.1 pp on raw bins vs +10.8 pp firm-relative over the same years, `specs_tried.md`); setting a minimum on the usual change is planned.

### Sample and selection

- **Survivorship.** The 19 firms were chosen in 2026, and each had to file an original 10-K for every year FY2015–FY2025. So the sample has no firms that failed, were acquired or were delisted, which are the cases where large 10-K rewrites (restructuring, distress) are most likely to come before bad returns. That probably makes B1 look better than it would in a full sample and shrinks the spread. None of the 19 firms delists, so the gap in CRSP delisting returns described below doesn't affect them. *Fixed in the full sample:* a point-in-time universe that keeps firms which later leave (`config_full.yaml`, `src/pilot/universe.py`).
- **Small, hand-picked sample.** 190 scored filings (114 binned and with a return, 95 of them with a full 12-month window) from 19 large, stable firms chosen for clean data. The graphs illustrate the method and prove the pipeline; they are not evidence about the effect, and they say nothing about the typical company. Each firm graph has six points; FY2016–FY2017 only build each firm's history.

### Look-ahead and timing

- **Return window start.** The window starts at the end of the filing month. For 8 of 114 filings the 10-K was filed on the month's last trading day, so if it was filed after the close, the start price is from before the filing was public. *Planned fix:* start at the next month-end in that case and check the SEC acceptance time.
- **Ranking within the fiscal year.** Firms are ranked against every firm in the same fiscal year, and filing dates in a year are up to about five weeks apart, so an early filer's bin depends on filings that came later. The paper sets cutoffs from an earlier distribution of scores (sources disagree on whether that is the prior month or the prior year; confirm against the paper before the full project). *Fixed in the full sample:* `bin_cutoffs: prior_year` in `config_full.yaml` uses the previous filing year's cutoffs.

### The signal

- **Format breaks count as change.** PFE moved its MD&A from the EX-13 "Financial Review" (about 45,000 words, including a glossary) into Item 7 (about 15,000 words) in FY2020, and that move stays in its firm-relative baseline, so FY2020–FY2022 look large next to its calm pre-2020 years. HON redesigned its 10-K for FY2020 (MD&A moved ahead of Risk Factors and shrank from about 8,000 to about 2,500 words), and PEP condensed Item 1A from about 14,600 to about 7,000 words the same year. These are real changes in the filings but formatting decisions, not news. The coverage report lists these years. *Planned check:* rerun without PFE FY2020 and HON FY2020.
- **Text coverage.** Only Item 1A and Item 7 of the 10-K are scored. Business, legal proceedings, financial-statement notes, the proxy statement and 10-Qs (which the paper also used) are not in the signal.
- **Heading rules are per layout.** Section boundaries were checked against these 19 firms' layouts. A new firm may need a new heading pattern in `t2_sections.py`; a missing section shows up as a gap, not a silent fallback.

### Returns

- **Spin-offs.** CRSP treats a spin-off as a distribution in `ret`, and the pipeline doesn't check it. Windows that may be affected include PFE (Viatris, 2020) and MRK (Organon, 2021). *Planned check:* compare those windows against CRSP distribution records.
- **CRSP coverage.** The CRSP file ends 2024-12, so filings from 2025 on have no return window and FY2023 windows are partial. It also keeps only SHRCD 10/11 stocks priced at $1 or more, so American Tower (AMT) is excluded (19 firms): our file has no rows after December 2011 under its PERMNO (86111) or its PERMCO (34770), so linking by PERMCO doesn't bring it back. It became a REIT in 2012, which CRSP normally codes outside SHRCD 10/11; that code hasn't been checked in `msenames` yet. The same filter leaves REITs generally out of the full sample.
- **Most delisting returns are missing from our CRSP file.** Of 9,243 stocks whose rows end before December 2024, only 989 have a delisting code on their last row. Delisting months usually have no price, and rows with no price were dropped, so `ret_adj` loses the delisting return. Example: Silicon Valley Bank's last row is February 2023 at $288. The 19 pilot firms are unaffected. The full-sample code reads `data/crsp_delist.csv` (see `README_DATA.md`) and lists every exit it can't verify.
- **Last window may be partial.** FY2025 filings come out around March 2026, so their 12-month window runs past the latest prices. Partial windows are shown hatched and left out of every statistic.

### Statistics

- **Firm-years are not independent.** The pooled Welch test treats every firm-year as a separate observation, but firms in the same year share the market's return and each firm appears in several years, so a pooled test makes the confidence intervals too narrow. *Fixed:* B5 − B1 is now tested on the yearly basket differences (`basket_spread_test` in `t6_plot.py`, reported in `plot.json`). On CRSP data, with five full filing years (2019–2023): +10.8 pp, 95% CI −45 to +66, p = 0.62, against p = 0.35 for the pooled Welch test. With only five years the test has little power.
- **Outliers drive the means.** A few large returns (META +150, COP +71, AMZN +57 pp) move the bin means; on medians B5 − B1 is +3.2 pp, not +10.8.
- **The basket chart is not an investable strategy.** It compounds 12-month holds as if they ran back to back, but they overlap or leave gaps, so it is illustrative only.
- **Specification search.** We tried several alternatives (`specs_tried.md`). Some, such as Item 1A alone, show larger spreads than the headline. The headline stays as set in `config.yaml`; none of the specifications is significant at 5%.

## References

- Cohen, Malloy & Nguyen (2020), [Lazy Prices](https://www.nber.org/papers/w25084), *Journal of Finance* 75(3).
- [sec-edgar-downloader documentation](https://sec-edgar-downloader.readthedocs.io/)
- [SEC: Accessing EDGAR Data](https://www.sec.gov/edgar/searchedgar/accessing-edgar-data.htm)
- Chen & Zimmermann, [Open Source Cross-Sectional Asset Pricing](https://www.federalreserve.gov/econres/feds/open-source-cross-sectional-asset-pricing.htm) (full project).
