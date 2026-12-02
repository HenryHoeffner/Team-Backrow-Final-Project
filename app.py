"""Lazy Prices dashboard.  Run the pipeline first (make all), then:  make app

Every number here is computed from data/similarity.parquet and data/returns.parquet with
the pipeline's own functions (src/pilot/dashboard.py), so it matches outputs/.
"""
import json
import math
import sys
from pathlib import Path

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from pilot.config import load_config  # noqa: E402
from pilot.dashboard import (  # noqa: E402
    BIN_WORDS, SNAPSHOT_TABLE, baskets, coverage_text, diff_files, load, pooled, snapshot_dir,
)
from pilot.style import BIN_COLORS  # noqa: E402

st.set_page_config(page_title="Lazy Prices, revisited", layout="wide")

BIN_LABELS = [f"B{b}" for b in range(1, 6)]
BIN_SCALE = alt.Scale(domain=BIN_LABELS, range=[BIN_COLORS[b] for b in range(1, 6)])
REPO_URL = "https://github.com/HenryHoeffner/Team-Backrow-Final-Project"


def signed(v: float, digits: int = 1) -> str:
    """+6.7 / −4.6 with a true minus sign."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "n/a"
    s = f"{v:+.{digits}f}"
    if float(s) == 0:
        return f"{0:.{digits}f}"
    return s.replace("-", "−")


# --------------------------------------------------------------------------- data

@st.cache_data
def load_data(mtimes: tuple) -> tuple[pd.DataFrame, str]:
    """mtimes is only the cache key: rerunning the pipeline or a new snapshot reloads the data."""
    return load(load_config())


cfg = load_config()
# On a computer that ran the pipeline the app reads data/; the hosted site reads app_data/.
sources = [cfg.paths.similarity, cfg.paths.returns, snapshot_dir(cfg) / SNAPSHOT_TABLE]
try:
    df, source = load_data(tuple(p.stat().st_mtime if p.exists() else 0 for p in sources))
except FileNotFoundError:
    st.error("No results found. Run `make all` first, then `make app`.")
    st.stop()
df["bin_label"] = "B" + df["bin_raw"].astype(str)
latest_price = df["window_end"].max()

# --------------------------------------------------------------------------- header

st.title("Lazy Prices, revisited")
st.caption("Team Backrow · FIN 331 final project · "
           f"prices through {latest_price:%b %Y} · [GitHub repo]({REPO_URL})"
           + (" · data: committed snapshot (app_data/)" if source == "snapshot" else ""))

# Bins rank filings on plain cosine similarity to the firm's prior-year 10-K (B1 = lowest similarity).
bin_col = "bin_raw"
BASIS_TEXT = "plain cosine similarity to the prior-year 10-K"
summary, spread = pooled(df, bin_col)
full = df[~df["partial"]]

# The fixed cohort is shown from its published results (src/pilot/full_results.py): aggregates, SEC text measures
# and each filing's 12-month return vs the S&P 500. Without them the app is the 19-firm pilot alone.
full_path = cfg.paths.root / "app_data" / "cohort2015" / "full_results.json"  # fixed cohort (config_cohort2015.yaml)
big = json.loads(full_path.read_text()) if full_path.exists() else None
big_view = big["by_basis"]["bin_raw"] if big else None


def verdict(t: dict) -> str:
    """One sentence on a B5 - B1 test, whichever way it came out."""
    if abs(t["diff"]) < 0.5:
        return (f"B5 and B1 earned about the same (B5 − B1 = {signed(t['diff'])} pp a year). The 95% range runs from "
                f"{signed(t['ci_low'])} to {signed(t['ci_high'])} pp (p = {t['p']:.2f}): **no sign of the effect**.")
    way = ("the direction the paper predicts" if t["diff"] > 0 else "the opposite of what the paper predicts")
    sure = ("statistically distinguishable from zero at 5%" if t["p"] < 0.05 else
            "**not** statistically distinguishable from zero")
    beat = "beat" if t["diff"] > 0 else "trailed"
    return (f"B5 {beat} B1 by {abs(t['diff']):.1f} pp a year, {way}. The 95% range runs from {signed(t['ci_low'])} "
            f"to {signed(t['ci_high'])} pp (p = {t['p']:.2f}), so it is {sure}.")


# Cohen, Malloy and Nguyen (2020): shorting "changers" and buying "non-changers" earns up to 188 basis points a
# month in abnormal returns, "over 22% per year", on 10-Ks from 1995-2014.
PAPER_ANNUAL_PCT, PAPER_YEARS = 22, "1995–2014"


def conclusion(res: dict, t: dict) -> str:
    """The project's conclusion as short bullets, with every number read from the published results."""
    share = f"about 1/{round(PAPER_ANNUAL_PCT / t['diff'])}" if t["diff"] > 0 else "none"
    way = "beat" if t["diff"] >= 0 else "trailed"
    return (
        "#### Conclusion: most of the Lazy Prices effect appears to be gone\n"
        f"- **Our result.** Among the 500 largest firms, 10-Ks that changed least {way} those that changed most by "
        f"**{abs(t['diff']):.1f} pp a year** ({res['filing_years'][0]}–{res['filing_years'][-1]}).\n"
        f"- **Not statistically significant.** p = {t['p']:.2f}; the 95% range ({signed(t['ci_low'])} to "
        f"{signed(t['ci_high'])} pp) includes zero.\n"
        f"- **Much smaller than the paper.** That is {share} of the {PAPER_ANNUAL_PCT}% a year Cohen, Malloy and "
        f"Nguyen found for {PAPER_YEARS}.\n"
        "- **Likely reason.** Since the paper became known, investors appear to watch for changes in these sections.")


