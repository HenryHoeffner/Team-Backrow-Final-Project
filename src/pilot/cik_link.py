"""Full sample: build data/cik_link.csv (PERMNO -> CIK) from public data, without WRDS.

CRSP gives each stock's company names over time. EDGAR's quarterly indexes give the name and CIK of
every 10-K filer at the time, including companies that have since gone, so matching the two does not
favor survivors the way a list of today's companies would. In order, for each company:
  1. exact   same name after spelling out abbreviations (HLDGS = HOLDINGS, S V B = SVB)
  2. core    same name ignoring legal words (INC, CORP, NEW, ...), only if one CIK fits
  3. ticker  SEC's current ticker list, only if the stock still trades and the names are similar
  4. fuzzy   very similar spelling, only if one CIK clearly wins
Anything else is left unmatched and listed. A CIK goes to one company only. Every row keeps its
method, and T1 checks the links against the trading symbol printed on the filings themselves.
"""
from __future__ import annotations

import difflib
import json
import logging
import re
from collections import defaultdict
from datetime import date

import pandas as pd

from pilot.config import Config, write_report
from pilot.edgar import Client, form_index, quarters

log = logging.getLogger("pilot.cik_link")

_WORDS = {
    "CORPORATION": "CORP", "INCORPORATED": "INC", "COMPANY": "CO", "COMPANIES": "COS", "LIMITED": "LTD",
    "HOLDINGS": "HLDG", "HOLDING": "HLDG", "HLDGS": "HLDG", "INTERNATIONAL": "INTL", "TECHNOLOGIES": "TECH",
    "TECHNOLOGY": "TECH", "GRP": "GROUP", "LABORATORIES": "LABS", "MANUFACTURING": "MFG", "FINANCIAL": "FINL",
    "SERVICES": "SVC", "SERVICE": "SVC", "SVCS": "SVC", "SYSTEMS": "SYS", "PHARMACEUTICALS": "PHARM",
    "PHARMACEUTICAL": "PHARM", "PHARMACEUTCLS": "PHARM", "RESOURCES": "RES", "INDUSTRIES": "INDS",
    "BANCORPORATION": "BANCORP", "AMERICAN": "AMER", "AMERICA": "AMER", "NATIONAL": "NATL",
    "COMMUNICATIONS": "COMM", "ENTERPRISES": "ENTERPRISE", "PRODUCTS": "PROD", "PRODS": "PROD",
    "INSURANCE": "INS", "MANAGEMENT": "MGMT", "SEMICONDUCTOR": "SEMI", "ENTERTAINMENT": "ENTMT",
    "PETROLEUM": "PETE", "PROPERTIES": "PPTYS", "SOLUTIONS": "SOLNS", "INSTRUMENTS": "INSTRS",
    "BROTHERS": "BROS", "MATERIALS": "MATLS", "STORES": "STRS", "ELECTRIC": "ELEC", "ENERGY": "ENRGY",
}
_LEGAL = {"CORP", "INC", "CO", "COS", "LTD", "PLC", "LLC", "LP", "NEW", "DEL", "DE", "THE", "AND", "OF", "HLDG",
          "GROUP", "3RD", "2ND", "SA", "NV", "TRUST", "CLASS", "A"}


# Looked up by hand in the EDGAR form index, for names no rule connects. First Republic and Signature
# Bank filed with the FDIC, not the SEC, so they can't be in the sample.
MANUAL = {
    "ASPEN TECHNOLOGY INC NEW": ["0001897982", "0000929940"],
    "DR PEPPER SNAPPLE GROUP INC": ["0001418135"],
    "LAUDER ESTEE COS INC": ["0001001250"],
    "SCHEIN HENRY INC": ["0001000228"],
    "T ROWE PRICE GROUP INC": ["0001113169"],
    "WABTEC CORP": ["0000943452"],
    "DISNEY WALT CO": ["0001744489", "0001001039"],  # new CIK after the 2019 Fox merger
}


def tokens(name: str) -> list[str]:
    """Upper-case words with abbreviations unified and runs of single letters joined (S V B -> SVB)."""
    n = re.sub(r"\s*/[A-Z ]{2,}/?\s*$", "", str(name).upper())  # EDGAR state tag: "/DE/"
    n = re.sub(r"\.COM\b", "COM", n)
    n = re.sub(r"['.]", "", n)
    n = re.sub(r"[^A-Z0-9]+", " ", n.replace("&", " "))
    out, run = [], ""
    for t in n.split():
        if len(t) == 1:
            run += t
            continue
        if run:
            out.append(run)
            run = ""
        out.append(t)
    if run:
        out.append(run)
    return [_WORDS.get(t, t) for t in out if t not in ("THE", "AND", "OF")]


