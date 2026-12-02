"""The full-sample (point-in-time) parts: universe, download matching, clean cache, bins, exits."""
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from pilot.config import PROJECT_ROOT, Firm, load_config
from pilot.licensing import problems_in
from pilot.t1_download import fiscal_year, match_firm, parse_sec_header
from pilot.t2_clean import clean_key, clean_one
from pilot.t4_bins import assign_bins_prior_year, run_bins
from pilot.t5_returns import _bridge_gaps, compute_window, delisting_exits, shumway
from pilot.t6_plot import chart_firms
from pilot.universe import ciks_for, load_links, sic_division, unique_keys

D = pd.Timestamp


def _months(start, n, values):
    idx = [p.to_timestamp(how="end").normalize() for p in pd.period_range(start, periods=n, freq="M")]
    return pd.Series(values, index=pd.DatetimeIndex(idx), dtype=float)


def _full_cfg(root: Path, universe: pd.DataFrame | None = None, **changes):
    text = (PROJECT_ROOT / "config_full.yaml").read_text()
    for old, new in changes.items():
        text = text.replace(old, new)
    (root / "config_full.yaml").write_text(text)
    (root / "data" / "full").mkdir(parents=True, exist_ok=True)
    if universe is not None:
        universe.to_csv(root / "data" / "full" / "universe.csv", index=False)
    return load_config(root / "config_full.yaml", root=root)


# ------------------------------------------------------------------- config and universe


def test_full_config_reads_firms_from_universe_and_keeps_its_own_folders(tmp_path):
    assert _full_cfg(tmp_path).firms == []  # universe step not run yet
    u = pd.DataFrame({"ticker": ["AAA", "AAA", "NA", "ZZZ"], "name": ["A", "A", "Nano", "Z"], "sector": "X",
                      "permco": [1, 1, 2, 3], "permno": [10, 11, 20, 30], "filing_year": [2019, 2020, 2019, 2019],
                      "rank": 1, "cik": ["0000000001", "0000000001", "0000000002", ""],
                      "other_ciks": ["0000000009", "0000000009", "", ""]})
    cfg = _full_cfg(tmp_path, u)
    assert cfg.tickers == ["AAA", "NA"]  # ZZZ has no CIK; the ticker "NA" is not read as missing
    a = cfg.firms[0]
    assert a.is_member(2020) and not a.is_member(2021)
    assert (a.price_series(2019), a.price_series(2020)) == ("10", "11")  # the share class can change
    assert cfg.firm_by_cik("9").ticker == "AAA"
    assert cfg.paths.similarity == tmp_path / "data/full/similarity.parquet"
    assert cfg.paths.crsp_stocks.parent == tmp_path / "data"
    assert cfg.filed_after == "2014-07-01"


def test_full_config_cannot_overwrite_the_pilot(tmp_path):
    with pytest.raises(ValueError, match="data_dir"):
        _full_cfg(tmp_path, **{"data_dir: data/full": "data_dir: data"})


def test_pilot_firms_are_always_members_and_use_their_ticker():
    cfg = load_config(PROJECT_ROOT / "config.yaml", root=PROJECT_ROOT)
    assert not cfg.point_in_time and cfg.bin_cutoffs == "within_year" and cfg.filed_after == "2016-01-01"
    assert cfg.firms[0].is_member(1999) and cfg.firms[0].price_series(2020) == "INTC"


def test_reused_tickers_get_distinct_keys():
    m = pd.DataFrame({"permco": [1, 2, 2, 3], "ticker": ["S", "S", "S", "T"], "filing_year": [2018, 2020, 2021, 2020]})
    assert unique_keys(m).to_dict() == {2: "S", 1: "S-2", 3: "T"}


def test_cik_links_respect_dates_and_put_the_latest_first(tmp_path):
    (tmp_path / "l.csv").write_text("PERMNO,CIK,link_start,link_end\n1,1288776,2004-08-01,2015-10-01\n"
                                    "1,1652044,2015-10-02,\n1,77,1990-01-01,1999-01-01\n")
    links = load_links(tmp_path / "l.csv")
    assert ciks_for(links, [1], D("2014-07-01"), D("2023-12-31")) == ["0001652044", "0001288776"]
    assert load_links(tmp_path / "none.csv") is None


