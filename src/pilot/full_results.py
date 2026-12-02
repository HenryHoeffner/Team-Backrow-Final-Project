"""Full sample: everything the dashboard shows, as aggregates, plus the robustness table.

    python -m pilot.full_results config_full.yaml

Writes full_results.json and full_bins.csv to the config's publish_dir (app_data/, committed, for the
published full sample; another run, like the fixed cohort, writes to its own folder). The JSON holds bin and
basket averages, test statistics and counts; full_bins.csv holds what comes from the SEC filings (names, scores
and bins). For the fixed cohort, filing_returns.csv adds each filing's 12-month return against the S&P 500
(results computed from CRSP, like the pilot's; the monthly CRSP series themselves are never written here).
"""
from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd
from scipy import stats

from pilot.config import Config, load_config, read_report
from pilot.t4_bins import _member, assign_bins, assign_bins_prior_year, firm_relative_change
from pilot.t6_plot import basket_spread_test, bin_baskets, bin_summary, q5_minus_q1

MIN_BASKET = 10  # a smaller basket's average would say too much about single stocks
PUBLISHED = 2020  # Cohen, Malloy and Nguyen, "Lazy Prices", Journal of Finance 75(3), 2020


def rebin(cfg: Config, sim: pd.DataFrame, measure="cosine_sim", basis="firm_relative", cutoffs="prior_year",
          min_history: int | None = None) -> pd.DataFrame:
    """ticker, fy, bin under one specification, with the pipeline's own functions. History defaults to the
    config's, so a robustness row changes only what it names."""
    min_history = cfg.relative_min_history if min_history is None else min_history
    s = sim.drop(columns=[c for c in ("rank", "bin", "bin_raw", "bin_relative", "change", "prior_median_change",
                                      "rel_change") if c in sim]).copy()
    col, desc = measure, False
    if basis == "firm_relative":
        s, col, desc = firm_relative_change(s, measure, min_history), "rel_change", True
    elif basis == "raw_desc":  # a change score where higher = more changed toward bad news (B1)
        desc = True
    year = pd.to_datetime(s["filing_date"]).dt.year
    s["_x"] = s[col].where(_member(cfg, s, year))
    got = assign_bins_prior_year(s, "_x", year, desc) if cutoffs == "prior_year" else assign_bins(s, "_x", desc)[0]
    return got[["ticker", "fy", "bin"]]


def _row(label: str, df: pd.DataFrame, value: str = "excess_return_pct") -> dict:
    t, w, m = basket_spread_test(df, "bin", value), q5_minus_q1(df, "bin", value), df.groupby("bin")[value].mean()
    med = df.groupby("bin")[value].median()
    return {"label": label, "n": int(len(df)), "n_years": t["n_years"], "b1_n": w["n1"], "b5_n": w["n5"],
            "b1_mean": float(m[1]), "b5_mean": float(m[5]), "diff": t["diff"], "ci_low": t["ci_low"],
            "ci_high": t["ci_high"], "p": t["p"], "median_diff": float(med[5] - med[1]), "welch_p": w["p"]}


