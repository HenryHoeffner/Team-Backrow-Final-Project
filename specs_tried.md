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

## 6. Loughran-McDonald measures (rules written Nov 30, 2026, before any LM result)

**Why.** Cohen, Malloy and Nguyen find the strongest signal in what firms *add*: changes that bring in negative, uncertain or litigious language, especially in Risk Factors. Our headline measures how much the text changed, not which way. Loughran and McDonald's word lists (Master Dictionary, SRAF, free for academic research) measure the direction. Code: `src/pilot/lm.py`; columns are added by T3 when the dictionary is in `data/lm/` (`make lm-dictionary`).

**What was seen before these rules.** Everything in sections 1–5, and analyses of one-month returns whose code was reverted. None of that work is committed. No LM measure had been computed on our data.

**Rules.**
- **The headline doesn't change.** Cosine on Item 1A + Item 7, firm-relative, 12-month return minus the S&P 500, yearly B5 − B1 test.
- **Exactly five LM rows are run and all are reported**, on the pilot first and then the full sample, with the same returns and test as the headline:
  1. Cosine on dictionary words only (drops names and numbers), firm-relative. B1 = most changed.
  2. **Primary LM row:** rise in the share of negative words from the prior year (`d_lm_negative`). B1 = largest rise.
  3. Rise in uncertainty-word share (`d_lm_uncertainty`). B1 = largest rise.
  4. Rise in litigious-word share (`d_lm_litigious`). B1 = largest rise.
  5. Share of added words that are negative (`lm_negative_added_pct`). B1 = highest.
- Rows 2–5 are already changes from the prior year, so they're ranked as they are (not against the firm's own past), within each fiscal year in the pilot and on the previous year's cutoffs in the full sample. They start in the same year as the headline (FY2018 in the pilot) so the rows compare the same filings.
- **How to read them.** Five tests at 5% give about a one-in-four chance that at least one comes out "significant" by luck. None replaces the headline; a row that disagrees with the others is a lead to check, not a result.
- **Words match by lowercase spelling.** LM words are uppercase and include no apostrophes; our tokenizer keeps forms like "company's", which then don't match. The share of words found in the dictionary is reported (`lm_coverage_pct`) so a matching problem shows up.

### Pilot results (Nov 30, 2026)

Dictionary: `Loughran-McDonald_MasterDictionary_1993-2025.csv` (86,553 words; 2,345 negative, 347 positive, 297 uncertainty, 903 litigious). 96% of the words in our sections are in the dictionary (median), so the word matching works. Rescoring left all 19 earlier columns of `similarity.parquet` unchanged. Same filings, returns and test as the headline (12-month return minus the S&P 500, yearly B5 − B1, FY2018–FY2022, 3–4 firms per basket). Source: `scripts/specs_tried.py`.

| Specification | B1 mean | B5 mean | B5 − B1 (pp) | 95% CI | p |
|---|---|---|---|---|---|
| Headline (for reference) | −7.96 | +2.81 | +10.77 | −44.7 to +66.2 | 0.62 |
| 1. Cosine on dictionary words only, firm-relative | −7.33 | −0.93 | +6.39 | −44.4 to +57.1 | 0.74 |
| **2. Rise in negative-word share (primary)** | +2.15 | +1.85 | **−0.30** | −47.9 to +47.3 | **0.99** |
| 3. Rise in uncertainty-word share | −0.84 | −1.39 | −0.55 | −42.6 to +41.5 | 0.97 |
| 4. Rise in litigious-word share | −0.34 | −10.26 | −9.92 | −27.1 to +7.2 | 0.18 |
| 5. Share of added words that are negative | +1.90 | −10.23 | −12.13 | −43.8 to +19.5 | 0.35 |

None is significant. The primary row is flat. Rows 4 and 5 point the opposite way from the paper (the firms adding the most litigious or negative language did better), but with 19 firms they are noise; the full sample is the test.

## 7. Fixed 2014 cohort, filing years 2015–2024 (rules written Nov 30, 2026, before any cohort result)

Set in `config_cohort2015.yaml`; run with `make full-universe full FULL_CONFIG=config_cohort2015.yaml`. Its files go to `data/cohort2015/` and `outputs/cohort2015/`, so the published full sample (sections 4–5) and the pilot are untouched.