def test_sic_division():
    assert (sic_division(2834), sic_division(6020), sic_division(None)) == ("Manufacturing", "Finance", "Other")


def test_crsp_files_in_a_full_run_folder_are_blocked(tmp_path):
    for name in ("returns.parquet", "universe.csv", "prices_monthly.csv"):
        assert "git-ignored" in problems_in(tmp_path / "x", f"data/full/{name}")[0]


# ------------------------------------------------------------------- download


def test_fiscal_year_handles_52_53_week_and_spring_year_ends():
    assert [fiscal_year(d) for d in (date(2021, 1, 2), date(2022, 1, 1), date(2022, 12, 31))] == [2020, 2021, 2022]
    assert fiscal_year(date(2020, 5, 31)) == 2019 and fiscal_year(date(2020, 6, 30)) == 2020


def test_combined_filing_matches_the_firm_in_the_universe():
    h = parse_sec_header("<SEC-HEADER>\nCENTRAL INDEX KEY:\t\t0000000111\nCENTRAL INDEX KEY:\t\t0000000222\n"
                         "CONFORMED PERIOD OF REPORT:\t20201231\n</SEC-HEADER>")
    assert h["cik"] == "0000000111" and h["all_ciks"] == ["0000000111", "0000000222"]

    class Cfg:
        firms = [Firm("SUB", "0000000222", "Sub", "X"), Firm("PAR", "0000000111", "Par", "X")]
        firm_by_cik = lambda self, c: next((f for f in self.firms if int(c) in map(int, f.ciks)), None)  # noqa: E731

    assert match_firm(Cfg(), Path("raw/0000000222/10-K/a"), h).ticker == "SUB"
    assert match_firm(Cfg(), Path("raw/other/10-K/a"), h).ticker == "PAR"
    Cfg.firms = Cfg.firms[:1]  # only the second filer is in the universe
    assert match_firm(Cfg(), Path("raw/other/10-K/a"), h).ticker == "SUB"


INDEX_PAGE = b"""<table><tr><th>Seq</th></tr>
<tr><td>1</td><td>10-K</td><td><a href="/ix?doc=/Archives/edgar/data/2/a/main.htm">main.htm</a> iXBRL</td><td>10-K</td><td>9</td></tr>
<tr><td>2</td><td>AR</td><td><a href="/Archives/edgar/data/2/a/ar.htm">ar.htm</a></td><td>EX-13.1</td><td>9</td></tr>
<tr><td>3</td><td>img</td><td><a href="/Archives/edgar/data/2/a/x.jpg">x.jpg</a></td><td>GRAPHIC</td><td>9</td></tr></table>"""


class FakeClient:
    """Answers like sec.gov for one good CIK (2); CIK 1 is down."""

    def __init__(self):
        self.urls = []

    def get(self, url):
        self.urls.append(url)
        if "CIK0000000001" in url:
            raise RuntimeError("HTTP 503")
        if "submissions/CIK" in url:
            return json.dumps({"name": "OTHER NAME", "filings": {"recent": {
                "accessionNumber": ["0-18-1", "0-18-2", "0-20-9"], "form": ["10-K", "10-K/A", "10-K"],
                "filingDate": ["2018-08-20", "2018-09-01", "2020-08-20"],
                "reportDate": ["2018-06-30", "2018-06-30", "2020-06-30"]}, "files": []}}).encode()
        if url.endswith("-index.html"):
            return INDEX_PAGE
        return SUB.format("main text" if "main" in url else "annual report").encode()


def test_light_download_skips_failures_and_keeps_only_the_10k_and_exhibit(tmp_path, monkeypatch):
    from pilot import t1_download

    u = pd.DataFrame({"ticker": ["AAA", "BBB"], "name": ["A", "B"], "sector": "X", "permco": [1, 2], "permno": [1, 2],
                      "filing_year": 2019, "rank": 1, "cik": ["0000000001", "0000000002"], "other_ciks": ""})
    cfg = _full_cfg(tmp_path, u)
    client, real = FakeClient(), t1_download._fetch_light
    monkeypatch.setattr(t1_download, "_fetch_light", lambda c, r: real(c, r, client))
    m = t1_download.run_download(cfg)  # the name mismatch is counted, not fatal
    assert m[["ticker", "fy"]].values.tolist() == [["BBB", 2018]]  # the 2020 filing is after the last universe year
    rep = json.loads((cfg.paths.reports / "download.json").read_text())
    assert rep["download_failures"][0]["ticker"] == "AAA" and rep["firms_without_filings"] == ["AAA"]
    assert rep["amendments_dropped"][0]["form"] == "10-K/A"
    assert not any(x.endswith(".jpg") for x in client.urls)
    raw = (tmp_path / m["path"][0]).read_text()
    assert "main text" in raw and "annual report" in raw and "<TYPE>EX-13\n" in raw
    n = len(client.urls)
    t1_download.run_download(cfg)  # rerun: lists again, downloads nothing
    assert not any("Archives" in x for x in client.urls[n:])


