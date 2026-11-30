# Specifications tried

Every specification we have run, not only the one we report. The headline is the setting in `config.yaml`. Each alternative below changes one choice and keeps everything else the same.

## 1. How the headline specification got here

The order in which choices were made, from the git history.

| Date | Commit | Change | Why | Seen before deciding |
|---|---|---|---|---|
| Nov 6 | `176970a`–`7f19075` | First version: 5 firms (INTC, PFE, JPM, MCD, CAT), FY2020–2025, whole 10-K, cosine similarity, bins ranked on raw similarity | Proof of concept | Nothing yet |
| Nov 7 | `6ba8c8d` | Score Item 1A (Risk Factors) + Item 7 (MD&A) only; extend to FY2015–2025 | The paper's strongest results come from these sections; whole-10-K scores mix in boilerplate and financial tables. More years give each firm a history | Similarity scores |
| Nov 7 | `1a0ffb0` | Bin on change relative to the firm's own earlier years (`bin_basis: firm_relative`, `relative_min_history: 2`) instead of raw similarity | On raw similarity INTC was in B1 in 6 of 10 years, so bins ranked firms by writing style, not events | Bin counts. Returns (T5, `6f6c549`) had already been computed, so we can't prove they played no role |
| Nov 7 | `26b2ef6` | Returns in excess of SPY instead of raw returns | The claim is about returns relative to the market | Returns |
| Nov 7 | `ceb008f` | 5 → 20 firms across 10 sectors | Five firms are too few for any pooled comparison | Results on 5 firms |

The raw-similarity bins (`bin_raw`) have been kept and reported next to the headline since `1a0ffb0`, in `app_data/plot.json` and the dashboard's switch.

## 2. Results under each specification

B5 − B1 in 12-month excess return over the S&P 500 (CRSP), percentage points. Full return windows only. The test is a t-test on the yearly B5 − B1 basket differences: each filing year's B5 basket average minus its B1 basket average, one number per year, because firm-years in the same year are not independent (self-audit #7). The pooled Welch p-value, which treats every firm-year as independent, is kept as a descriptive column.

| Specification | Years | B1 n | B5 n | B1 mean | B5 mean | B5 − B1 (pp) | 95% CI (yearly baskets) | p (yearly baskets) | Welch p (descriptive) |
|---|---|---|---|---|---|---|---|---|---|
| **Headline:** cosine, Item 1A + 7 combined, firm-relative, `relative_min_history: 2` | FY2018–FY2022 | 15 | 20 | −7.96 | +2.81 | **+10.77** | −44.7 to +66.2 | 0.62 | 0.35 |
| Raw similarity bins (`bin_basis: raw`), same years as headline | FY2018–FY2022 | 15 | 20 | −2.86 | +5.28 | +8.14 | −28.3 to +44.5 | 0.57 | 0.47 |
| Raw similarity bins (`bin_basis: raw`), all scored years | FY2016–FY2022 | 21 | 28 | +0.52 | +3.62 | +3.10 | −20.6 to +26.8 | 0.76 | 0.71 |
| Firm-relative, `relative_min_history: 1` | FY2017–FY2022 | 18 | 24 | −7.85 | +0.88 | +8.73 | −33.5 to +51.0 | 0.62 | 0.37 |
| Firm-relative, `relative_min_history: 3` | FY2019–FY2022 | 12 | 16 | −9.02 | +3.06 | +12.08 | −69.8 to +94.0 | 0.67 | 0.39 |
| Jaccard instead of cosine, firm-relative | FY2018–FY2022 | 15 | 20 | −12.78 | −6.67 | +6.11 | −12.0 to +24.2 | 0.40 | 0.43 |
| Jaccard instead of cosine, raw | FY2016–FY2022 | 21 | 28 | −5.64 | +10.31 | +15.96 | −6.0 to +37.9 | 0.13 | 0.05 |
| Item 1A (Risk Factors) only, firm-relative | FY2018–FY2022 | 15 | 20 | −9.85 | +1.83 | +11.68 | −32.0 to +55.4 | 0.50 | 0.35 |
| Item 7 (MD&A) only, firm-relative | FY2018–FY2022 | 15 | 20 | −3.15 | +4.46 | +7.61 | −45.8 to +61.0 | 0.71 | 0.50 |

