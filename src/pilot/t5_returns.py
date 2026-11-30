"""T5: 12-month returns for each firm and SPY, starting at the month-end after the filing."""
from __future__ import annotations

import logging
from datetime import date

import pandas as pd

from pilot.config import Config, write_report

log = logging.getLogger("pilot.t5_returns")

RETURN_COLUMNS = ["ticker", "fy", "filing_date", "window_start", "window_end",
                  "firm_return_pct", "spy_return_pct", "excess_return_pct", "partial", "exit_status"]
# exit_status: "" = traded for the whole window. Otherwise the stock left CRSP during it, and the
# proceeds are held in the benchmark to the window's end: "delisted" = CRSP gives the delisting
# return; "unverified" = it does not (see delisting_exits).
# excess_return_pct = firm minus SPY over the same window, in percentage points (market-adjusted;
# no beta adjustment).


class MissingPrice(KeyError):
    pass


# --------------------------------------------------------------------------- prices

CRSP_SOURCE = ("CRSP monthly (ret_adj, Shumway delisting rule); benchmark = CRSP sprtrn (S&P 500 price return) "
               "plus CRSP market dividend yield vwretd-vwretx (approximate total return)")


def resolve_permnos(stocks: pd.DataFrame, tickers: list[str]) -> dict[str, int]:
    """One PERMNO per ticker: the PERMNO that carried the ticker in the latest month it appears.
    Tickers get reused (COP, JPM, META each match two PERMNOs), so the most recent holder wins;
    the chosen PERMNO's whole history is used, so an old ticker (FB) is still followed."""
    out = {}
    for t in tickers:
        rows = stocks[stocks["ticker"] == t]
        if rows.empty:
            raise SystemExit(f"{t} not found in the CRSP stock file")
        last = rows[rows["date"] == rows["date"].max()]
        out[t] = int(last.sort_values("mktcap", ascending=False)["permno"].iloc[0])
    return out


def _index_from_returns(rets: pd.Series, name: str) -> pd.DataFrame:
    """Monthly returns (index = month-end dates) -> long table of a total-return index (first = 100).
    Raises if a month is missing in the middle, since compounding would silently skip it."""
    rets = rets.sort_index()
    months = rets.index.to_period("M")
    full = pd.period_range(months.min(), months.max(), freq="M")
    if len(full) != len(months):
        missing = [str(m) for m in full.difference(months)]
        raise RuntimeError(f"{name}: missing months {missing[:5]}")
    rets = rets.fillna(0.0)
    rets.iloc[0] = 0.0  # the index starts at 100 in the first month
    level = 100.0 * (1.0 + rets).cumprod()
    return pd.DataFrame({"date": level.index, "ticker": name, "adj_close": level.values})


def benchmark_total_return(market: pd.DataFrame) -> pd.Series:
    """Approximate S&P 500 total return: its price return (sprtrn) plus the dividend return of the
    CRSP value-weighted market (vwretd - vwretx). CRSP has no S&P 500 total return, and the market's
    dividend yield is close to the index's, so the error is a few basis points a year."""
    m = market.set_index("date").sort_index()
    return m["sprtrn"] + (m["vwretd"] - m["vwretx"])


def _bridge_gaps(s: pd.DataFrame) -> tuple[pd.Series, list[str]]:
    """Monthly returns of one stock, with any missing months bridged. The stock file drops months
    priced under $1, so a stock can vanish and come back. The first month back then gets the
    split-adjusted price change over the whole gap (dividends in the gap are lost), so the fall
    isn't skipped. Returns (returns, months bridged)."""
    s = s.sort_index()
    rets = s["ret_adj"].copy()
    n = s.index.year * 12 + s.index.month
    adj = s["prc"] / s["cfacpr"]
    bridged = []
    for i in range(1, len(s)):
        if n[i] - n[i - 1] > 1:
            rets.iloc[i] = adj.iloc[i] / adj.iloc[i - 1] - 1
            bridged.append(str(s.index[i].date()))
    return rets, bridged