def test_form_index_and_quarters():
    from pilot.edgar import parse_form_index, quarters

    text = ("Form Type   Company Name                 CIK         Date Filed  File Name\n"
            "10-K        SVB FINANCIAL GROUP          719739      2023-02-24  edgar/data/719739/0000719739-23-000021.txt\n"
            "10-K/A      SVB FINANCIAL GROUP          719739      2023-03-01  edgar/data/719739/x.txt\n"
            "10-Q        OTHER                        1           2023-03-01  edgar/data/1/y.txt\n")
    assert parse_form_index(text) == [{"form": "10-K", "name": "SVB FINANCIAL GROUP", "cik": "0000719739",
                                       "filed": "2023-02-24"}]
    assert quarters(date(2014, 7, 1), date(2015, 1, 5)) == [(2014, 3), (2014, 4), (2015, 1)]


def test_client_refuses_other_sites():
    from pilot.edgar import Client
    with pytest.raises(ValueError, match="not an SEC address"):
        Client("n", "e", get=None).get("https://example.com/x")


# ------------------------------------------------------------------- CIK matching


def test_names_match_across_crsp_and_edgar_spellings():
    from pilot.cik_link import core_key, exact_key
    assert exact_key("S V B FINANCIAL GROUP") == exact_key("SVB FINANCIAL GROUP")
    assert exact_key("INTERNATIONAL BUSINESS MACHS COR") != exact_key("INTL GAME TECHNOLOGY")
    assert exact_key("MARATHON PETROLEUM CORP") == exact_key("Marathon Petroleum Corp")
    assert exact_key("U HAUL HOLDING CO") == exact_key("U-Haul Holding Co /NV/")
    assert core_key("AMAZON COM INC") == core_key("AMAZON.COM, INC.") and core_key("CATERPILLAR INC") == "CATERPILLAR"


def test_match_prefers_certainty_and_never_shares_a_cik():
    from pilot.cik_link import match

    def co(permco, name, ticker, first="2014-07-31", last="2023-12-29"):
        return {"permco": permco, "permno": permco, "name": name, "ticker": ticker, "first": D(first), "last": D(last)}

    def filer(cik, name, first="2015-02-01", last="2023-02-01"):
        return {"cik": cik, "name": name, "first": D(first), "last": D(last), "n": 9}

    companies = pd.DataFrame([co(1, "S V B FINANCIAL GROUP", "SIVB"), co(2, "GOOGLE INC", "GOOGL", last="2015-09-30"),
                              co(2, "ALPHABET INC", "GOOGL", first="2015-10-30"), co(3, "NOTHING LIKE IT", "ZZZZ"),
                              co(4, "ACME HOLDINGS NEW", "ACM"), co(5, "OLD DEAD CO", "ODC", last="2014-09-30"),
                              co(6, "UNITED PARCEL SRVC INC", "UPS")])
    filers = pd.DataFrame([filer("A", "SVB FINANCIAL GROUP"), filer("G", "Google Inc.", last="2015-02-06"),
                           filer("H", "Alphabet Inc.", first="2016-02-11"), filer("C", "ACME CORP"), filer("X", "ACME INC"),
                           filer("O", "OLD DEAD CO", first="2021-01-01"), filer("U", "UNITED PARCEL SERVICE INC")])
    m = match(companies, filers, {"UPS": ("U", "UNITED PARCEL SERVICE INC")}, {1, 2, 4, 6})
    got = m.groupby("permco")["cik"].apply(lambda c: sorted(c)).to_dict()
    assert got == {1: ["A"], 2: ["G", "H"], 6: ["U"]}  # 4 is ambiguous; 5's namesake filed years later; 3 has no match
    assert not m["cik"].duplicated().any()