def exact_key(name: str) -> str:
    return "".join(t for t in tokens(name) if t not in ("NEW", "DEL", "3RD", "2ND", "DE"))


def core_key(name: str) -> str:
    return "".join(t for t in tokens(name) if t not in _LEGAL)


def similar(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, core_key(a), core_key(b)).ratio()


def match(companies: pd.DataFrame, filers: pd.DataFrame, tickers: dict[str, tuple[str, str]],
          still_trading: set[int]) -> pd.DataFrame:
    """companies: permco, permno, name, ticker, first, last (one row per distinct CRSP name spell).
    filers: cik, name, first, last, n (one row per distinct EDGAR name of each 10-K filer).
    tickers: SEC's current ticker -> (cik, name). Returns one row per matched (permco, cik)."""
    exact, core = defaultdict(set), defaultdict(set)
    for r in filers.itertuples():
        exact[exact_key(r.name)].add(r.cik)
        core[core_key(r.name)].add(r.cik)
    span = filers.groupby("cik").agg(first=("first", "min"), last=("last", "max"), n=("n", "sum"))
    by_first = defaultdict(list)  # fuzzy candidates share the first three characters
    for k in core:
        by_first[k[:3]].append(k)

    def live(ciks, first, last):
        """Filers active while the company was listed (a year of slack each side)."""
        slack = pd.Timedelta(days=400)
        return {c for c in ciks if span.loc[c, "first"] <= last + slack and span.loc[c, "last"] >= first - slack}

    rows = []
    for permco, g in companies.groupby("permco"):
        first, last = g["first"].min(), g["last"].max()
        found: dict[str, str] = {c: "manual" for n in g["name"] for c in MANUAL.get(n, []) if c in span.index}
        for method, table, key in (("exact", exact, exact_key), ("core", core, core_key)):
            if found:
                break
            for r in g.itertuples():
                hits = live(table.get(key(r.name), set()), r.first, r.last)
                if len(hits) > 1:  # e.g. a parent and a funding arm: SEC's own ticker list settles it
                    hits &= {tickers[t][0] for t in set(g["ticker"]) if t in tickers}
                if len(hits) == 1:
                    found.setdefault(next(iter(hits)), method)
        if not found and set(g["permno"]) & still_trading:
            cur = g.sort_values("last").iloc[-1]
            if cur["ticker"] in tickers:
                cik, sec_name = tickers[cur["ticker"]]
                if cik in span.index and similar(cur["name"], sec_name) >= 0.6:
                    found[cik] = "ticker"
        if not found:
            best: dict[str, float] = {}
            for r in g.itertuples():
                k = core_key(r.name)
                for c in by_first.get(k[:3], []):
                    score = difflib.SequenceMatcher(None, k, c).ratio()
                    if score >= 0.88:
                        for cik in live(core[c], r.first, r.last):
                            best[cik] = max(best.get(cik, 0), score)
            top = sorted(best.items(), key=lambda kv: -kv[1])
            if top and (len(top) == 1 or top[0][1] - top[1][1] >= 0.05):
                found[top[0][0]] = "fuzzy"
        for cik, method in found.items():
            rows.append({"permco": permco, "cik": cik, "method": method, "first": span.loc[cik, "first"],
                         "last": span.loc[cik, "last"], "n": int(span.loc[cik, "n"]),
                         "name": g.sort_values("last")["name"].iloc[-1], "listed_first": first, "listed_last": last})
    m = pd.DataFrame(rows, columns=["permco", "cik", "method", "first", "last", "n", "name", "listed_first", "listed_last"])
    # One company per CIK: the better method, then the longer overlap of listing and filings.
    rank = {"manual": -1, "exact": 0, "core": 1, "ticker": 2, "fuzzy": 3}
    m["_r"] = m["method"].map(rank)
    m["_o"] = (m[["last", "listed_last"]].min(axis=1) - m[["first", "listed_first"]].max(axis=1)).dt.days
    return m.sort_values(["_r", "_o"], ascending=[True, False]).drop_duplicates("cik").drop(columns=["_r", "_o"])