def build_universe_prices(cfg: Config) -> pd.DataFrame:
    """Full sample: one index per PERMNO (tickers get reused, PERMNOs don't) and the benchmark."""
    p = cfg.paths
    for f in (p.crsp_stocks, p.crsp_market):
        if not f.exists():
            raise FileNotFoundError(f)
    permnos = {n for f in cfg.firms for _, n in f.permno_by_year}
    stocks = pd.read_parquet(p.crsp_stocks, columns=["permno", "date", "ret_adj", "prc", "cfacpr"])
    stocks = stocks[stocks["permno"].isin(permnos)].assign(date=lambda d: pd.to_datetime(d["date"]))
    out = []
    for pn, g in stocks.groupby("permno"):
        rets, bridged = _bridge_gaps(g.set_index("date"))
        if bridged:
            log.warning("PERMNO %s: bridged missing months, back on %s", pn, bridged)
        rets = rets.fillna(0.0)
        rets.iloc[0] = 0.0
        out.append(pd.DataFrame({"date": rets.index, "ticker": str(pn),
                                 "adj_close": 100.0 * (1.0 + rets).cumprod().to_numpy()}))
    out.append(_index_from_returns(benchmark_total_return(pd.read_csv(p.crsp_market, parse_dates=["date"])),
                                   cfg.benchmark_ticker))
    return pd.concat(out, ignore_index=True)


MAX_DELIST_LAG_MONTHS = 3


def shumway(dlret, dlstcd) -> float:
    """Delisting return, with the Shumway (1997) fill the stock file uses: missing and
    performance-related (500, 520-584) = -30%, missing otherwise = 0%."""
    if pd.notna(dlret):
        return float(dlret)
    return -0.30 if pd.notna(dlstcd) and (dlstcd == 500 or 520 <= dlstcd <= 584) else 0.0


def delisting_exits(stocks: pd.DataFrame, delist: pd.DataFrame | None, unverified_pct: float) -> dict[int, dict]:
    """How each stock that leaves the file before its end is treated: {permno: {return, status}}.

    `return` is earned after the stock's last month. If that month's row carries a delisting code,
    ret_adj already includes the delisting return, so it is 0. Most delisting months have no row:
    the stock file drops rows with a missing price, and the delisting return goes with them (Silicon
    Valley Bank's last row is February 2023, at $288). Those use the delisting file when it has a
    record within MAX_DELIST_LAG_MONTHS, and otherwise count as "unverified" and get `unverified_pct`."""
    s = stocks.sort_values("date").groupby("permno").tail(1)
    out = {}
    for r in s[s["date"] < stocks["date"].max()].itertuples():
        if pd.notna(r.dlstcd) and r.dlstcd != 100:
            out[int(r.permno)] = {"return": 0.0, "status": "delisted"}
            continue
        found = None
        if delist is not None:
            d = delist[(delist["permno"] == r.permno) & (delist["dlstcd"] != 100)]
            lag = (d["dlstdt"].dt.year - r.date.year) * 12 + d["dlstdt"].dt.month - r.date.month
            d = d[lag.between(0, MAX_DELIST_LAG_MONTHS)]
            found = d.iloc[0] if len(d) else None
        out[int(r.permno)] = ({"return": unverified_pct / 100.0, "status": "unverified"} if found is None else
                              {"return": shumway(found["dlret"], found["dlstcd"]), "status": "delisted"})
    return out


