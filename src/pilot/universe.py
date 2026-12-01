"""T0 (full sample only): the point-in-time firm universe.

For each filing year Y, the universe is the N largest companies by CRSP market cap at the last
month-end of Y-1 (data/sp500_proxy.py), so membership never uses information from after a filing.
A company is a CRSP PERMCO; `permno` is the share class that represents it that year.

Output: {data_dir}/universe.csv, one row per company x filing year. It holds CRSP identifiers, so
it stays git-ignored (README_DATA.md).

The step also needs data/cik_link.csv, which maps PERMNO to SEC CIK and is not in the repo:
    permno, cik[, link_start, link_end]      (blank dates = open ended)
It must be a historical link (e.g. WRDS CRSP-Compustat link + Compustat `cik`). A list of
companies that file today would drop every firm that has left. Without the file, universe.csv is
written with blank CIKs, which is enough to check the universe but not to download filings.
"""
from __future__ import annotations

import importlib.util
import logging

import pandas as pd

from pilot.config import Config, write_report

log = logging.getLogger("pilot.universe")

COLUMNS = ["ticker", "name", "sector", "permco", "permno", "filing_year", "rank", "cik", "other_ciks"]

# SIC ranges -> SIC division. Broad on purpose: used only to group firms on charts.
_SIC_DIVISIONS = [
    (100, 999, "Agriculture"), (1000, 1499, "Mining, Oil & Gas"), (1500, 1799, "Construction"),
    (2000, 3999, "Manufacturing"), (4000, 4999, "Transport & Utilities"),
    (5000, 5199, "Wholesale Trade"), (5200, 5999, "Retail Trade"),
    (6000, 6799, "Finance"), (7000, 8999, "Services"),
]


def sic_division(sic) -> str:
    if pd.notna(sic):
        for lo, hi, name in _SIC_DIVISIONS:
            if lo <= int(sic) <= hi:
                return name
    return "Other"


def unique_keys(members: pd.DataFrame) -> pd.Series:
    """One label per company (PERMCO): its ticker in its last member year. Tickers get reused, so
    when two companies share one, the later member keeps it and the other gets "-2", "-3", ..."""
    last = members.sort_values("filing_year").groupby("permco").tail(1)
    last = last.sort_values(["ticker", "filing_year", "permco"], ascending=[True, False, True])
    n = last.groupby("ticker").cumcount()
    keys = last["ticker"].where(n == 0, last["ticker"] + "-" + (n + 1).astype(str))
    return pd.Series(keys.values, index=last["permco"].values)