def robustness(cfg: Config, sim: pd.DataFrame, ret: pd.DataFrame) -> list[dict]:
    full = ret[~ret["partial"]]
    # every row covers the headline's filing years: with prior-year cutoffs the first universe year only sets
    # cutoffs (2018 -> tests from 2019 in config_full.yaml; 2014 -> from 2015 in the fixed cohort)
    first = min(cfg.universe_years) + (1 if cfg.bin_cutoffs == "prior_year" else 0)

    def joined(bins, r=full, years=range(first, 2100)):
        d = r.merge(bins, on=["ticker", "fy"], validate="one_to_one")
        return d[d["bin"].notna() & pd.to_datetime(d["filing_date"]).dt.year.isin(years)]

    def with_exit(pct, only=None):
        r = full.copy()
        hit = (r["exit_status"] == "unverified") & (r["ticker"].isin(only) if only else True)
        # the stored return assumes cfg.unverified_exit_return, so swap that factor for the new one
        base = 1 + cfg.unverified_exit_return / 100
        r.loc[hit, "firm_return_pct"] = ((1 + r.loc[hit, "firm_return_pct"] / 100) / base * (1 + pct / 100) - 1) * 100
        r["excess_return_pct"] = r["firm_return_pct"] - r["spy_return_pct"]
        return r

    basis, relative = cfg.bin_basis, cfg.bin_basis == "firm_relative"
    main = rebin(cfg, sim, basis=basis, cutoffs=cfg.bin_cutoffs)
    steady = sim[(sim["n_words"] / sim["n_words_prev"]).between(0.5, 2.0)][["ticker", "fy"]]
    head = "vs own past" if relative else "plain similarity"
    rows = [
        _row(f"Headline: cosine, Item 1A + 7, {head}, prior-year cutoffs", joined(main)),
        _row("Ranked within each fiscal year (as in the 19-firm pilot)",
             joined(rebin(cfg, sim, basis=basis, cutoffs="within_year"))),
        _row("Jaccard instead of cosine", joined(rebin(cfg, sim, "jaccard_sim", basis))),
        _row("Item 1A (Risk Factors) only", joined(rebin(cfg, sim, "cosine_risk_factors", basis))),
        _row("Item 7 (MD&A) only", joined(rebin(cfg, sim, "cosine_mdna", basis))),
    ]
    if relative:
        rows += [_row("Raw similarity bins (every scored filing)", joined(rebin(cfg, sim, basis="raw")))]
        rows += [_row(f"{k} earlier year(s) of history instead of {cfg.relative_min_history}",
                      joined(rebin(cfg, sim, min_history=k))) for k in (1, 2, 3) if k != cfg.relative_min_history]
    else:  # the rule written before the results, kept so the switch can be seen
        rows += [_row("Change vs the firm's own past (the pre-registered headline)",
                      joined(rebin(cfg, sim, cutoffs=cfg.bin_cutoffs)))]
    rows += [
        _row("Leave out filings whose length halved or doubled", joined(main.merge(steady, on=["ticker", "fy"]))),
        _row("Returns capped at the 1st and 99th percentiles", (lambda d: d.assign(
            excess_return_pct=d["excess_return_pct"].clip(*d["excess_return_pct"].quantile([.01, .99]))))(joined(main))),
        _row("Unverified exits earn -30%", joined(main, with_exit(-30))),
        _row("Unverified exits earn -100% (worst case)", joined(main, with_exit(-100))),
        _row("Silicon Valley Bank's exit earns -100%", joined(main, with_exit(-100, {"SIVB"}))),
    ]
    if "lm_cosine_sim" in sim:  # Loughran-McDonald rows, specs_tried.md section 6 (written before any LM result)
        rows += [
            _row("LM: cosine on dictionary words only", joined(rebin(cfg, sim, "lm_cosine_sim", basis))),
            _row("LM: rise in negative-word share (B1 = largest rise)", joined(rebin(cfg, sim, "d_lm_negative", "raw_desc"))),
            _row("LM: rise in uncertainty-word share", joined(rebin(cfg, sim, "d_lm_uncertainty", "raw_desc"))),
            _row("LM: rise in litigious-word share", joined(rebin(cfg, sim, "d_lm_litigious", "raw_desc"))),
            _row("LM: share of added words that are negative", joined(rebin(cfg, sim, "lm_negative_added_pct", "raw_desc"))),
        ]
    years = sorted(pd.to_datetime(joined(main)["filing_date"]).dt.year.unique())
    rows += [_row(f"Leave out filing year {y}", joined(main, years=[k for k in years if k != y])) for y in years]
    # before and after the paper's publication (Journal of Finance, 2020), for the dashboard's conclusion
    for label, part in (("before", [y for y in years if y < PUBLISHED]), ("from", [y for y in years if y >= PUBLISHED])):
        if len(part) >= 2:
            rows += [_row(f"Filing years {part[0]}–{part[-1]} ({label} the paper's {PUBLISHED} publication)",
                          joined(main, years=part))]
    return rows


def by_bin_yearly(full: pd.DataFrame, bin_col: str, value: str = "excess_return_pct") -> list[dict]:
    """Each bin's average over filing years, every year counting once, with a 95% t interval on those
    yearly averages. B5 minus B1 here equals the test. (Pooling filings instead would weight years by
    how many firms land in a bin, and with prior-year cutoffs that varies a lot.)"""
    d = full.assign(year=pd.to_datetime(full["filing_date"]).dt.year)
    g = d.groupby(["year", bin_col])[value].agg(["mean", "size"]).unstack()
    out = []
    for b in range(1, 6):
        v = g["mean"][b].to_numpy(float)
        half = stats.t.ppf(0.975, len(v) - 1) * v.std(ddof=1) / np.sqrt(len(v))
        out.append({"bin": b, "mean": v.mean(), "ci_low": v.mean() - half, "ci_high": v.mean() + half,
                    "n": int(g["size"][b].sum()), "lowest_year": v.min(), "highest_year": v.max()})
    return out