def load_exits(cfg: Config) -> dict[str, dict]:
    """delisting_exits by price-series name. Empty for the pilot, whose firms all trade throughout."""
    p = cfg.paths
    if not cfg.point_in_time:
        return {}
    stocks = pd.read_parquet(p.crsp_stocks, columns=["permno", "date", "dlstcd"])
    stocks["date"] = pd.to_datetime(stocks["date"])
    permnos = {n for f in cfg.firms for _, n in f.permno_by_year}
    delist = None
    if p.crsp_delist.exists():
        delist = pd.read_csv(p.crsp_delist)
        delist.columns = [c.lower() for c in delist.columns]
        delist["dlstdt"] = pd.to_datetime(delist["dlstdt"])
        for c in ("dlret", "dlstcd"):  # WRDS writes letter codes for missing
            delist[c] = pd.to_numeric(delist[c], errors="coerce")
    end = stocks["date"].max()
    mine = stocks[stocks["permno"].isin(permnos)]
    if mine["date"].max() < end:  # keep the file's end date even if no universe stock reaches it
        mine = pd.concat([mine, pd.DataFrame({"permno": [-1], "date": [end], "dlstcd": [float("nan")]})])
    return {str(k): v for k, v in delisting_exits(mine, delist, cfg.unverified_exit_return).items() if k != -1}


def build_prices_from_crsp(cfg: Config) -> pd.DataFrame:
    """Month-end total-return index for every firm and the benchmark, from the CRSP files.
    Firms use ret_adj (dividends and delisting returns); the benchmark is benchmark_total_return()."""
    p = cfg.paths
    for f in (p.crsp_stocks, p.crsp_market):
        if not f.exists():
            raise FileNotFoundError(f)
    stocks = pd.read_parquet(p.crsp_stocks, columns=["permno", "date", "ticker", "mktcap", "ret_adj"])
    stocks["date"] = pd.to_datetime(stocks["date"])
    permnos = resolve_permnos(stocks, cfg.tickers)
    log.info("CRSP PERMNOs: %s", permnos)
    out = []
    for t, pn in permnos.items():
        s = stocks[stocks["permno"] == pn].set_index("date")["ret_adj"]
        out.append(_index_from_returns(s, t))
        if s.index.max() < stocks["date"].max():
            log.warning("%s (PERMNO %s) has CRSP data only through %s; later windows will be gaps. "
                        "The stock file keeps only SHRCD 10/11, so a firm that became a REIT drops out.",
                        t, pn, s.index.max().date())
    out.append(_index_from_returns(benchmark_total_return(pd.read_csv(p.crsp_market, parse_dates=["date"])),
                                   cfg.benchmark_ticker))
    return pd.concat(out, ignore_index=True)


def load_prices(cfg: Config) -> tuple[pd.DataFrame, str]:
    """Build prices from the CRSP files when they are present (and refresh the local cache);
    otherwise use the cached data/prices_monthly.csv. Both are git-ignored: CRSP is licensed
    data, so each teammate needs their own copy of the CRSP files (README_DATA.md)."""
    p = cfg.paths
    tickers = cfg.tickers + [cfg.benchmark_ticker]
    if p.crsp_stocks.exists() and p.crsp_market.exists():
        monthly = build_universe_prices(cfg) if cfg.point_in_time else build_prices_from_crsp(cfg)
        monthly.to_csv(p.prices, index=False)
        p.prices_source.write_text(CRSP_SOURCE + "\n")
        return monthly, CRSP_SOURCE
    if cfg.point_in_time:  # delistings can't be classified from the cached index alone
        raise SystemExit("the full sample needs the two CRSP files in data/ (README_DATA.md)")
    if p.prices.exists():
        cached = pd.read_csv(p.prices, parse_dates=["date"])
        origin = p.prices_source.read_text().strip() if p.prices_source.exists() else "origin not recorded"
        if not origin.startswith("CRSP"):
            raise SystemExit(f"cached {p.prices.name} is not from CRSP ({origin}); put the CRSP files in data/")
        if not set(tickers) <= set(cached["ticker"]):
            raise SystemExit("cached prices are missing tickers; put the CRSP files in data/ to rebuild")
        return cached, f"cached {p.prices.relative_to(p.root)}, {origin}"
    raise SystemExit(f"no CRSP files ({p.crsp_stocks.name}, {p.crsp_market.name}) and no cached prices in "
                     "data/. CRSP is licensed and not in the repo: get the two files from WRDS as "
                     "described in README_DATA.md and put them in data/.")