names_of_tabs = ["Overview"] + (["Fixed cohort"] if big else []) + [
    "Methodology", "Results" if not big else "19-firm pilot", "Explore a firm"]
tabs = dict(zip(names_of_tabs, st.tabs(names_of_tabs)))
tab_intro, tab_method, tab_explore = tabs["Overview"], tabs["Methodology"], tabs["Explore a firm"]
tab_results = tabs["19-firm pilot" if big else "Results"]

# --------------------------------------------------------------------------- overview

with tab_intro:
    st.header("When a company rewrites its annual report, does its stock fall behind?")
    st.markdown(
        "Most companies copy last year's 10-K and change the numbers. "
        "Cohen, Malloy and Nguyen (2020) found that firms which rewrite a lot tend to "
        "underperform afterward, because investors don't read closely. We rebuild that test "
        "from raw SEC filings and ask whether it still shows up in recent years.")
    if big:
        t = big_view["test"]
        b1, b2, b3, b4 = st.columns(4)
        b1.metric("Fixed cohort: firms", f"{big['firms']:,}", "the 500 largest at the end of 2014, followed", delta_color="off")
        b2.metric("Fixed cohort: 10-Ks ranked", f"{big['full_windows']:,}",
                  f"filed {big['filing_years'][0]}–{big['filing_years'][-1]}", delta_color="off")
        b3.metric("Fixed cohort: B5 − B1", f"{signed(t['diff'])} pp a year", f"p = {t['p']:.2f}", delta_color="off")
        b4.metric("The paper's long-short", f"about {PAPER_ANNUAL_PCT}% a year", f"10-Ks from {PAPER_YEARS}",
                  delta_color="off", help="Cohen, Malloy and Nguyen (2020): up to 188 basis points a month in "
                  "abnormal returns. Their method differs from ours (monthly, factor-adjusted portfolios).")
        st.caption("Below: the 19-firm pilot we built the method on.")
    c1, c2, c3 = st.columns(3)
    c1.metric("Firms", df["ticker"].nunique(), help=f"Hand-picked large firms, {df['sector'].nunique()} sectors")
    c2.metric("Filings ranked into bins", len(df), f"{len(full)} with a full 12-month window",
              delta_color="off")
    c3.metric("B5 − B1 (least minus most changed)", f"{signed(spread['diff'])} pp a year",
              f"p = {spread['p']:.2f}", delta_color="off")
    st.info("**How to read it.** Each year every firm's 10-K is scored on how much its Risk Factors "
            "and MD&A changed, then firms are split into five bins: **B1 changed the most, B5 the "
            "least**. We then compare each stock with the S&P 500 over the next 12 months. "
            "If Lazy Prices holds, B5 beats B1.")
    if big:
        with st.container(border=True):
            st.markdown(conclusion(big, big_view["test"]))
    else:
        st.warning(f"**Bottom line so far:** {verdict(spread)} With {df['ticker'].nunique()} firms this could "
                   "easily be chance.")

