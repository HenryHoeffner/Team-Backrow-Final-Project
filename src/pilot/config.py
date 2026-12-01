"""Configuration and project paths."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
KNOWN_SECTIONS = ("risk_factors", "mdna")  # Item 1A, Item 7


@dataclass(frozen=True)
class Firm:
    ticker: str
    cik: str
    name: str
    sector: str
    aliases: tuple[str, ...] = ()  # former names that appear in older filing headers
    other_ciks: tuple[str, ...] = ()  # earlier CIKs of the same company (full sample)
    # (filing year, PERMNO) for each year the firm is in the point-in-time universe (full sample).
    # Empty = always a member, price series found by ticker (the 19-firm pilot).
    permno_by_year: tuple[tuple[int, int], ...] = ()

    @property
    def ciks(self) -> tuple[str, ...]:
        return (self.cik, *self.other_ciks)

    def is_member(self, filing_year: int) -> bool:
        return not self.permno_by_year or filing_year in dict(self.permno_by_year)

    def price_series(self, filing_year: int) -> str:
        """Name of the price column for a filing: the year's PERMNO, or the ticker in the pilot."""
        return str(dict(self.permno_by_year)[filing_year]) if self.permno_by_year else self.ticker


@dataclass(frozen=True)
class Paths:
    root: Path
    data_dir: str = "data"        # the full sample uses its own folders so it never
    outputs_dir: str = "outputs"  # overwrites the 19-firm pilot's files
    link_file: str = "data/cik_link.csv"  # PERMNO -> CIK; a run with its own universe can keep its own

    @property
    def data(self) -> Path:
        return self.root / self.data_dir

    @property
    def shared(self) -> Path:
        """Inputs every run uses (CRSP files, the CIK link), wherever its own data goes."""
        return self.root / "data"

    @property
    def universe(self) -> Path:
        return self.data / "universe.csv"

    @property
    def cik_link(self) -> Path:
        """PERMNO -> SEC CIK (git-ignored); see src/pilot/universe.py. `link_file` in the config."""
        return self.root / self.link_file

    @property
    def crsp_delist(self) -> Path:
        """Optional CRSP delisting returns (git-ignored): permno, dlstdt, dlstcd, dlret."""
        return self.shared / "crsp_delist.csv"

    @property
    def raw(self) -> Path:
        return self.data / "raw"

    @property
    def clean(self) -> Path:
        return self.data / "clean"

    @property
    def external(self) -> Path:
        return self.data / "external"

    @property
    def reports(self) -> Path:
        return self.data / "reports"

    @property
    def manifest(self) -> Path:
        return self.data / "filings_manifest.csv"

    @property
    def sections(self) -> Path:
        return self.data / "sections"

    @property
    def similarity(self) -> Path:
        return self.data / "similarity.parquet"

    @property
    def prices(self) -> Path:
        return self.data / "prices_monthly.csv"

    @property
    def crsp_stocks(self) -> Path:
        """CRSP monthly stock file (git-ignored; each teammate supplies their own copy)."""
        return self.shared / "crsp_monthly_nyse_amex_nasdaq_2000plus.parquet"

    @property
    def crsp_market(self) -> Path:
        """CRSP monthly index returns (git-ignored); `sprtrn` is the S&P 500 return."""
        return self.shared / "crsp_monthly_market.csv"

    @property
    def prices_source(self) -> Path:
        """One line: where data/prices_monthly.csv came from."""
        return self.data / "prices_monthly.source.txt"

    @property
    def returns(self) -> Path:
        return self.data / "returns.parquet"

    @property
    def outputs(self) -> Path:
        return self.root / self.outputs_dir

    @property
    def figures(self) -> Path:
        return self.outputs / "figures"

    @property
    def diffs(self) -> Path:
        return self.outputs / "diffs"

    @property
    def coverage(self) -> Path:
        return self.outputs / "coverage.txt"


@dataclass(frozen=True)
class Config:
    firms: list[Firm]
    fiscal_years: list[int]
    bin_measure: str
    return_window_months: int
    benchmark_ticker: str
    sections: list[str] = field(default_factory=lambda: ["risk_factors", "mdna"])
    bin_basis: str = "firm_relative"   # or "raw"
    relative_min_history: int = 2      # earlier scored years needed before a firm-relative score
    bin_cutoffs: str = "within_year"   # or "prior_year": cutoffs from the previous filing year's scores
    universe_years: list[int] = field(default_factory=list)  # filing years; empty = the firms listed in the config
    universe_size: int = 500
    universe_cohort_year: int | None = None  # fixed cohort: the `universe_size` largest before this filing year, followed
    publish_dir: str = "app_data"      # where pilot.full_results writes its committed aggregates
    filed_through: str | None = None   # ignore filings after this date (YYYY-MM-DD)
    unverified_exit_return: float = 0.0  # % return assumed when CRSP stops with no delisting record
    paths: Paths = field(default_factory=lambda: Paths(PROJECT_ROOT))

    @property
    def tickers(self) -> list[str]:
        return [f.ticker for f in self.firms]

    @property
    def point_in_time(self) -> bool:
        """True for the full sample: the firms come from universe.csv, not from the config file."""
        return bool(self.universe_years)

    @property
    def filed_after(self) -> str:
        """First filing date to look for. Pilot firms all have December year ends, so FY N is filed in
        N+1. Full-sample year ends vary: the earliest FY N 10-K (June year end) is filed after July 1."""
        y = self.fiscal_years[0]
        return f"{y}-07-01" if self.point_in_time else f"{y + 1}-01-01"

    def firm_by_cik(self, cik: str) -> Firm | None:
        key = str(cik).lstrip("0")
        for f in self.firms:
            if any(c.lstrip("0") == key for c in f.ciks):
                return f
        return None


