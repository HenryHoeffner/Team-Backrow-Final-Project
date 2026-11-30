"""T4: rank firms within each fiscal year into bins. Bin 1 = most changed, Bin 5 = least.

Two bases are computed and saved; `bin_basis` in config.yaml picks which one is `bin`:

- raw: rank on similarity to the prior-year 10-K. A firm whose 10-K is always wordier
  in its changes (INTC) lands in B1 almost every year, so this mostly ranks firms.
- firm_relative: rank on this year's change (1 - similarity) divided by the firm's median
  change in its *earlier* scored years. "PFE changed 5.6x its usual amount" beats
  "INTC changed its usual amount". Only earlier years are used, so there is no lookahead.
"""
from __future__ import annotations

import logging
import math

import pandas as pd

from pilot.config import Config, write_report

log = logging.getLogger("pilot.t4_bins")
N_BINS = 5


def firm_relative_change(sim: pd.DataFrame, measure: str = "cosine_sim",
                         min_history: int = 2) -> pd.DataFrame:
    """Add change = 1 - measure, prior_median_change (the firm's median change over its
    earlier scored years) and rel_change = change / prior_median_change. rel_change is NaN
    until the firm has `min_history` earlier scored years."""
    s = sim.sort_values(["ticker", "fy"]).copy()
    s["change"] = 1.0 - s[measure]
    s["prior_median_change"] = s.groupby("ticker")["change"].transform(
        lambda c: c.shift(1).expanding(min_periods=min_history).median())
    base = s["prior_median_change"].where(s["prior_median_change"] > 0)
    s["rel_change"] = s["change"] / base
    return s


def assign_bins(sim: pd.DataFrame, measure: str = "cosine_sim",
                descending: bool = False) -> tuple[pd.DataFrame, list[dict]]:
    """Within each fy, rank on `measure` so the most-changed filing gets rank 1: ascending for
    a similarity, descending for a change score. Ties break alphabetically by ticker; then
    bin = ceil(5 * rank / n). Rows where `measure` is NaN get no rank or bin.
    Returns (table, ties)."""
    parts, ties = [], []
    scored = sim[sim[measure].notna()]
    for fy, g in scored.groupby("fy", sort=True):
        key = -g[measure] if descending else g[measure]
        g = g.assign(_k=key).sort_values(["_k", "ticker"], kind="mergesort").drop(columns="_k")
        n = len(g)
        g["rank"] = range(1, n + 1)
        g["bin"] = [math.ceil(N_BINS * r / n) for r in g["rank"]]
        for value, tg in g.groupby(measure):
            if len(tg) > 1:
                ties.append({"fy": int(fy), "value": float(value), "tickers": sorted(tg["ticker"])})
                log.warning("tie in FY%s on %s=%s: %s (broken alphabetically)", fy, measure, value,
                            sorted(tg["ticker"]))
        parts.append(g)
    unscored = sim[sim[measure].isna()]
    out = pd.concat(parts + [unscored]) if parts else sim.assign(rank=pd.NA, bin=pd.NA)
    out["rank"] = out["rank"].astype("Int64")
    out["bin"] = out["bin"].astype("Int64")
    return out.sort_values(["ticker", "fy"]).reset_index(drop=True), ties


def assign_bins_prior_year(sim: pd.DataFrame, measure: str, year: pd.Series,
                           descending: bool = False) -> pd.DataFrame:
    """Bin each filing with the quintile cutoffs of the previous filing year's scores, so a filing's
    bin never depends on filings made after it (with mixed fiscal year ends, ranking within a fiscal
    year would). The first filing year has no cutoffs and no bins, and bins need not be equal-sized.
    Rows where `measure` is NaN get no bin."""
    out = sim.copy()
    key = sim[measure] if descending else -sim[measure]  # higher = more changed
    bins = pd.Series(pd.NA, index=sim.index, dtype="Int64")
    for y in sorted(year.unique()):
        ref = key[(year == y - 1) & key.notna()]
        now = key[(year == y) & key.notna()]
        if len(ref) < N_BINS or now.empty:
            continue
        cuts = ref.quantile([i / N_BINS for i in range(1, N_BINS)])
        bins[now.index] = 1 + sum((now <= c).astype(int) for c in cuts)
    out["bin"] = bins
    out["rank"] = pd.array([pd.NA] * len(out), dtype="Int64")
    return out


def _member(cfg: Config, sim: pd.DataFrame, year: pd.Series) -> pd.Series:
    """True where the firm is in the universe in the filing's year. A firm's earlier filings still
    feed its own history; they are just not ranked."""
    firms = {f.ticker: f for f in cfg.firms}
    return pd.Series([t in firms and firms[t].is_member(int(y)) for t, y in zip(sim["ticker"], year)],
                     index=sim.index, dtype=bool)