# --------------------------------------------------------------------------- fixed cohort

if big:
    with tabs["Fixed cohort"]:
        t = big_view["test"]
        st.header("Do bigger rewrites lead to a weaker year?")
        st.caption(f"{big['full_windows']:,} 10-Ks from {big['firms']:,} firms, filed {big['filing_years'][0]}–"
                   f"{big['filing_years'][-1]}: return minus the S&P 500 in the next 12 months, by bin "
                   f"({BASIS_TEXT}). Dot = average of the {t['n_years']} filing years, each counted once; "
                   "bar = 95% range.")
        bb = pd.DataFrame(big_view["by_bin_yearly"]).assign(bin_label=lambda d: "B" + d["bin"].astype(str))
        tips = [alt.Tooltip("bin_label:N", title="Bin"), alt.Tooltip("mean:Q", title="Average (pp)", format="+.1f"),
                alt.Tooltip("n:Q", title="Filings"), alt.Tooltip("lowest_year:Q", title="Lowest year", format="+.1f"),
                alt.Tooltip("highest_year:Q", title="Highest year", format="+.1f")]
        bx = alt.X("bin_label:N", title="B1 = changed most  →  B5 = changed least", axis=alt.Axis(labelAngle=0))
        rng = alt.Chart(bb).mark_rule(strokeWidth=9, opacity=0.35).encode(
            x=bx, y=alt.Y("ci_low:Q", title="Return minus S&P 500 (pp)"), y2="ci_high:Q",
            color=alt.Color("bin_label:N", scale=BIN_SCALE, legend=None), tooltip=tips)
        pt = alt.Chart(bb).mark_circle(size=220, opacity=1).encode(
            x=bx, y="mean:Q", color=alt.Color("bin_label:N", scale=BIN_SCALE, legend=None), tooltip=tips)
        lab = alt.Chart(bb).mark_text(dx=24, fontWeight="bold").encode(x=bx, y="mean:Q", text=alt.Text("mean:Q", format="+.1f"))
        base0 = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#55534e").encode(y="y:Q")
        st.altair_chart((base0 + rng + pt + lab).properties(height=360), width="stretch")
        k1, k2, k3 = st.columns(3)
        k1.metric("B5 − B1, fixed cohort", f"{signed(t['diff'])} pp")
        k2.metric("95% range, fixed cohort", f"{signed(t['ci_low'])} to {signed(t['ci_high'])} pp")
        k3.metric("p-value, fixed cohort", f"{t['p']:.2f}")
        st.caption(f"Tested on {t['n_years']} yearly B5 − B1 differences: "
                   + ", ".join(f"{y['year']} {signed(y['diff'])}" for y in t["yearly"])
                   + " pp. A bigger sample makes each year's number less noisy, but there are still only "
                   f"{t['n_years']} years. The bars are wide because the whole market moves from year to year; the test "
                   "compares B5 with B1 inside each year, which removes most of that.")
        with st.container(border=True):
            st.markdown(conclusion(big, t))

        st.subheader("Each bin against the S&P 500")
        fb = pd.DataFrame(big["baskets"]).assign(window_end=lambda d: pd.to_datetime(d["window_end"]),
                                                 bin_label=lambda d: "B" + d["bin"].astype(str))
        st.altair_chart((alt.Chart(fb).mark_line(point=True).encode(
            x=alt.X("year:O", title="Filing year (held for the next 12 months)", axis=alt.Axis(labelAngle=0)),
            y=alt.Y("ahead_pct:Q", title="Cumulative, ahead of S&P 500 (%)"),
            color=alt.Color("bin_label:N", scale=BIN_SCALE, title="Bin"),
            tooltip=[alt.Tooltip("bin_label:N", title="Bin"), alt.Tooltip("year:O", title="Filed"),
                     alt.Tooltip("ahead_pct:Q", title="Ahead (%)", format="+.1f"), alt.Tooltip("n:Q", title="Firms")])
            + base0).properties(height=320), width="stretch")
        st.caption("Equal-weighted, bins on plain cosine similarity. Illustrative: the 12-month holds overlap.")

        st.subheader("Does the answer depend on our choices?")
        rb = pd.DataFrame(big["robustness"])
        st.dataframe(rb.assign(**{"95% range": [f"{signed(a)} to {signed(b)}" for a, b in zip(rb["ci_low"], rb["ci_high"])]})
                     [["label", "n", "n_years", "diff", "95% range", "p", "median_diff"]].rename(columns={
                         "label": "Change one thing", "n": "Filings", "n_years": "Years", "diff": "B5 − B1 (pp)",
                         "median_diff": "On medians (pp)"}), hide_index=True, width="stretch", column_config={
                             "B5 − B1 (pp)": st.column_config.NumberColumn(format="%+.1f"),
                             "On medians (pp)": st.column_config.NumberColumn(format="%+.1f"),
                             "p": st.column_config.NumberColumn(format="%.2f")})
        st.caption("The rule written before any cohort result ranked change against the firm's own past (specs_tried.md, "
                   "section 7); its row is in the table. We switched to plain cosine after seeing the results, so the "
                   "p-values overstate how sure we can be. Every average is below the S&P 500 because bins are equal-weighted and the index is led by its biggest stocks.")
        with st.expander("How the sample was built, and what it leaves out"):
            st.markdown(
                f"- **Fixed cohort.** The 500 largest companies by market value on December 31, 2014, followed every year "
                f"they still trade; no later entrants. Firms that later failed or were bought are in: {big['exits']} left "
                "during their 12 months and are kept. Returns stop at CRSP's end (December 2024), so 2024 filings are "
                "left out of the test.\n"
                f"- **Matched to SEC filings:** {big['matched_companies']} of {big['universe_companies']} companies, "
                f"{big['match_rate_left']:.1%} of those that left and {big['match_rate_stayed']:.1%} of those that stayed.\n"
                f"- **Text.** Both sections were found in {big['section_rate']:.0%} of {big['filings_downloaded']:,} 10-Ks.\n"
                f"- **Weak spot.** Our CRSP file has no delisting return for {big['exits_unverified']} of those exits. Most "
                "are buyouts; we assume 0% and show worse cases above.\n"
                "- **Not covered.** REITs, foreign-incorporated firms, and banks that don't file with the SEC.\n"
                "- **Each firm's returns** are under Explore a firm.")