# --------------------------------------------------------------------------- window


def _by_month(prices: pd.Series) -> tuple[pd.Series, pd.Series]:
    """(last price, its date) per calendar month."""
    prices = prices.dropna().sort_index()
    prices.index = pd.to_datetime(prices.index)
    last = prices.groupby(prices.index.to_period("M")).tail(1)  # one price per month
    months = last.index.to_period("M")
    return pd.Series(last.values, index=months), pd.Series(last.index, index=months)


def compute_window(filing_date: date, prices: pd.Series, months: int = 12, bench: pd.Series | None = None,
                   exit_return: float = 0.0) -> dict:
    """Return over [m0, m0 + months], where m0 is the last trading day of the filing month.

    `prices` is indexed by month-end trading dates. If the filing landed after that month's
    last trading day, the window starts at the next month-end so it never precedes the filing.
    If m0 + months is past the latest price, the latest month is used and partial=True.

    With `bench` (the benchmark's prices), "latest" means the benchmark's latest month. A stock whose
    prices stop before that has left the market: it earns `exit_return` (its delisting return) and the
    proceeds are held in the benchmark to the window's end. The window is full, not partial, so firms
    that fail or are bought stay in every statistic. `exit_month` says when, else None.
    """
    by_month, dates = _by_month(prices)
    if bench is not None:
        b_month, b_dates = _by_month(bench)
        latest, firm_latest = b_month.index.max(), by_month.index.max()
    else:
        latest = firm_latest = by_month.index.max()

    m0 = pd.Period(filing_date, "M")
    if m0 in dates.index and dates[m0].date() < filing_date:
        m0 += 1
    if m0 not in by_month.index:
        raise MissingPrice(f"no month-end price for {m0}")
    end = m0 + months
    partial = end > latest
    if partial:
        end = latest
    if firm_latest < end:
        for m in (firm_latest, end):
            if m not in b_month.index:
                raise MissingPrice(f"no benchmark price for {m}")
        growth = (by_month[firm_latest] / by_month[m0]) * (1 + exit_return) * (b_month[end] / b_month[firm_latest])
        return {
            "window_start": dates[m0].date(), "window_end": b_dates[end].date(),
            "return_pct": (growth - 1.0) * 100.0, "partial": bool(partial),
            "months": (end - m0).n, "exit_month": str(firm_latest),
        }
    if end not in by_month.index:
        raise MissingPrice(f"no month-end price for {end}")
    return {
        "window_start": dates[m0].date(), "window_end": dates[end].date(),
        "return_pct": (by_month[end] / by_month[m0] - 1.0) * 100.0, "partial": bool(partial),
        "months": (end - m0).n, "exit_month": None,
    }


# --------------------------------------------------------------------------- main step