def _universe_firms(path: Path) -> list[Firm]:
    """Firms with a CIK from universe.csv; [] until the universe step has been run."""
    if not path.exists():
        return []
    u = pd.read_csv(path, dtype={"cik": str, "other_ciks": str, "ticker": str}, keep_default_na=False)
    firms = []
    for ticker, g in u[u["cik"] != ""].groupby("ticker", sort=True):
        r = g.iloc[0]
        firms.append(Firm(ticker=ticker, cik=r["cik"], name=r["name"], sector=r["sector"],
                          other_ciks=tuple(c for c in r["other_ciks"].split(";") if c),
                          permno_by_year=tuple(sorted((int(y), int(n)) for y, n in
                                                      zip(g["filing_year"], g["permno"])))))
    return firms


def load_config(path: Path | None = None, root: Path | None = None) -> Config:
    root = Path(root or os.environ.get("PILOT_ROOT", PROJECT_ROOT))
    path = Path(path or os.environ.get("PILOT_CONFIG") or root / "config.yaml")
    raw = yaml.safe_load(path.read_text())
    measure = raw.get("bin_measure", "cosine")
    if measure not in {"cosine", "jaccard", "lm_cosine"}:  # lm_cosine needs the LM dictionary (pilot.lm)
        raise ValueError(f"bin_measure must be cosine, jaccard or lm_cosine, got {measure!r}")
    sections = [str(x) for x in raw.get("sections", ["risk_factors", "mdna"])]
    unknown = set(sections) - set(KNOWN_SECTIONS)
    if not sections or unknown:
        raise ValueError(f"sections must be a non-empty list from {KNOWN_SECTIONS}, got {sections!r}")
    basis = str(raw.get("bin_basis", "firm_relative"))
    if basis not in {"firm_relative", "raw"}:
        raise ValueError(f"bin_basis must be firm_relative or raw, got {basis!r}")
    min_hist = int(raw.get("relative_min_history", 2))
    if min_hist < 1:
        raise ValueError("relative_min_history must be at least 1")
    cutoffs = str(raw.get("bin_cutoffs", "within_year"))
    if cutoffs not in {"within_year", "prior_year"}:
        raise ValueError(f"bin_cutoffs must be within_year or prior_year, got {cutoffs!r}")
    uni = raw.get("universe") or {}
    paths = Paths(root, str(raw.get("data_dir", "data")), str(raw.get("outputs_dir", "outputs")),
                  str(raw.get("link_file", "data/cik_link.csv")))
    if uni and paths.data_dir == "data":
        raise ValueError("a full-sample config must set its own data_dir, so it can't overwrite the pilot's files")
    if uni:
        firms = _universe_firms(paths.universe)
    else:
        firms = [Firm(**{k: (tuple(str(a) for a in v) if k == "aliases" else str(v)) for k, v in f.items()})
                 for f in raw["firms"]]
    through = raw.get("filed_through")
    cohort = int(uni["cohort_year"]) if uni and uni.get("cohort_year") else None
    if cohort is not None and cohort not in [int(y) for y in uni.get("filing_years", [])]:
        raise ValueError(f"universe.cohort_year {cohort} must be one of universe.filing_years")
    if uni and not through:
        raise ValueError("a full-sample config must set filed_through")
    return Config(
        bin_cutoffs=cutoffs,
        universe_years=sorted(int(y) for y in uni.get("filing_years", [])),
        universe_size=int(uni.get("size", 500)),
        universe_cohort_year=cohort,
        publish_dir=str(raw.get("publish_dir", "app_data")),
        filed_through=str(through) if through else None,
        unverified_exit_return=float(raw.get("unverified_exit_return", 0.0)),
        bin_basis=basis,
        relative_min_history=min_hist,
        firms=firms,
        fiscal_years=sorted(int(y) for y in raw["fiscal_years"]),
        bin_measure=measure,
        return_window_months=int(raw.get("return_window_months", 12)),
        benchmark_ticker=str(raw.get("benchmark_ticker", "SPY")),
        sections=sections,
        paths=paths,
    )


def write_report(cfg: Config, stage: str, report: dict) -> Path:
    """Save a stage's check results and data gaps for the coverage report."""
    cfg.paths.reports.mkdir(parents=True, exist_ok=True)
    out = cfg.paths.reports / f"{stage}.json"
    out.write_text(json.dumps(report, indent=2, default=str, sort_keys=True))
    return out


def read_report(cfg: Config, stage: str) -> dict | None:
    p = cfg.paths.reports / f"{stage}.json"
    return json.loads(p.read_text()) if p.exists() else None