# ------------------------------------------------------------------- clean


SUB = "<DOCUMENT>\n<TYPE>10-K\n<TEXT><html><body><p>{}</p></body></html></TEXT>\n</DOCUMENT>"


def test_clean_cache_is_reused_and_invalidated(tmp_path):
    raw, out = tmp_path / "r.txt", tmp_path / "c_2020.txt"
    raw.write_text(SUB.format("hello world"))
    key = clean_key()
    assert clean_one(raw, out, "A1", ["mdna"], key)["cached"] is False
    assert clean_one(raw, out, "A1", ["mdna"], key)["cached"] is True
    raw.write_text(SUB.format("different text"))
    assert clean_one(raw, out, "A2", ["mdna"], key)["cached"] is False  # another filing for that firm-year
    assert "different" in out.read_text()
    assert clean_one(raw, out, "A2", ["mdna"], "newcode")["cached"] is False


def test_bad_filing_is_reported_not_raised(tmp_path):
    (tmp_path / "r.txt").write_text("no documents here")
    assert "no <DOCUMENT>" in clean_one(tmp_path / "r.txt", tmp_path / "o.txt", "A", ["mdna"], "k")["gap"]
    assert "FileNotFoundError" in clean_one(tmp_path / "x", tmp_path / "o.txt", "A", ["mdna"], "k")["error"]


# ------------------------------------------------------------------- bins


def test_prior_year_bins_ignore_later_filings():
    s = pd.DataFrame({"ticker": list("abcdefghij") * 2, "score": [*range(1, 11), *range(1, 11)]})
    year = pd.Series([2019] * 10 + [2020] * 10)
    got = assign_bins_prior_year(s, "score", year, descending=True)
    assert got["bin"][:10].isna().all()  # no earlier year to set cutoffs
    b = dict(zip(got["ticker"][10:], got["bin"][10:]))
    assert b["j"] == 1 and b["a"] == 5  # highest change = B1
    s2 = s.copy()
    s2.loc[19, "score"] = 1000  # another filing in the same year
    got2 = assign_bins_prior_year(s2, "score", year, descending=True)
    assert got2["bin"][10:19].tolist() == got["bin"][10:19].tolist()
    sim = assign_bins_prior_year(s, "score", year, descending=False)
    assert sim["bin"].iloc[10] == 1  # lowest similarity = B1


def test_filings_outside_universe_years_build_history_but_get_no_bin(tmp_path):
    rng = np.random.default_rng(0)
    names = [f"F{i}" for i in range(60)]
    u = pd.DataFrame([{"ticker": t, "name": t, "sector": "X", "permco": i, "permno": i + 1, "filing_year": y, "rank": 1,
                       "cik": f"{i + 1:010d}", "other_ciks": ""}
                      for i, t in enumerate(names) for y in (2018, 2019) if not (t == "F0" and y == 2019)])
    cfg = _full_cfg(tmp_path, u)
    sim = pd.DataFrame([{"ticker": t, "fy": fy, "filing_date": D(fy + 1, 2, 10),
                         "cosine_sim": 1 - rng.uniform(0.01, 0.1), "jaccard_sim": 0.5}
                        for t in names for fy in (2015, 2016, 2017, 2018)])
    sim.to_parquet(cfg.paths.similarity)
    out = run_bins(cfg).set_index(["ticker", "fy"])
    assert out["bin"].dropna().index.get_level_values("fy").unique().tolist() == [2018]
    assert pd.isna(out.loc[("F0", 2018), "bin"]) and out.loc[("F0", 2018), "rel_change"] > 0


# ------------------------------------------------------------------- returns


def test_firm_that_leaves_is_kept_and_its_proceeds_held_in_the_benchmark():
    bench = _months("2020-01", 24, [100 * 1.01 ** i for i in range(24)])
    firm = _months("2020-01", 6, [100, 100, 100, 100, 100, 150])  # last price June 2020
    w = compute_window(date(2020, 2, 10), firm, 12, bench, exit_return=-0.40)
    assert w["partial"] is False and w["exit_month"] == "2020-06"
    assert (w["window_end"].year, w["window_end"].month) == (2021, 2)
    assert w["return_pct"] == pytest.approx((1.5 * 0.6 * 1.01 ** 8 - 1) * 100)
    total_loss = compute_window(date(2020, 2, 10), firm, 12, bench, exit_return=-1.0)
    assert total_loss["return_pct"] == pytest.approx(-100.0)