def run_returns(cfg: Config) -> pd.DataFrame:
    from pilot.cli import CheckFailed

    p = cfg.paths
    sim = pd.read_parquet(p.similarity)
    sim["filing_date"] = pd.to_datetime(sim["filing_date"]).dt.date
    monthly, source = load_prices(cfg)
    wide = monthly.pivot(index="date", columns="ticker", values="adj_close").sort_index()
    bench = cfg.benchmark_ticker
    exits = load_exits(cfg)
    firms = {f.ticker: f for f in cfg.firms}

    rows, gaps, left, n_not_member = [], [], [], 0
    for r in sim.sort_values(["ticker", "fy"]).itertuples():
        firm, series = firms.get(r.ticker), r.ticker
        if firm is not None and cfg.point_in_time:
            if not firm.is_member(r.filing_date.year):
                n_not_member += 1  # an earlier filing, kept only for the firm's own history
                continue
            series = firm.price_series(r.filing_date.year)
        ex = exits.get(series, {"return": 0.0, "status": "unverified"})
        try:
            fw = compute_window(r.filing_date, wide[series], cfg.return_window_months, wide[bench], ex["return"])
            bw = compute_window(r.filing_date, wide[bench], cfg.return_window_months)
        except (MissingPrice, KeyError) as e:
            gaps.append(f"{r.ticker} FY{r.fy}: {e}")
            continue
        if (fw["window_start"], fw["window_end"]) != (bw["window_start"], bw["window_end"]):
            gaps.append(f"{r.ticker} FY{r.fy}: firm and {bench} windows differ {fw} vs {bw}")
        if fw["exit_month"]:
            left.append({"ticker": r.ticker, "name": firm.name if firm else r.ticker, "fy": r.fy,
                         "filing_date": str(r.filing_date), "exit_month": fw["exit_month"],
                         "status": ex["status"], "return_pct": round(fw["return_pct"], 1)})
        rows.append({"ticker": r.ticker, "fy": r.fy, "filing_date": r.filing_date,
                     "window_start": fw["window_start"], "window_end": fw["window_end"],
                     "firm_return_pct": fw["return_pct"], "spy_return_pct": bw["return_pct"],
                     "excess_return_pct": fw["return_pct"] - bw["return_pct"],
                     "partial": fw["partial"], "exit_status": ex["status"] if fw["exit_month"] else ""})
    ret = pd.DataFrame(rows, columns=RETURN_COLUMNS)
    for c in ("filing_date", "window_start", "window_end"):
        ret[c] = pd.to_datetime(ret[c])
    ret.to_parquet(p.returns, index=False)

    # ---- check
    latest = pd.Timestamp(wide.index.max())
    start_ok = bool((ret["window_start"] >= ret["filing_date"]).all())
    should_be_partial = [
        (pd.Period(fd, "M") + cfg.return_window_months) > latest.to_period("M")
        for fd in ret["filing_date"]
    ]
    partial_ok = ret["partial"].tolist() == should_be_partial
    coverage = {t: {"first": str(wide[t].first_valid_index().date()),
                    "last": str(wide[t].last_valid_index().date()),
                    "months": int(wide[t].notna().sum())} for t in wide.columns}
    write_report(cfg, "returns", {
        "rows": len(ret), "source": source, "latest_price_month": latest.strftime("%b %Y"),
        "price_coverage": coverage, "gaps": gaps, "start_after_filing": start_ok,
        "partial_flag_correct": partial_ok,
        "exits": left, "exits_unverified": sum(x["status"] == "unverified" for x in left),
        "unverified_exit_return": cfg.unverified_exit_return, "filings_outside_universe_years": n_not_member,
        "partial_windows": ret[ret["partial"]][["ticker", "fy", "window_start", "window_end"]]
        .astype(str).to_dict("records"),
    })
    print(f"\n[T5 check] prices from {source}; latest month-end {latest.date()}")
    if len(firms) <= 40:
        print(ret.assign(firm_return_pct=ret.firm_return_pct.round(1),
                         spy_return_pct=ret.spy_return_pct.round(1),
                         excess_return_pct=ret.excess_return_pct.round(1)).to_string(index=False))
    if left:
        n_unv = sum(x["status"] == "unverified" for x in left)
        print(f"[T5 check] stock left CRSP during the window: {len(left)} (kept; proceeds held in {bench})")
        if n_unv:
            log.warning("%d of them have NO delisting return in CRSP; %+.1f%% assumed. Add data/crsp_delist.csv "
                        "(README_DATA.md). Failed firms are understated until then: %s", n_unv,
                        cfg.unverified_exit_return, sorted({x["ticker"] for x in left if x["status"] == "unverified"}))
    print(f"[T5 check] window start on/after filing date in every row: {start_ok}")
    print(f"[T5 check] partial flag true only where end month is past latest price: {partial_ok}")
    if gaps:
        print(f"[T5 check] gaps: {gaps if len(gaps) <= 40 else len(gaps)}")
    if not (start_ok and partial_ok):
        raise CheckFailed("return window check failed")
    return ret