The headline row and the raw same-years row match `app_data/plot.json`. Firm-relative bins start in FY2018 because a firm needs two earlier scored years; raw bins exist from FY2016, which is why the all-years raw row has more firm-years. CRSP prices end in December 2024, so FY2022 filings (filed early 2023) are the last with a full 12-month window. With 19 firms, B1 holds three firms a year and the other bins four.

**How to read this.** No specification is significant at 5% on the yearly basket test (the smallest p is 0.13, Jaccard raw). Only the descriptive Welch test on Jaccard raw reaches p = 0.05, and that test overstates precision. All nine point the predicted way (B5 > B1). The two largest spreads, Jaccard raw and `relative_min_history: 3`, are alternatives, not the headline. We keep the headline as fixed in `config.yaml` before these alternatives were run; picking the best-looking row after the fact would be specification search. With five yearly observations per test, none of this is evidence either way.

**Reproduce:** run `make all` once (it writes `data/`), then

```bash
PYTHONPATH=src .venv/bin/python scripts/specs_tried.py
```

The script reuses the pipeline's own binning (`t4_bins.py`) and statistics (`t6_plot.py`). Prices are the cached CRSP `data/prices_monthly.csv` (latest month December 2024).

## 3. Choices not varied yet

| Choice | Current setting | Planned check |
|---|---|---|
| Firm universe | 19 hand-picked large firms that file through FY2025 | Point-in-time universe, keeping firms that later delist (self-audit #3); rule in section 4 |
| Bin cutoffs | Ranked within each fiscal year | Cutoffs from the previous year's scores, so a filing is binned when it is public (self-audit #2) |
| Mean vs median | Means | Medians and trimmed means; on medians B5 − B1 is +3.2 pp (self-audit #8) |
| Format breaks | All filings kept | Drop PFE FY2020 and HON FY2020 (self-audit #10) |
| Return window start | End of the filing month | Next month-end when filed on the month's last trading day (self-audit #1) |
| Market adjustment | Excess over SPY (beta = 1) | Beta from the 36 months before each filing (proposal §4) |
| Return window | 12 months | 3-month holds, as in the paper's calendar-time portfolios |

Each will get a row in section 2 when it is run, whatever it shows.

## 4. Full-sample rule (written before any full-sample result)

Set in `config_full.yaml`. Drafted on Nov 30, 2026, before the run. No full-sample similarity score or result existed when this was written: the code was tested on the real universe with made-up scores only. The 19-firm results in section 2 had been seen.

| Choice | Rule | Why |
|---|---|---|
| Universe | For each filing year 2018–2023, the 500 largest companies (PERMCO) by CRSP market cap at the prior December month-end, NYSE/AMEX/NASDAQ, SHRCD 10/11, price ≥ $1 | Uses only information available before the filings. 2018 only supplies the first cutoffs |
| Company matching | CRSP names to EDGAR's historical 10-K filer lists (`src/pilot/cik_link.py`); 7 names looked up by hand. Where a parent and a subsidiary both file, the parent's 10-K | Public data, and firms that left match about as often as firms that stayed |
| Section rules | The pilot's rules first; looser heading rules only where those find nothing | Raised 10-Ks with both sections from 83% to 99% in a 25-firm test; changes none of the 19 pilot firms |
| Known exclusions | REITs and foreign-incorporated firms (share code), firms with no CIK link, filings where Item 1A or Item 7 isn't found | Each is listed in the coverage report |
| Text and score | Unchanged: cosine on Item 1A + Item 7, relative to the firm's earlier median, two earlier years | Same signal as the headline |
| Bin cutoffs | Quintiles of the **previous filing year's** scores | With mixed fiscal year ends, ranking within a fiscal year would use later filings |
| Fiscal year | Compustat rule: a year ending January–May belongs to the year before | Keeps 52/53-week firms from skipping or repeating a year |
| Firms that leave | Kept. Delisting return, then the proceeds are held in the S&P 500 to the end of the 12 months | Dropping them would bring survivorship bias back |
| Exits with no delisting return | 0%, listed by name; rerun at −30% and −100% as a check | Our CRSP file lost most delisting returns (`README_DATA.md`) |
| Main test | Unchanged: t-test on yearly B5 − B1 basket differences, filing years 2019–2023 | Still only five observations, so a larger sample reduces noise within each year but not the small number of years |

## 5. Full-sample results (Nov 30, 2026)

592 firms, 2,282 ranked 10-Ks filed 2019–2023, all with full 12-month windows. B5 − B1 in percentage points of 12-month return over the S&P 500; the test is the t-test on five yearly basket differences. Every specification run is listed. Source: `app_data/full_results.json`, from `python -m pilot.full_results config_full.yaml`.

| Specification (one change from the headline) | Filings | B1 mean | B5 mean | B5 − B1 | 95% CI | p | On medians |
|---|---|---|---|---|---|---|---|
| **Headline: cosine, Item 1A + 7, vs own past, prior-year cutoffs** | 2,282 | −2.76 | −3.67 | +0.18 | −4.1 to +4.5 | 0.91 | +0.8 |
| Ranked within each fiscal year (as in the 19-firm pilot) | 2,282 | −4.17 | −4.17 | +0.40 | −3.5 to +4.3 | 0.79 | +0.3 |
| Raw similarity bins (every scored filing) | 2,385 | −3.71 | −2.54 | +3.30 | −4.3 to +10.9 | 0.29 | +3.5 |
| Jaccard instead of cosine | 2,282 | −2.86 | −4.83 | −1.94 | −6.8 to +3.0 | 0.33 | −1.8 |
| Item 1A (Risk Factors) only | 2,282 | −4.24 | −1.75 | +0.59 | −4.9 to +6.1 | 0.78 | +4.0 |
| Item 7 (MD&A) only | 2,282 | −3.42 | −4.61 | −0.07 | −5.9 to +5.8 | 0.98 | +1.2 |
| One year of history instead of two | 2,338 | −2.26 | −4.18 | −0.06 | −3.7 to +3.6 | 0.97 | +0.6 |
| Three years of history instead of two | 2,223 | −2.61 | −4.21 | −0.54 | −5.5 to +4.4 | 0.78 | +0.9 |
| Leave out filings whose length halved or doubled | 2,278 | −2.73 | −3.67 | +0.21 | −4.3 to +4.7 | 0.90 | +0.8 |
| Returns capped at the 1st and 99th percentiles | 2,282 | −3.03 | −3.94 | −0.19 | −4.0 to +3.6 | 0.89 | +0.8 |
| Unverified exits earn -30% | 2,282 | −3.38 | −4.21 | +0.13 | −4.6 to +4.9 | 0.94 | +1.0 |
| Unverified exits earn -100% (worst case) | 2,282 | −4.80 | −5.48 | +0.02 | −5.9 to +6.0 | 0.99 | +1.0 |
| Silicon Valley Bank's exit earns -100% | 2,282 | −3.05 | −3.67 | +0.56 | −3.7 to +4.8 | 0.73 | +0.9 |
| Leave out filing year 2019 | 1,820 | −2.00 | −3.29 | +0.45 | −5.8 to +6.7 | 0.83 | +0.8 |
| Leave out filing year 2020 | 1,826 | −5.32 | −4.75 | −0.76 | −5.9 to +4.3 | 0.67 | +1.4 |
| Leave out filing year 2021 | 1,839 | −2.40 | −4.16 | −0.64 | −6.1 to +4.8 | 0.73 | −0.4 |
| Leave out filing year 2022 | 1,830 | −3.36 | −5.17 | +1.31 | −3.0 to +5.7 | 0.41 | −2.2 |
| Leave out filing year 2023 | 1,813 | −1.28 | −0.95 | +0.52 | −5.7 to +6.7 | 0.81 | +2.4 |

B5 − B1 is the difference of yearly averages, so it can differ from B5 mean − B1 mean, which pools all years.

**How to read this.** The headline is +0.18 pp (p = 0.91): no sign of the effect among large US firms in 2019–2023. By filing year: 2019 −0.9, 2020 +3.9, 2021 +3.4, 2022 −4.4, 2023 −1.2. No row is significant at 5% (smallest p = 0.29). The pilot's +10.8 pp came mainly from 2023 (+83.1), where META returned 150 pp more than the S&P 500 in a four-firm basket; without 2023 the pilot's average is −7.3. The interval (about ±4 pp) is far tighter than the pilot's (−45 to +66) but rests on five years. Not tested: smaller firms, 10-Qs, beta or factor adjustment, and years before 2019.

**One rerun after seeing results.** The first full run gave −0.04 pp (p = 0.98, 2,283 filings). Reading section boundaries afterward showed the loose heading rules had taken cross-references for headings in four sections (AIG FY2016 and FY2017, SOFI FY2020, WMT FY2014). Fixing the rule changed those four of 10,566 sections and nothing else, and gave the numbers above. The fix was made because the text was wrong, not because of the result, and it doesn't change the conclusion.