def test_partial_means_the_benchmark_has_ended_not_the_firm():
    bench = _months("2020-01", 12, [100.0] * 12)
    assert compute_window(date(2020, 6, 5), _months("2020-01", 12, [100.0] * 12), 12, bench)["partial"] is True
    w = compute_window(date(2020, 6, 5), _months("2020-01", 8, [100.0] * 8), 12, bench)
    assert w["partial"] is True and w["exit_month"] == "2020-08"


def test_exits_use_the_stock_file_then_the_delisting_file_then_the_assumption():
    end = D("2024-12-31")
    stocks = pd.DataFrame({"permno": [1, 2, 3, 4, 5], "date": [D("2023-04-28"), D("2023-02-28"), D("2022-06-30"),
                           D("2020-01-31"), end], "dlstcd": [584.0, None, None, None, 100.0]})
    delist = pd.DataFrame({"permno": [2, 4], "dlstdt": [D("2023-03-28"), D("2021-06-30")], "dlstcd": [574.0, 574.0],
                           "dlret": [-0.99, -0.99]})
    e = delisting_exits(stocks, delist, -25.0)
    assert e[1] == {"return": 0.0, "status": "delisted"}       # ret_adj already has it
    assert e[2] == {"return": -0.99, "status": "delisted"}     # from the delisting file
    assert e[3] == {"return": -0.25, "status": "unverified"}   # nothing known
    assert e[4]["status"] == "unverified"                      # record is 17 months after the last price
    assert 5 not in e                                          # still trading


def test_shumway_fill():
    assert shumway(float("nan"), 574) == -0.30 and shumway(float("nan"), 231) == 0.0 and shumway(-0.8, 574) == -0.8


def test_missing_months_are_bridged_by_the_price_change():
    idx = pd.to_datetime(["2023-03-31", "2023-07-31", "2023-08-31"])
    s = pd.DataFrame({"ret_adj": [0.05, 0.02, 0.10], "prc": [2.0, 1.0, 1.1], "cfacpr": [1.0, 1.0, 1.0]}, index=idx)
    rets, bridged = _bridge_gaps(s)
    assert rets.tolist() == pytest.approx([0.05, -0.5, 0.10]) and bridged == ["2023-07-31"]


# ------------------------------------------------------------------- charts


def test_full_sample_charts_a_fixed_sample():
    firms = [{"ticker": f"T{i:03d}"} for i in range(100)]
    binned = pd.DataFrame([{"ticker": f["ticker"], "fy": y} for f in firms for y in (2019, 2020)])
    picked = chart_firms(firms, binned)
    assert len(picked) == 12 and picked == chart_firms(firms, binned)
    assert chart_firms(firms[:19], binned) == firms[:19]


# ------------------------------------------------------------------- tidy


def test_tidy_drops_full_text_keeps_sections_and_blocks_recleaning(tmp_path, monkeypatch):
    from pilot import t1_download, t2_clean
    from pilot.cli import CheckFailed
    from pilot.tidy import is_stub, run_tidy

    u = pd.DataFrame({"ticker": ["BBB"], "name": ["B"], "sector": "X", "permco": [2], "permno": [2],
                      "filing_year": 2019, "rank": 1, "cik": ["0000000002"], "other_ciks": ""})
    cfg = _full_cfg(tmp_path, u)
    prose = "<p>" + "</p><p>".join(["we face many risks in our markets and discuss them here"] * 200) + "</p>"
    page = ("<p>Item 1A. Risk Factors</p>" + prose + "<p>Item 1B. Unresolved Staff Comments</p><p>Item 7. Management's "
            "Discussion and Analysis</p>" + prose + "<p>Item 7A. Quantitative and qualitative disclosures</p>")

    class C(FakeClient):
        def get(self, url):
            return SUB.format(page).encode() if url.endswith("main.htm") else super().get(url)

    client, real = C(), t1_download._fetch_light
    monkeypatch.setattr(t1_download, "_fetch_light", lambda c, r: real(c, r, client))
    raw = tmp_path / t1_download.run_download(cfg)["path"][0]
    t2_clean.run_clean(cfg, workers=1)
    sections = {f.name: f.read_text() for f in cfg.paths.sections.glob("*.txt")}
    assert len(sections) == 2
    out = run_tidy(cfg)
    assert out["done"] == 1 and is_stub(raw) and raw.stat().st_size < 600
    assert not (cfg.paths.clean / "0000000002_2018.txt").exists()
    with pytest.raises(CheckFailed, match="tidy"):
        t2_clean.run_clean(cfg, workers=1)
    assert {f.name: f.read_text() for f in cfg.paths.sections.glob("*.txt")} == sections
    n = len(client.urls)
    assert t1_download.run_download(cfg)["ticker"].tolist() == ["BBB"]  # manifest rebuilds from the header
    assert not any("Archives" in x for x in client.urls[n:])            # and nothing is downloaded again
    assert run_tidy(cfg)["freed"] == 0