| Choice | Rule | Why |
|---|---|---|
| Companies | The 500 largest by CRSP market cap (PERMCO, NYSE/AMEX/NASDAQ, SHRCD 10/11, price ≥ $1) at December 31, 2014. Followed in every filing year they still trade at the prior December month-end, including after they drop out of the 500 largest; firms that join the 500 largest later are not added | A fixed starting group, chosen with information available at the start. Firms that later fail or are bought stay in until they leave. A size-based stand-in for the S&P 500, not index membership |
| Years | Filing years 2015–2023 tested (9 yearly observations); 2014 filings only set the first bin cutoffs. 2024 filings are scored and binned, and their returns are measured only through December 2024 (partial windows): shown on the charts, left out of the test | Prices stop where CRSP does, December 2024; no other price source is used. 2023 is the last filing year with full 12-month windows |
| 10-Ks | Fiscal years 2011–2024, filed by December 31, 2024 | 2014's cutoffs need FY2013 scores; one year of history needs FY2012's score, which needs FY2011 |
| Score and bins | Unchanged except history: cosine on Item 1A + Item 7, firm-relative, **one earlier year of history** (`relative_min_history: 1`), prior-year cutoffs | One year of history was chosen before this run (to avoid downloading FY2010). The published full sample uses two; with one it gave −0.06 pp (p = 0.97, section 5), which had been seen |
| Returns and test | Unchanged: 12-month return minus the S&P 500, yearly B5 − B1 t-test; exits with no delisting return at 0%, with −30% and −100% as checks | Same as section 4 |
| Reporting | Every row `pilot.full_results` produces: the headline, every robustness row (including two and three years of history, and leave-one-year-out), and the five Loughran-McDonald rows of section 6 | All results reported, whichever way they come out |

**What was seen before these rules:** everything in sections 1–6, including the published full sample's results for 2019–2023 (this cohort overlaps those years, with different rules for picking companies) and the pilot's Loughran-McDonald rows.

**Changes before any cohort result** (Nov 30, 2026):
- The run first ended with 2023 filings. It was extended to filings through December 2024, with returns still ending at CRSP's last month. Continuing prices past December 2024 with Yahoo Finance was considered and dropped: CRSP only.
- `pilot.full_results`: the robustness rows were fixed to filing years from 2019, the published sample's first test year. They now start at the config's first test year (2015 here, still 2019 for `config_full.yaml`), so every row covers the headline's years.
- `pilot.t1_download`: the manifest now leaves out 10-Ks on disk filed after `filed_through`. A stopped run with a later end date had downloaded some 2025 filings.

**After results:** any fix to the pipeline made after seeing cohort results (like the section-boundary fix in section 5) will be logged here with its reason and its effect.

### Results (Dec 1, 2026)

479 companies have ranked filings (498 of the 500 are linked to their SEC filings; EMC and Starwood, both bought in 2016, are not). 3,745 filings, filed 2015–2023, have full 12-month windows. The 393 filings from 2024 are measured only through December 2024 and stay out of the test. 96 stocks left the market during a window; 83 of those have no CRSP delisting return (0% assumed, checked at −30% and −100%). 16 filings came after the stock had stopped trading and have no return. Both sections were found in 97.1% of filings.

| Test (12-month return minus the S&P 500, yearly B5 − B1) | B5 − B1 (pp) | 95% CI | p | B5 > B1 |
|---|---|---|---|---|
| **Headline:** firm-relative, one year of history, prior-year cutoffs, 2015–2023 | **−0.70** | −4.7 to +3.3 | **0.70** | 3 of 9 years |
| Same filings, raw-similarity bins | +2.77 | −0.9 to +6.4 | 0.12 | 6 of 9 |
| Headline bins, 2019–2023 only (published full sample: +0.18, p = 0.91) | −0.81 | −9.8 to +8.2 | 0.82 | |
| Headline bins, 2015–2018 only | −0.56 | −3.2 to +2.1 | 0.55 | |
| 2024 filings, windows through Dec 2024 (about 10 months; one year, filings as observations, Welch test; descriptive only) | +2.73 | | 0.50 | |

Headline by filing year: 2015 −1.8, 2016 −0.4, 2017 +1.7, 2018 −1.8, 2019 −1.5, 2020 −11.1, 2021 +8.0, 2022 −3.3, 2023 +3.8.

