"""Rerun the pooled B5 - B1 comparison under each specification listed in specs_tried.md.

Reads data/similarity.parquet and data/returns.parquet (written by `make all`) and reuses the
pipeline's own functions (t4 binning, t6 statistics), so each row differs from the headline
only in the one choice it names. Prints a Markdown table. The test is the t-test on yearly B5 - B1 basket
differences; the pooled Welch p-value is kept as a descriptive column.

    PYTHONPATH=src .venv/bin/python scripts/specs_tried.py
"""
from __future__ import annotations

import pandas as pd

from pilot.t4_bins import assign_bins, firm_relative_change
from pilot.t6_plot import basket_spread_test, q5_minus_q1

SIM = pd.read_parquet("data/similarity.parquet")
RET = pd.read_parquet("data/returns.parquet")
BASE = SIM.drop(columns=[c for c in SIM.columns if c in {
    "rank", "bin", "bin_raw", "bin_relative", "change", "prior_median_change", "rel_change"}])


def spec(measure: str, basis: str, min_history: int = 2, min_fy: int = 0) -> pd.DataFrame:
    """One bin per firm-year for this measure/basis, joined to returns (full windows only)."""
    s = BASE.copy()
    if basis == "raw":
        s, _ = assign_bins(s, measure)
    elif basis == "raw_desc":  # a change score where higher = more changed toward bad news (B1)
        s, _ = assign_bins(s, measure, descending=True)
    else:
        s = firm_relative_change(s, measure, min_history)
        s, _ = assign_bins(s, "rel_change", descending=True)
    df = RET.merge(s[["ticker", "fy", "bin"]], on=["ticker", "fy"], how="inner", validate="one_to_one")
    return df[~df["partial"] & df["bin"].notna() & (df["fy"] >= min_fy)]


SPECS = [
    ("Headline: cosine, Item 1A + 7 combined, firm-relative, min history 2", "cosine_sim", "firm_relative", 2),
    ("Raw similarity bins (`bin_basis: raw`), same years as headline", "cosine_sim", "raw", 2, 2018),
    ("Raw similarity bins (`bin_basis: raw`), all scored years", "cosine_sim", "raw", 2),
    ("Firm-relative, `relative_min_history: 1`", "cosine_sim", "firm_relative", 1),
    ("Firm-relative, `relative_min_history: 3`", "cosine_sim", "firm_relative", 3),
    ("Jaccard instead of cosine, firm-relative", "jaccard_sim", "firm_relative", 2),
    ("Jaccard instead of cosine, raw", "jaccard_sim", "raw", 2),
    ("Item 1A (Risk Factors) only, firm-relative", "cosine_risk_factors", "firm_relative", 2),
    ("Item 7 (MD&A) only, firm-relative", "cosine_mdna", "firm_relative", 2),
]
# Loughran-McDonald rows (specs_tried.md section 6, written before any LM result). They need the
# dictionary in data/lm/ (make lm-dictionary) and a rerun of `make score`.
if "lm_cosine_sim" in SIM.columns:
    SPECS += [
        ("LM: cosine on dictionary words only, firm-relative", "lm_cosine_sim", "firm_relative", 2),
        ("LM: rise in negative-word share (B1 = largest rise)", "d_lm_negative", "raw_desc", 2, 2018),
        ("LM: rise in uncertainty-word share (B1 = largest rise)", "d_lm_uncertainty", "raw_desc", 2, 2018),
        ("LM: rise in litigious-word share (B1 = largest rise)", "d_lm_litigious", "raw_desc", 2, 2018),
        ("LM: share of added words that are negative (B1 = highest)", "lm_negative_added_pct", "raw_desc", 2, 2018),
    ]

print("| Specification | Years | B1 n | B5 n | B1 mean | B5 mean | B5 − B1 (pp) | 95% CI (yearly baskets) "
      "| p (yearly baskets) | Welch p (descriptive) |")
print("|---|---|---|---|---|---|---|---|---|---|")
for label, *args in SPECS:
    df = spec(*args)
    r, t = q5_minus_q1(df, "bin"), basket_spread_test(df, "bin")
    m = df.groupby("bin")["excess_return_pct"].mean()
    yrs = f"FY{df['fy'].min()}–FY{df['fy'].max()}"
    print(f"| {label} | {yrs} | {r['n1']} | {r['n5']} | {m[1]:+.2f} | {m[5]:+.2f} | {r['diff']:+.2f} | "
          f"{t['ci_low']:+.1f} to {t['ci_high']:+.1f} | {t['p']:.2f} | {r['p']:.2f} |")