def test_tidy_refuses_the_pilot():
    from pilot.tidy import run_tidy
    with pytest.raises(SystemExit, match="full sample"):
        run_tidy(load_config(PROJECT_ROOT / "config.yaml", root=PROJECT_ROOT))


def test_trading_symbols_from_the_cover_page():
    from pilot.t2_clean import trading_symbols
    raw = '<ix:nonNumeric name="dei:TradingSymbol" id="a"><span>BRK.A</span></ix:nonNumeric><p>x</p>'
    assert trading_symbols(raw) == ["BRKA"] and trading_symbols("<p>none</p>") == []


def test_clean_stops_before_touching_sections_when_downloads_are_gone(tmp_path):
    from pilot.cli import CheckFailed
    from pilot.t2_clean import run_clean

    (tmp_path / "config.yaml").write_text((PROJECT_ROOT / "config.yaml").read_text())
    cfg = load_config(root=tmp_path)
    cfg.paths.sections.mkdir(parents=True)
    keep = cfg.paths.sections / "0000050863_2020_mdna.txt"
    keep.write_text("saved")
    pd.DataFrame([{"ticker": "INTC", "cik": "0000050863", "accession": "A", "form": "10-K", "period_of_report": "2020-12-31",
                   "filing_date": "2021-01-22", "fy": 2020, "path": "data/raw/gone.txt"}]).to_csv(cfg.paths.manifest, index=False)
    with pytest.raises(CheckFailed, match="missing"):
        run_clean(cfg, workers=1)
    assert keep.read_text() == "saved"


# ------------------------------------------------------------------- loose section rules


def test_loose_headings():
    from pilot.t2_sections import _loosen
    assert _loosen("Item 1(a). Risk factors.".lower()) == "item 1a. risk factors"
    assert _loosen("item 7: management's discussion and analysis (continued) 41") == "item 7. management's discussion and analysis"
    assert _loosen("items 7 and 7a. management's discussion").startswith("item 7. and 7a. management's")
    assert _loosen("item 1 business") == "item 1. business"  # the b is not an item letter
    assert _loosen("item 7.") == "item 7."


def test_loose_rules_skip_cross_references():
    from pilot.t2_sections import find_section_loose
    prose = "\n".join(["the company faces many risks in its markets and discusses them here."] * 100)
    text = "\n".join(["item 1a. risk factors - regulation for additional information", prose, prose, "item 1a | risk factors",
                      prose, "item 1b | unresolved staff comments"])
    got, info = find_section_loose(text, "risk_factors")
    assert got.startswith("item 1a | risk factors") and info["n_words"] < 1400


def test_loose_rules_only_run_when_strict_ones_fail_and_are_fast_on_dot_rows():
    import time

    from pilot.t2_sections import extract_sections
    prose = "\n".join(["the company faces many risks in its markets and discusses them here."] * 100)
    text = "\n".join(["item 1(a). risk factors.", prose, "item 1(b). unresolved staff comments", "x " + "." * 5000 + " x",
                      "item 7: management's", "discussion and analysis of financial condition", prose, "item 8: financial statements"])
    t0 = time.monotonic()
    found = extract_sections(text, None, ["risk_factors", "mdna"])
    assert time.monotonic() - t0 < 1
    assert found["risk_factors"][1]["source"] == found["mdna"][1]["source"] == "10-K (loose)"
    assert "unresolved" not in found["risk_factors"][0] and "financial statements" not in found["mdna"][0]