None of the 27 robustness rows has p below 0.10. The lowest are raw-similarity bins (+2.62, p = 0.13), Jaccard (−3.39, p = 0.15) and Item 1A only (−2.86, p = 0.19). The five Loughran-McDonald rows run from −3.65 to +0.39 (p 0.30–0.82). Every row is in `outputs/cohort2015/app_data/full_results.json`.

**Fix after results:** robustness rows other than the history rows were using two years of history (the default in `pilot.full_results.rebin`) instead of the config's one, so each changed two things at once. This showed up as 3,699 filings in those rows against the headline's 3,745. The default now follows the config. Effect: within-year −0.71 → −0.78, Jaccard −2.59 → −3.39, Item 1A −2.91 → −2.86, Item 7 +1.12 → +1.33, LM cosine −1.15 → −0.92; no conclusion changes. The published full sample uses two years of history, so it is unaffected.

**Change after results: headline switched to plain cosine** (Dec 1, 2026). After seeing the results above, the team made plain cosine similarity the headline (`bin_basis: raw` in `config_cohort2015.yaml`): each filing is ranked on its cosine similarity to the prior-year 10-K, using the prior-year cutoffs as before, with no comparison to the firm's own past. This is a choice made after seeing the numbers, so its p-value is not a clean test. The pre-registered firm-relative headline (−0.70 pp, p = 0.70) stays in the robustness table as its own row. Plain cosine ranks every scored filing, including firms with no earlier year, so the sample grows from 3,745 filings and 479 firms to 3,778 filings and 482 firms; on the same 3,745 filings it is +2.77 pp (p = 0.12).

The robustness rows now vary plain cosine instead of firm-relative change (the history rows no longer apply and were dropped). The dashboard shows plain cosine only, for the pilot as well; the switch between bases was removed.

| Test (2015–2023, yearly B5 − B1) | B5 − B1 (pp) | 95% CI | p |
|---|---|---|---|
| **Headline: plain cosine, prior-year cutoffs** | **+2.62** | −0.9 to +6.2 | **0.13** |
| Ranked within each fiscal year | +3.52 | +0.7 to +6.4 | 0.02 |
| Jaccard instead of cosine | +0.05 | −5.5 to +5.6 | 0.98 |
| Item 1A only | +0.22 | −3.4 to +3.9 | 0.89 |
| Item 7 only | +0.64 | −3.6 to +4.9 | 0.74 |
| Firm-relative change (pre-registered headline) | −0.70 | −4.7 to +3.3 | 0.70 |
| Returns capped at 1st/99th percentiles | +3.34 | −0.2 to +6.9 | 0.06 |
| Unverified exits at −30% / −100% | +3.04 / +4.03 | | 0.09 / 0.05 |
| LM cosine on dictionary words | +1.75 | −2.0 to +5.5 | 0.31 |

Headline by filing year: 2015 +1.3, 2016 +3.5, 2017 +12.0, 2018 −2.4, 2019 +0.1, 2020 −0.5, 2021 +7.1, 2022 −1.5, 2023 +4.0 (6 of 9 years positive). (Corrected Dec 2, 2026: the first version of this line gave the yearly gaps on the 3,745 firm-relative filings instead of the headline's 3,778.) Leaving out one year at a time gives +1.45 (without 2017) to +3.25 (without 2018), p 0.08–0.25. The within-year row reaches p = 0.02, but it is one of many rows looked at after the switch, so it is not evidence on its own.

**Conclusion (Dec 2, 2026).** The team's conclusion, shown on the dashboard: B5 − B1 of +2.6 pp a year (p = 0.13) is about 1/8 of the "over 22% per year" (up to 188 basis points a month) that Cohen, Malloy and Nguyen report for 10-Ks from 1995–2014, and not statistically different from zero. Most of the effect appears to be gone since the paper became known, consistent with investors now watching for changes in these sections. Two rows were added to the robustness table to show the split around the paper's 2020 publication: filing years 2015–2019 +2.89 pp (95% CI −4.0 to +9.7, p = 0.31) and 2020–2023 +2.28 pp (−4.1 to +8.7, p = 0.34). These don't show a clean before-and-after within our years. The comparison with the paper is approximate: it uses monthly, factor-adjusted portfolios of firms of all sizes, and we use a 12-month return minus the S&P 500 for the 500 largest firms, so the gap can't be split between post-publication decay and the differences in sample and method.