def run_link(cfg: Config) -> pd.DataFrame:
    from pilot.cli import CheckFailed
    from pilot.t1_download import _sec_identity
    from pilot.universe import _proxy_module, build_universe

    p = cfg.paths
    if p.cik_link.exists() and not (p.reports / "link.json").exists():
        raise SystemExit(f"{p.cik_link} already exists and wasn't built by this config (WRDS, or another run's "
                         "link_file?); not overwriting it")
    stocks = pd.read_parquet(p.crsp_stocks)
    u = build_universe(stocks, cfg.universe_years, cfg.universe_size, _proxy_module(cfg), cfg.universe_cohort_year)
    start, end = pd.Timestamp(cfg.filed_after), pd.Timestamp(cfg.filed_through)
    mine = stocks[stocks["permco"].isin(u["permco"]) & stocks["date"].between(start, end)]
    companies = (mine.dropna(subset=["comnam"]).groupby(["permco", "permno", "comnam", "ticker"], dropna=False)["date"]
                 .agg(first="min", last="max").reset_index().rename(columns={"comnam": "name"}))
    still = set(stocks.loc[stocks["date"] == stocks["date"].max(), "permno"].astype(int))

    client = Client(*_sec_identity())
    rows = []
    for y, q in quarters(date.fromisoformat(cfg.filed_after), date.fromisoformat(cfg.filed_through)):
        rows += form_index(client, y, q, p.data / "edgar_index")
        log.info("form index %d Q%d: %d 10-Ks so far", y, q, len(rows))
    f = pd.DataFrame(rows)
    f["filed"] = pd.to_datetime(f["filed"])
    filers = f.groupby(["cik", "name"])["filed"].agg(first="min", last="max", n="size").reset_index()
    cur = json.loads(client.get("https://www.sec.gov/files/company_tickers.json"))
    tickers = {v["ticker"].replace("-", ""): (str(v["cik_str"]).zfill(10), v["title"]) for v in cur.values()}

    m = match(companies, filers, tickers, still)
    out = m.merge(u[["permco", "permno"]].drop_duplicates(), on="permco")
    out = out.rename(columns={"first": "link_start", "last": "link_end"})
    out[["permno", "cik", "link_start", "link_end", "method", "name"]].to_csv(p.cik_link, index=False)

    # ---- check
    firms = u.drop_duplicates("permco").set_index("permco")
    unmatched = sorted(firms.loc[~firms.index.isin(m["permco"]), "ticker"])
    fy = u.assign(ok=u["permco"].isin(m["permco"])).groupby("filing_year")["ok"].mean().round(4).to_dict()
    # Survivorship check: firms that left must be matched about as often as firms that stayed.
    stays = u.assign(ok=u["permco"].isin(m["permco"]), stays=u["permno"].isin(still)).drop_duplicates("permco")
    by_fate = stays.groupby("stays")["ok"].mean().round(4).to_dict()
    write_report(cfg, "link", {
        "companies": len(firms), "matched": int(m["permco"].nunique()), "by_method": m["method"].value_counts().to_dict(),
        "match_rate_by_filing_year": fy, "match_rate_still_trading": by_fate.get(True),
        "match_rate_left_crsp": by_fate.get(False), "unmatched": unmatched,
        "to_review": m[m["method"].isin(["fuzzy", "ticker", "manual"])][["name", "cik", "method"]].to_dict("records")})
    print(f"\n[link check] matched {m['permco'].nunique()} of {len(firms)} companies; by method: "
          f"{m['method'].value_counts().to_dict()}")
    print(f"[link check] match rate by filing year: {fy}")
    print(f"[link check] match rate: still trading {by_fate.get(True)}, left CRSP {by_fate.get(False)}")
    print(f"[link check] unmatched: {unmatched or 'none'}")
    known = {"INTC": "0000050863", "JPM": "0000019617", "META": "0001326801", "GOOGL": "0001652044", "NEM": "0001164727"}
    t = u.drop_duplicates("permco").set_index("ticker")["permco"]
    wrong = [k for k, c in known.items() if k in t.index and c not in set(m.loc[m["permco"] == t[k], "cik"])]
    print(f"[link check] known pilot CIKs wrong or missing: {wrong or 'none'}")
    if wrong:
        raise CheckFailed(f"link disagrees with the pilot's CIKs: {wrong}")
    return m