# ------------------------------------------------------------------- published results


@pytest.mark.skipif(not (PROJECT_ROOT / "app_data" / "full_results.json").exists(), reason="full sample not run")
def test_published_full_results_agree_and_hold_no_firm_level_returns():
    res = json.loads((PROJECT_ROOT / "app_data" / "full_results.json").read_text())
    head, test = res["robustness"][0], res["by_basis"][res.get("headline_basis", "bin_relative")]["test"]
    assert head["diff"] == pytest.approx(test["diff"]) and head["p"] == pytest.approx(test["p"])
    assert test["diff"] == pytest.approx(np.mean([y["diff"] for y in test["yearly"]]))
    for view in res["by_basis"].values():  # the chart's dots subtract to the test's number
        dots = {b["bin"]: b["mean"] for b in view["by_bin_yearly"]}
        assert dots[5] - dots[1] == pytest.approx(view["test"]["diff"])
    assert min(b["n"] for b in res["baskets"]) >= 10
    bins = pd.read_csv(PROJECT_ROOT / "app_data" / "full_bins.csv")
    assert not bins.duplicated(["ticker", "fy"]).any() and bins["name"].notna().all()
    assert not [c for c in bins.columns if "return" in c or "perm" in c or "price" in c]


COHORT = PROJECT_ROOT / "app_data" / "cohort2015"  # what the dashboard shows


@pytest.mark.skipif(not (COHORT / "full_results.json").exists(), reason="cohort not published")
def test_dashboard_cohort_tab_shows_the_published_numbers():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60).run()
    assert not at.exception, at.exception
    res = json.loads((COHORT / "full_results.json").read_text())
    shown = {m.label: m.value for m in at.metric}
    assert shown["Fixed cohort: 10-Ks ranked"] == f"{res['full_windows']:,}"
    assert shown["p-value, fixed cohort"] == f"{res['by_basis']['bin_raw']['test']['p']:.2f}"


@pytest.mark.skipif(not (COHORT / "filing_returns.csv").exists(), reason="cohort not published")
def test_explore_shows_cohort_firm_returns_on_the_hosted_site(tmp_path, monkeypatch):
    """The hosted site has config.yaml and app_data/ only; every cohort firm still shows its returns."""
    import shutil
    from streamlit.testing.v1 import AppTest
    shutil.copy(PROJECT_ROOT / "config.yaml", tmp_path / "config.yaml")
    shutil.copytree(PROJECT_ROOT / "app_data", tmp_path / "app_data")
    monkeypatch.setenv("PILOT_ROOT", str(tmp_path))
    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60).run()
    assert len(at.selectbox[0].options) > 450
    for ticker in ("ANSS", "PFE"):  # a cohort firm and a pilot firm
        at.selectbox[0].set_value(ticker).run()
        assert not at.exception, at.exception
        assert "Beat the S&P 500" in [m.label for m in at.metric]
        assert [c for d in at.dataframe for c in d.value.columns if c == "vs S&P 500 (pp)"]


@pytest.mark.skipif(not (COHORT / "filing_returns.csv").exists(), reason="cohort not published")
def test_published_cohort_returns_are_results_not_price_series():
    r = pd.read_csv(COHORT / "filing_returns.csv")
    assert not r.duplicated(["ticker", "fy"]).any()
    assert not [c for c in r.columns if "perm" in c or "price" in c or c in ("ret", "ret_adj", "prc")]
    assert (r["excess_return_pct"] - (r["firm_return_pct"] - r["spy_return_pct"])).abs().max() < 0.02

@pytest.mark.skipif(not (COHORT / "full_results.json").exists(), reason="cohort not published")
def test_dashboard_conclusion_uses_the_published_numbers():
    """The conclusion's numbers come from full_results.json, so the text can't drift from the data."""
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60).run()
    assert not at.exception, at.exception
    res = json.loads((COHORT / "full_results.json").read_text())
    t = res["by_basis"]["bin_raw"]["test"]
    text = next(m.value for m in at.markdown if m.value.startswith("#### Conclusion"))
    assert f"{abs(t['diff']):.1f} pp a year" in text and f"p = {t['p']:.2f};" in text
    assert not [w for w in at.warning if "Conclusion" in w.value]  # plain text, not a yellow box
    assert "The paper's long-short" in [m.label for m in at.metric]