def run_bins(cfg: Config) -> pd.DataFrame:
    from pilot.cli import CheckFailed

    p = cfg.paths
    sim = pd.read_parquet(p.similarity)
    sim = sim.drop(columns=[c for c in sim.columns if c in {
        "rank", "bin", "bin_raw", "bin_relative", "change", "prior_median_change", "rel_change"}])
    measure = f"{cfg.bin_measure}_sim"

    def binned_on(table: pd.DataFrame, col: str, descending: bool) -> tuple[pd.DataFrame, list[dict]]:
        year = pd.to_datetime(table["filing_date"]).dt.year
        table = table.assign(_score=table[col].where(_member(cfg, table, year)))
        if cfg.bin_cutoffs == "prior_year":
            got, ties = assign_bins_prior_year(table, "_score", year, descending), []
        else:
            got, ties = assign_bins(table, "_score", descending)
        return got.drop(columns="_score"), ties

    raw, ties_raw = binned_on(sim, measure, False)
    rel = firm_relative_change(sim, measure, cfg.relative_min_history)
    rel, ties_rel = binned_on(rel, "rel_change", True)
    rel = rel.merge(raw[["ticker", "fy", "bin"]].rename(columns={"bin": "bin_raw"}), on=["ticker", "fy"])
    rel = rel.rename(columns={"bin": "bin_relative"}).drop(columns="rank")
    rel["bin"] = rel["bin_relative"] if cfg.bin_basis == "firm_relative" else rel["bin_raw"]
    binned = rel.sort_values(["ticker", "fy"]).reset_index(drop=True)
    binned.to_parquet(p.similarity, index=False)

    # ---- check
    with_bins = binned[binned["bin"].notna()]
    if cfg.bin_cutoffs == "prior_year":
        # Bins are set per filing year and unequal in size, so the ceil(5*rank/n) check doesn't apply;
        # each filing year after the first must use all five bins.
        by = pd.to_datetime(with_bins["filing_date"]).dt.year
        counts = with_bins.groupby(by)["bin"].value_counts().unstack(fill_value=0).sort_index(axis=1)
        short = [int(y) for y, r in counts.iterrows() if (r > 0).sum() < N_BINS]
        write_report(cfg, "bins", {
            "measure": measure, "basis": cfg.bin_basis, "min_history": cfg.relative_min_history,
            "cutoffs": cfg.bin_cutoffs, "ties": [], "years_without_full_bins": {}, "filing_years_missing_a_bin": short,
            "bin_counts_by_filing_year": {int(y): {int(b): int(n) for b, n in r.items()} for y, r in counts.iterrows()},
            "years_without_bins": [], "q1_counts": None, "q1_counts_raw": None})
        print("\n[T4 check] bins from the previous filing year's cutoffs; firms per bin by filing year:")
        print(counts.to_string())
        if with_bins.empty or short:
            raise CheckFailed(f"no bins, or filing years that don't use all five: {short}")
        return binned
    per_year = with_bins.groupby("fy")["bin"].apply(lambda b: sorted(int(x) for x in b)).to_dict()
    # With n firms in a year the bins must be exactly ceil(5 * rank / n) for rank 1..n
    # (one firm per bin when n = 5, four per bin when n = 20).
    bad = {fy: b for fy, b in per_year.items()
           if b != [math.ceil(N_BINS * r / len(b)) for r in range(1, len(b) + 1)]}
    no_bin_years = sorted(set(binned["fy"]) - set(per_year))
    ties = ties_rel if cfg.bin_basis == "firm_relative" else ties_raw
    q1_counts = with_bins[with_bins["bin"] == 1]["ticker"].value_counts().to_dict()
    q1_counts_raw = binned[binned["bin_raw"] == 1]["ticker"].value_counts().to_dict()
    write_report(cfg, "bins", {
        "measure": measure, "basis": cfg.bin_basis, "min_history": cfg.relative_min_history,
        "cutoffs": cfg.bin_cutoffs, "ties": ties, "bins_per_year": per_year, "years_without_full_bins": bad,
        "years_without_bins": no_bin_years, "q1_counts": q1_counts, "q1_counts_raw": q1_counts_raw,
    })
    label = ("change vs the firm's own earlier years" if cfg.bin_basis == "firm_relative"
             else measure)
    print(f"\n[T4 check] bins on {label}; B1 = most changed")
    print(binned.pivot(index="ticker", columns="fy", values="bin").to_string())
    if cfg.bin_basis == "firm_relative":
        print("\nchange relative to the firm's earlier median (x times usual):")
        print(binned.pivot(index="ticker", columns="fy", values="rel_change").round(2).to_string())
        print(f"\nYears without bins (firms still building {cfg.relative_min_history} years of history): "
              f"{no_bin_years or 'none'}")
    sizes = {fy: len(b) for fy, b in per_year.items()}
    print(f"[T4 check] firms binned per year: {sizes}")
    print(f"[T4 check] every binned year has bins ceil(5*rank/n), B1-B5 all used: {not bad} {bad or ''}")
    print(f"[T4 check] B1 count by firm: {q1_counts} (raw similarity bins: {q1_counts_raw})")
    print(f"[T4 check] ties: {ties or 'none'}")
    if bad:
        raise CheckFailed(f"bins not 1..5 in years {sorted(bad)}")
    return binned
