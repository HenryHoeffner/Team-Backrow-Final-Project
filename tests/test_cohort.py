from pathlib import Path

import pandas as pd
import pytest

from pilot.config import PROJECT_ROOT, load_config
from pilot.universe import _proxy_module, build_universe


def _stocks():
    """Five companies at four December month-ends; market caps chosen so the top 2 change."""
    caps = {  # permco: caps at Dec 2013, 2014, 2015, 2016 (None = not trading)
        1: [900, 900, 900, 900],     # always the biggest
        2: [100, 500, 50, None],     # in the top 2 at Dec 2014, then shrinks and delists in 2016
        3: [800, 10, 10, 10],        # top 2 only before the cohort date
        4: [5, 5, 2000, 2000],       # a later giant: not in the cohort
        5: [1, 1, 1, 1],
    }
    rows = []
    for permco, vals in caps.items():
        for year, cap in zip((2013, 2014, 2015, 2016), vals):
            if cap is not None:
                rows.append({"permno": permco * 10, "permco": permco, "date": pd.Timestamp(f"{year}-12-31"),
                             "mktcap": float(cap), "ticker": f"T{permco}", "comnam": f"CO {permco}",
                             "exchcd": 1, "siccd": 3000})
    return pd.DataFrame(rows)


def _proxy():
    return _proxy_module(load_config(PROJECT_ROOT / "config.yaml"))


def test_cohort_keeps_the_start_firms_and_ignores_later_entrants():
    u = build_universe(_stocks(), [2014, 2015, 2016, 2017], 2, _proxy(), cohort_year=2015)
    members = u.groupby("filing_year")["permco"].apply(lambda s: sorted(s)).to_dict()
    assert members == {2014: [1, 2], 2015: [1, 2], 2016: [1, 2], 2017: [1]}  # 2 is kept after shrinking, until it leaves


def test_without_a_cohort_the_top_n_is_picked_each_year():
    u = build_universe(_stocks(), [2014, 2015, 2016, 2017], 2, _proxy())
    members = u.groupby("filing_year")["permco"].apply(lambda s: sorted(s)).to_dict()
    assert members == {2014: [1, 3], 2015: [1, 2], 2016: [1, 4], 2017: [1, 4]}


def test_cohort_config_is_read_and_checked(tmp_path):
    text = (PROJECT_ROOT / "config_cohort2015.yaml").read_text()
    (tmp_path / "c.yaml").write_text(text)
    cfg = load_config(tmp_path / "c.yaml", root=tmp_path)
    assert cfg.universe_cohort_year == 2015 and cfg.relative_min_history == 1
    assert cfg.paths.cik_link == tmp_path / "data" / "cohort2015" / "cik_link.csv"
    assert cfg.publish_dir == "app_data/cohort2015"
    (tmp_path / "bad.yaml").write_text(text.replace("cohort_year: 2015", "cohort_year: 2030"))
    with pytest.raises(ValueError, match="cohort_year"):
        load_config(tmp_path / "bad.yaml", root=tmp_path)


def test_the_published_full_sample_keeps_its_files():
    cfg = load_config(PROJECT_ROOT / "config_full.yaml")
    assert cfg.universe_cohort_year is None and cfg.publish_dir == "app_data"
    assert cfg.paths.cik_link == Path(PROJECT_ROOT) / "data" / "cik_link.csv"