def load_links(path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    links = pd.read_csv(path, dtype=str)  # text, so a CIK keeps its leading zeros whatever the header's case
    links.columns = [c.lower() for c in links.columns]
    missing = {"permno", "cik"} - set(links.columns)
    if missing:
        raise SystemExit(f"{path.name} is missing column(s) {sorted(missing)}")
    links = links.dropna(subset=["permno", "cik"]).copy()
    links["permno"] = links["permno"].astype(float).astype(int)
    links["cik"] = links["cik"].str.replace(r"\.0$", "", regex=True).str.zfill(10)
    for c in ("link_start", "link_end"):
        links[c] = pd.to_datetime(links[c], errors="coerce") if c in links else pd.NaT
    return links


def ciks_for(links: pd.DataFrame, permnos: list[int], start: pd.Timestamp, end: pd.Timestamp) -> list[str]:
    """Every CIK linked to these PERMNOs between start and end, the latest link first. A company can
    have several (Google -> Alphabet) and its earlier 10-Ks are filed under the older one."""
    m = links[links["permno"].isin(permnos)
              & ~(links["link_start"] > end) & ~(links["link_end"] < start)]
    m = m.assign(_e=m["link_end"].fillna(pd.Timestamp("2262-01-01"))).sort_values(["_e", "link_start", "cik"],
                                                                        ascending=[False, False, True])
    return list(dict.fromkeys(m["cik"]))


def _proxy_module(cfg: Config):
    from pilot.config import PROJECT_ROOT
    spec = importlib.util.spec_from_file_location("sp500_proxy", PROJECT_ROOT / "data" / "sp500_proxy.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_universe(stocks: pd.DataFrame, years: list[int], n: int, proxy, cohort_year: int | None = None) -> pd.DataFrame:
    """Company x filing year. Default: the n largest companies at each prior December month-end.
    With cohort_year: a fixed cohort, the n largest at the December before cohort_year, followed in
    every filing year they still trade (including after they drop out of the n largest, until they
    leave); companies that grow into the n largest later are not added."""
    if cohort_year is not None:
        cohort = proxy.build(stocks, cohort_year, cohort_year, n)["permco"]
        stocks = stocks[stocks["permco"].isin(set(cohort))]
        n = len(cohort)  # every cohort member still trading, ranked by size
    u = proxy.build(stocks, min(years), max(years), n).rename(columns={"start_year": "filing_year"})
    u = u[u["filing_year"].isin(years)]
    sic = stocks[["permno", "date", "siccd"]].rename(columns={"date": "asof_date"})
    u = u.merge(sic, on=["permno", "asof_date"], how="left", validate="one_to_one")
    u["ticker"] = u["ticker"].fillna(u["permno"].astype(str))
    u["ticker"] = u["permco"].map(unique_keys(u))
    latest = u.sort_values("filing_year").groupby("permco").tail(1).set_index("permco")
    u["name"] = u["permco"].map(latest["comnam"])
    u["sector"] = u["permco"].map(latest["siccd"].map(sic_division))
    return u


def run_universe(cfg: Config) -> pd.DataFrame:
    from pilot.cli import CheckFailed

    if not cfg.point_in_time:
        raise SystemExit("config has no `universe:` block; this step is for the full sample (config_full.yaml)")
    p = cfg.paths
    if not p.crsp_stocks.exists():
        raise SystemExit(f"missing {p.crsp_stocks.name}; see README_DATA.md")
    u = build_universe(pd.read_parquet(p.crsp_stocks), cfg.universe_years, cfg.universe_size, _proxy_module(cfg),
                       cfg.universe_cohort_year)

    u["cik"], u["other_ciks"] = "", ""
    links = load_links(p.cik_link)
    if links is not None:
        start, end = pd.Timestamp(cfg.filed_after), pd.Timestamp(cfg.filed_through)
        for permco, g in u.groupby("permco"):
            found = ciks_for(links, sorted(set(g["permno"])), start, end)
            if found:
                u.loc[g.index, "cik"] = found[0]
                u.loc[g.index, "other_ciks"] = ";".join(found[1:])
    u = u[COLUMNS].sort_values(["filing_year", "rank"]).reset_index(drop=True)
    p.data.mkdir(parents=True, exist_ok=True)
    u.to_csv(p.universe, index=False)

    # ---- check
    firms = u.drop_duplicates("permco")
    no_cik = sorted(firms.loc[firms["cik"] == "", "ticker"])
    linked = firms[firms["cik"] != ""]
    shared = linked[linked.duplicated("cik", keep=False)].sort_values("cik")
    per_year = u.groupby("filing_year").size().to_dict()
    write_report(cfg, "universe", {
        "firms": len(firms), "firm_years": len(u), "per_filing_year": per_year, "size": cfg.universe_size,
        "cohort_year": cfg.universe_cohort_year,
        "link_file": links is not None, "firms_without_cik": no_cik,
        "shared_ciks": shared[["ticker", "cik"]].to_dict("records"),
    })
    print(f"\n[T0 check] {len(firms)} companies, {len(u)} company-years; per filing year: {per_year}")
    print(f"[T0 check] companies without a CIK: {len(no_cik)}"
          + ("" if links is not None else f" (no {p.cik_link.name}; see src/pilot/universe.py)"))
    if cfg.universe_cohort_year is not None:  # the cohort year has exactly n; later years only cohort members
        wrong_size = (per_year.get(cfg.universe_cohort_year) != cfg.universe_size
                      or any(v > cfg.universe_size for v in per_year.values()))
    else:
        wrong_size = any(v != cfg.universe_size for v in per_year.values())
    if wrong_size or u.duplicated(["ticker", "filing_year"]).any():
        raise CheckFailed("universe has the wrong size in some year, or a duplicate company")
    if len(shared):
        raise CheckFailed(f"two companies share a CIK, fix the link file: {shared['ticker'].tolist()}")
    return u