# --------------------------------------------------------------------------- methodology

with tab_method:
    st.header("Methodology")
    st.markdown("One command (`make all`) rebuilds every number on this site from the SEC's public "
                "filings and CRSP prices.")
    steps = [
        ("1. Download", "Original 10-Ks for FY2015–FY2025 from SEC EDGAR; amendments dropped."),
        ("2. Clean", "Strip markup and number-heavy tables; cut out Item 1A (Risk Factors) and Item 7 (MD&A)."),
        ("3. Score", "Cosine similarity of word counts versus the same firm's prior-year 10-K."),
        ("4. Bin", "Rank on that similarity: B1 = lowest (most changed), B5 = highest, using the previous year's cutoffs."),
        ("5. Returns", "12 months from the month-end after filing, minus the S&P 500 (CRSP price return plus market dividend yield)."),
        ("6. Compare", "Bin averages, yearly baskets, and B5 − B1 tested on one basket difference per year."),
    ]
    cols = st.columns(3)
    for i, (title, text) in enumerate(steps):
        with cols[i % 3].container(border=True):
            st.markdown(f"**{title}**")
            st.caption(text)
    left, right = st.columns(2)
    with left:
        st.subheader("Key choices")
        st.markdown(
            "- **Plain cosine.** Filings are ranked on their similarity to the prior-year 10-K, as in the paper. "
            "Firms that always rewrite a lot tend to sit in B1 every year.\n"
            "- **Little look-ahead.** Returns start at the end of the filing month and a firm's history uses only "
            "earlier years. The pilot ranks within a fiscal year, so an early filer's bin depends on filings up to "
            "five weeks later"
            + ("; the fixed cohort uses the previous year's cutoffs instead.\n" if big else ".\n") +
            "- **Excess return.** Firm minus the S&P 500 over the same window, in percentage points.\n"
            "- **One convention.** B1 is always the most changed, B5 the least.")
    with right:
        st.subheader("Threats to validity")
        st.markdown(
            (f"- **Pilot sample.** The pilot's {df['ticker'].nunique()} firms are hand-picked survivors; the fixed cohort "
               f"fixes that.\n- **Few years.** CRSP ends in 2024, so there are only {len(big['filing_years'])} yearly "
               "comparisons.\n" if big else
               f"- **Small, hand-picked sample.** {df['ticker'].nunique()} large firms that still exist today; results "
               "say nothing about the typical company.\n") +
            "- **Format breaks.** PFE moved its MD&A in 2020 and HON redesigned its 10-K; layout "
            "changes score as rewrites.\n"
            "- **Price data ends Dec 2024.** The CRSP monthly file stops there, so later filings have no return window.\n"
            "- **Market-adjusted only.** No beta or factor adjustment yet.\n"
            + (f"- **Comparing with the paper.** Its {PAPER_ANNUAL_PCT}% a year comes from monthly, factor-adjusted "
               f"portfolios of all sizes of firm over {PAPER_YEARS}; ours is a 12-month return minus the S&P 500 for "
               "the 500 largest firms. The gap points to a much smaller effect today, but it can't say how much is "
               "post-publication decay and how much is the different sample and method.\n" if big else "") +
            "- **Open windows.** The latest filings' 12 months aren't over; they're left out of all averages.")
    coverage = coverage_text(cfg)
    if coverage:
        with st.expander("Coverage report (outputs/coverage.txt)"):
            st.code(coverage, language=None)