def build(cfg: Config) -> dict:
    sim, ret = pd.read_parquet(cfg.paths.similarity), pd.read_parquet(cfg.paths.returns)
    df = ret.merge(sim[["ticker", "fy", "bin", "bin_raw", "bin_relative"]], on=["ticker", "fy"], validate="one_to_one")
    df = df[df["bin"].notna()]
    full = df[~df["partial"]]
    baskets = bin_baskets(df)
    if baskets["n"].min() < MIN_BASKET:
        raise SystemExit(f"a basket has only {baskets['n'].min()} firms; not publishing its average")
    link, clean, uni, rep = (read_report(cfg, k) or {} for k in ("link", "clean", "universe", "returns"))
    return {
        "firms": int(df["ticker"].nunique()), "filings": int(len(df)), "full_windows": int(len(full)),
        "filing_years": [int(y) for y in sorted(pd.to_datetime(full["filing_date"]).dt.year.unique())],
        "filings_downloaded": (read_report(cfg, "download") or {}).get("rows"),
        "scored": int(len(sim)), "universe_companies": uni.get("firms"), "matched_companies": link.get("matched"),
        "match_rate_left": link.get("match_rate_left_crsp"), "match_rate_stayed": link.get("match_rate_still_trading"),
        "section_rate": clean.get("all_sections_found_rate"), "sections_by_rule": clean.get("sections_by_rule"),
        "exits": len(rep.get("exits", [])), "exits_unverified": rep.get("exits_unverified"),
        "by_basis": {col: {"by_bin": bin_summary(full, b).to_dict("records"), "by_bin_yearly": by_bin_yearly(full, b),
                           "test": basket_spread_test(full, b)}
                     for col, b in (("bin_relative", "bin_relative"), ("bin_raw", "bin_raw"))},
        "headline_basis": "bin_relative" if cfg.bin_basis == "firm_relative" else "bin_raw",
        "baskets": [{"bin": int(r.bin), "year": int(r.year), "n": int(r.n), "window_end": str(r.window_end.date()),
                     "ahead_pct": (r.relative - 1) * 100} for r in baskets.itertuples()],
        "robustness": robustness(cfg, sim, ret),
        "latest_window_end": str(full["window_end"].max().date()),
    }


def filing_table(cfg: Config) -> pd.DataFrame:
    """One row per filing with a firm-relative score: what comes from the SEC filings, and no returns.
    `bin` is blank in years the firm wasn't in the universe. Company names are the SEC's, not CRSP's."""
    from pilot.t1_download import HEADER_BYTES, load_manifest, parse_sec_header

    sim, man = pd.read_parquet(cfg.paths.similarity), load_manifest(cfg)
    man["name"] = [parse_sec_header((cfg.paths.root / x).open(encoding="utf-8", errors="replace").read(HEADER_BYTES))
                   ["company_name"] for x in man["path"]]
    man["filer_cik"] = man["path"].str.extract(r"/raw/(\d+)/", expand=False)
    latest = man.sort_values("fy").groupby("ticker")["name"].last()
    t = sim[sim["bin"].notna() | sim["rel_change"].notna()].merge(
        man[["ticker", "fy", "accession", "filer_cik"]], on=["ticker", "fy"], validate="one_to_one")
    t["name"] = t["ticker"].map(latest)
    t["filing_date"] = pd.to_datetime(t["filing_date"]).dt.date
    cols = ["ticker", "name", "cik", "filer_cik", "accession", "fy", "filing_date", "cosine_sim", "jaccard_sim",
            "n_words", "n_words_prev", "rel_change", "bin", "bin_raw"]
    out = t[cols].sort_values(["ticker", "fy"]).reset_index(drop=True)
    for c in ("cosine_sim", "jaccard_sim", "rel_change"):
        out[c] = out[c].round(6)
    return out


FILING_RETURNS = "filing_returns.csv"


def filing_returns(cfg: Config) -> pd.DataFrame:
    """One row per filing: its 12-month return, the S&P 500's over the same window and the difference, with
    the firm's sector. These are results computed from CRSP (as the pilot's app_data/firm_years.csv are),
    not the monthly price series; the team decided to publish them so every cohort firm can be charted."""
    ret = pd.read_parquet(cfg.paths.returns)
    sectors = pd.read_csv(cfg.paths.data / "universe.csv", dtype=str).drop_duplicates("ticker", keep="last")
    out = ret.merge(sectors[["ticker", "sector"]], on="ticker", how="left", validate="many_to_one")
    for c in ("firm_return_pct", "spy_return_pct", "excess_return_pct"):
        out[c] = out[c].round(2)
    return out[["ticker", "fy", "sector", "window_start", "window_end", "firm_return_pct", "spy_return_pct",
                "excess_return_pct", "partial", "exit_status"]].sort_values(["ticker", "fy"])


def main() -> None:
    cfg = load_config(sys.argv[1] if len(sys.argv) > 1 else "config_full.yaml")
    if not cfg.point_in_time:
        raise SystemExit("this is for the full sample (config_full.yaml)")
    res = build(cfg)
    out = cfg.paths.root / cfg.publish_dir  # app_data/ for the published full sample
    out.mkdir(exist_ok=True)
    clean = json.loads(json.dumps(res, default=lambda o: o.item() if isinstance(o, np.generic) else str(o)))
    (out / "full_results.json").write_text(json.dumps(clean, indent=1) + "\n")
    filing_table(cfg).to_csv(out / "full_bins.csv", index=False)
    if cfg.universe_cohort_year:  # the fixed cohort: each firm's 12-month results, for the dashboard's firm charts
        filing_returns(cfg).to_csv(out / FILING_RETURNS, index=False)
    print(f"[full] {res['firms']} firms, {res['filings']} filings with bins, {res['full_windows']} full windows")
    for r in res["robustness"]:
        print(f"  {r['label']:<66} {r['diff']:+6.2f} pp  [{r['ci_low']:+.1f}, {r['ci_high']:+.1f}]  p={r['p']:.2f}  "
              f"median {r['median_diff']:+.1f}  n={r['n']}")


if __name__ == "__main__":
    main()