# --------------------------------------------------------------------------- results

with tab_results:
    st.header("Do bigger rewrites lead to a weaker year?")
    st.caption(f"Return minus the S&P 500 in the 12 months after each filing, by bin "
               f"({BASIS_TEXT}). Full windows only: {len(full)} filings.")

    pts = full.assign(bin_label="B" + full[bin_col].astype(str))
    # Deterministic sideways spread so dots in a bin don't stack.
    pts["x"] = pts.groupby(bin_col).cumcount()
    pts["x"] = pts[bin_col] + (pts["x"] / pts.groupby(bin_col)["x"].transform("max").clip(lower=1) - 0.5) * 0.5
    summ = summary.assign(bin_label=lambda s: "B" + s["bin"].astype(str), x0=lambda s: s["bin"] - 0.3,
                          x1=lambda s: s["bin"] + 0.3,
                          words=lambda s: s["bin"].map(BIN_WORDS),
                          beat=lambda s: (s["share_beat"] * 100).round().astype(int).astype(str) + "%")
    x_axis = alt.X("x:Q", title=None, scale=alt.Scale(domain=[0.5, 5.5]),
                   axis=alt.Axis(values=[1, 2, 3, 4, 5], labelExpr="'B' + datum.value", grid=False))
    y_axis = alt.Y("excess_return_pct:Q", title="Return minus S&P 500 (pp)")
    band = alt.Chart(summ).mark_rect(opacity=0.18).encode(
        x=alt.X("x0:Q", title=None, scale=alt.Scale(domain=[0.5, 5.5]),
                axis=alt.Axis(values=[1, 2, 3, 4, 5], labelExpr="'B' + datum.value", grid=False)),
        x2="x1", y=alt.Y("ci_low:Q", title="Return minus S&P 500 (pp)"), y2="ci_high:Q",
        color=alt.Color("bin_label:N", scale=BIN_SCALE, legend=None))
    dots = alt.Chart(pts).mark_circle(size=55, opacity=0.8).encode(
        x=x_axis, y=y_axis, color=alt.Color("bin_label:N", scale=BIN_SCALE, legend=None),
        tooltip=[alt.Tooltip("ticker:N", title="Firm"), alt.Tooltip("filing_year:Q", title="Filed"),
                 alt.Tooltip("bin_label:N", title="Bin"),
                 alt.Tooltip("excess_return_pct:Q", title="vs S&P 500 (pp)", format="+.1f")])
    means = alt.Chart(summ).mark_rule(strokeWidth=3, color="#1d1d1b").encode(
        x="x0:Q", x2="x1", y=alt.Y("mean:Q"),
        tooltip=[alt.Tooltip("bin_label:N", title="Bin"), alt.Tooltip("mean:Q", title="Average (pp)", format="+.1f"),
                 alt.Tooltip("ci_low:Q", title="95% CI low", format="+.1f"),
                 alt.Tooltip("ci_high:Q", title="95% CI high", format="+.1f"),
                 alt.Tooltip("n:Q", title="Filings"), alt.Tooltip("beat:N", title="Beat S&P 500")])
    zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#55534e").encode(y="y:Q")
    st.altair_chart((band + zero + dots + means).properties(height=420), width="stretch")

    m1, m2, m3 = st.columns(3)
    m1.metric("B5 − B1", f"{signed(spread['diff'])} pp")
    m2.metric("95% confidence range", f"{signed(spread['ci_low'])} to {signed(spread['ci_high'])} pp")
    m3.metric("p-value", f"{spread['p']:.2f}")
    table = summ[["bin_label", "words", "n", "mean", "ci_low", "ci_high", "beat"]].rename(columns={
        "bin_label": "Bin", "words": "", "n": "Filings", "mean": "Average (pp)", "ci_low": "95% CI low",
        "ci_high": "95% CI high", "beat": "Beat S&P 500"})
    st.dataframe(table, hide_index=True, width="stretch",
                 column_config={c: st.column_config.NumberColumn(format="%+.1f")
                                for c in ("Average (pp)", "95% CI low", "95% CI high")})
    st.caption(f"B5 − B1 is tested on {spread['n_years']} numbers, one per filing year (B5 basket average "
               "minus B1 basket average), because firms filing in the same year move together and each "
               "firm appears in many years. By year: "
               + ", ".join(f"{y['year']} {signed(y['diff'])}" for y in spread["yearly"])
               + " pp. The per-bin bands treat filings as independent and are descriptive only. "
               f"{df['ticker'].nunique()} hand-picked firms: this illustrates the method; it is not a test of the "
               "Lazy Prices effect.")

    st.subheader("Did the most-changed firms lag the least-changed?")
    st.caption("Each year the firms are split into five equal-weighted baskets by bin and held for "
               "12 months. Line = cumulative return ahead of the S&P 500; each point is when that "
               "year's holds end.")
    bk = baskets(df, bin_col).assign(bin_label=lambda b: "B" + b["bin"].astype(str),
                                     extreme=lambda b: b["bin"].isin([1, 5]))
    lines = alt.Chart(bk).mark_line(point=True).encode(
        x=alt.X("window_end:T", title=None),
        y=alt.Y("ahead_pct:Q", title="Ahead of S&P 500 (%)"),
        color=alt.Color("bin_label:N", scale=BIN_SCALE, title="Bin"),
        strokeWidth=alt.StrokeWidth("extreme:N", scale=alt.Scale(domain=[True, False], range=[3.5, 1.6]),
                                    legend=None),
        tooltip=[alt.Tooltip("bin_label:N", title="Bin"), alt.Tooltip("window_end:T", title="As of", format="%b %Y"),
                 alt.Tooltip("ahead_pct:Q", title="Ahead of S&P 500 (%)", format="+.1f"),
                 alt.Tooltip("n:Q", title="Firms that year")])
    st.altair_chart((lines + zero).properties(height=380), width="stretch")
    end = bk.sort_values("window_end").groupby("bin").tail(1).set_index("bin")["ahead_pct"]
    st.caption(f"By {bk['window_end'].max():%b %Y}: "
               + ", ".join(f"B{b} {signed(v, 0)}%" for b, v in end.items())
               + f". B5 − B1: {signed(end[5] - end[1], 0)} points.")

# --------------------------------------------------------------------------- explore

def show_text_only(firm: pd.DataFrame, col: str) -> None:
    """A fixed-cohort firm with no 12-month return: how much its 10-K changed each year and its bin."""
    g = firm.assign(filing_year=firm["filing_date"].dt.year,
                    bin_label=["B" + str(int(b)) if pd.notna(b) else "Not ranked" for b in firm[col]],
                    link=["https://www.sec.gov/Archives/edgar/data/"
                          f"{int(c)}/{a.replace('-', '')}/{a}-index.html" for c, a in zip(firm["filer_cik"], firm["accession"])],
                    change=1 - firm["cosine_sim"])
    top = g.loc[g["change"].idxmax()]
    a, b, c = st.columns(3)
    a.metric("Years ranked", int((g["bin_label"] != "Not ranked").sum()))
    b.metric("Years in B1 (most changed)", int((g["bin_label"] == "B1").sum()))
    c.metric("Biggest rewrite", f"similarity {top['cosine_sim']:.3f}", f"10-K filed {top['filing_year']}", delta_color="off")
    scale = alt.Scale(domain=BIN_LABELS + ["Not ranked"], range=[BIN_COLORS[b] for b in range(1, 6)] + ["#d8d6d0"])
    bars = alt.Chart(g).mark_bar(size=34).encode(
        x=alt.X("filing_year:O", title="Filing year", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("change:Q", title="Change (1 − similarity)"),
        color=alt.Color("bin_label:N", scale=scale, title="Bin"),
        tooltip=[alt.Tooltip("filing_year:O", title="Filed"), alt.Tooltip("bin_label:N", title="Bin"),
                 alt.Tooltip("change:Q", title="Change", format=".4f"),
                 alt.Tooltip("cosine_sim:Q", title="Similarity", format=".4f")])
    st.altair_chart(bars.properties(height=340), width="stretch")
    st.caption("\"Not ranked\" = scored, but the firm "
               "had left the cohort, or there were no earlier scores to set the cutoffs. A big bar is a "
               "rewrite of wording or layout, not necessarily news. No 12-month return could be measured for this "
               "firm's ranked filings.")
    st.dataframe(g[["filing_year", "bin_label", "change", "cosine_sim", "n_words", "n_words_prev", "link"]].rename(
        columns={"filing_year": "Filed", "bin_label": "Bin", "change": "Change (1 − similarity)",
                 "cosine_sim": "Similarity", "n_words": "Words", "n_words_prev": "Words, prior year", "link": "10-K"}),
        hide_index=True, width="stretch", column_config={
            "Change (1 − similarity)": st.column_config.NumberColumn(format="%.4f"),
            "Similarity": st.column_config.NumberColumn(format="%.4f"),
            "10-K": st.column_config.LinkColumn(display_text="Open on sec.gov")})


@st.cache_data
def load_filings(path: str, mtime: float) -> pd.DataFrame:
    return pd.read_csv(path, dtype={"ticker": str, "cik": str, "filer_cik": str}, keep_default_na=False,
                       na_values={"bin": [""], "bin_raw": [""], "rel_change": [""]}, parse_dates=["filing_date"])


@st.cache_data
def load_cohort_returns(path: str, mtime: float) -> pd.DataFrame:
    """Each cohort filing's 12-month return vs the S&P 500 (app_data/cohort2015/filing_returns.csv)."""
    return pd.read_csv(path, dtype={"ticker": str, "sector": str}, keep_default_na=False, na_values={"sector": [""]},
                       parse_dates=["window_start", "window_end"])


def cohort_firm_with_returns(firm: pd.DataFrame, ret: pd.DataFrame) -> pd.DataFrame:
    """A cohort firm's ranked filings with their returns, in the pilot table's columns."""
    f = firm[firm["bin_raw"].notna()].merge(ret, on=["ticker", "fy"], how="inner")
    f["bin_raw"] = f["bin_raw"].astype(int)
    f["sector"] = f["sector"].fillna("—")
    f["filing_year"] = f["filing_date"].dt.year
    return f


with tab_explore:
    st.header("Explore a firm")
    ret_path = full_path.with_name("filing_returns.csv")
    cohort_ret = load_cohort_returns(str(ret_path), ret_path.stat().st_mtime) if big and ret_path.exists() else None
    names = df.drop_duplicates("ticker").set_index("ticker")["name"].to_dict()
    bins_path = full_path.with_name("full_bins.csv")
    more = load_filings(str(bins_path), bins_path.stat().st_mtime) if big and bins_path.exists() else None
    pilot_note = " (pilot)" if more is not None else ""
    labels = {t: f"{t} · {n}" + pilot_note for t, n in names.items()}
    if more is not None:
        pilot_ciks = {f.cik for f in cfg.firms if f.ticker in names}  # e.g. GOOGL here is GOOG in the cohort
        more = more[~more["cik"].isin(pilot_ciks)]
        more = more[more.groupby("ticker")["bin"].transform("count") > 0]
        labels |= {t: f"{t} · {n}" for t, n in more.drop_duplicates("ticker").set_index("ticker")["name"].items()}
    tickers = sorted(labels)
    ticker = st.selectbox("Firm (type a name or ticker)" if more is not None else "Firm", tickers,
                          index=tickers.index("INTC") if "INTC" in tickers else 0, format_func=labels.get)
    f = None
    if ticker not in names:
        firm = more[more["ticker"] == ticker]
        f = cohort_firm_with_returns(firm, cohort_ret) if cohort_ret is not None else None
        if f is None or f.empty:
            show_text_only(firm, "bin_raw")
            st.download_button("Download all fixed-cohort filings (CSV, no returns)", bins_path.read_bytes(),
                               file_name="lazy_prices_fixed_cohort.csv", mime="text/csv")
            st.stop()
    else:
        f = df[df["ticker"] == ticker].copy()
    f["bin_label"] = "B" + f[bin_col].astype(str)
    f["window"] = np.where(f["partial"], "still open", "full 12 months")
    f_full = f[~f["partial"]]
    a, b, c = st.columns(3)
    a.metric("Sector", f["sector"].iloc[0])
    b.metric("Beat the S&P 500", f"{int((f_full['excess_return_pct'] > 0).sum())} of {len(f_full)} full years")
    c.metric("Average vs S&P 500", f"{signed(f_full['excess_return_pct'].mean(), 0)} pp a year")

    bars = alt.Chart(f).mark_bar(size=34).encode(
        x=alt.X("filing_year:O", title="Filing year"),
        y=alt.Y("excess_return_pct:Q", title="Return minus S&P 500 (pp)"),
        color=alt.Color("bin_label:N", scale=BIN_SCALE, title="Bin"),
        opacity=alt.condition("datum.partial", alt.value(0.45), alt.value(1.0)),
        tooltip=[alt.Tooltip("filing_year:O", title="Filed"), alt.Tooltip("bin_label:N", title="Bin"),
                 alt.Tooltip("excess_return_pct:Q", title="vs S&P 500 (pp)", format="+.1f"),
                 alt.Tooltip("firm_return_pct:Q", title="Firm return (%)", format="+.1f"),
                 alt.Tooltip("spy_return_pct:Q", title="S&P 500 return (%)", format="+.1f"),
                 alt.Tooltip("cosine_sim:Q", title="Similarity", format=".4f"),
                 alt.Tooltip("window:N", title="Window")])
    labels = alt.Chart(f).mark_text(dy=-8, fontWeight="bold").encode(
        x="filing_year:O", y="excess_return_pct:Q",
        text=alt.Text("excess_return_pct:Q", format="+.0f"))
    st.altair_chart((bars + labels + zero).properties(height=360), width="stretch")
    st.caption("Faded bar = the 12-month window is still open; it's left out of the averages.")

    show = f[["filing_year", "bin_label", "cosine_sim", "firm_return_pct",
              "spy_return_pct", "excess_return_pct", "window_start", "window_end", "window"]].rename(columns={
        "filing_year": "Filed", "bin_label": "Bin",
        "cosine_sim": "Similarity", "firm_return_pct": "Firm (%)", "spy_return_pct": "S&P 500 (%)",
        "excess_return_pct": "vs S&P 500 (pp)", "window_start": "From", "window_end": "To", "window": "Window"})
    st.dataframe(show, hide_index=True, width="stretch", column_config={
        "Similarity": st.column_config.NumberColumn(format="%.4f"),
        "Firm (%)": st.column_config.NumberColumn(format="%+.1f"),
        "S&P 500 (%)": st.column_config.NumberColumn(format="%+.1f"),
        "vs S&P 500 (pp)": st.column_config.NumberColumn(format="%+.1f"),
        "From": st.column_config.DateColumn(format="MMM YYYY"),
        "To": st.column_config.DateColumn(format="MMM YYYY")})

    diffs = diff_files(cfg, ticker)
    with st.expander("What changed in the 10-K? (sentences added and removed)"):
        if diffs:
            pick = st.selectbox("Year", diffs, format_func=lambda p: p.stem.replace("_", " FY"))
            components.html(pick.read_text(), height=500, scrolling=True)
        else:
            st.write(f"No sentence diff saved for {ticker} yet. Make one with "
                     f"`python -m pilot diff --ticker {ticker} --fy <year>`, then reload.")

    st.download_button("Download all firm-years (CSV)", df.drop(columns="bin_label").to_csv(index=False),
                       file_name="lazy_prices_firm_years.csv", mime="text/csv")
