from collections import Counter

import pytest

from pilot.config import load_config
from pilot.lm import find_dictionary, lm_columns, lm_features, load_dictionary

HEADER = ("Word,Seq_num,Word Count,Word Proportion,Average Proportion,Std Dev,Doc Count,Negative,Positive,"
          "Uncertainty,Litigious,Strong_Modal,Weak_Modal,Constraining,Complexity,Syllables,Source\n")


def _dictionary(tmp_path, name="Loughran-McDonald_MasterDictionary_1993-2025.csv"):
    rows = [  # word, negative, positive, uncertainty, litigious
        ("LOSS", 2009, 0, 0, 0), ("GAIN", 0, 2009, 0, 0), ("MAY", 0, 0, 2009, 0), ("LAWSUIT", 0, 0, 0, 2009),
        ("DECLINE", -2014, 0, 0, 0),  # removed from the negative list in 2014
        ("NA", 0, 0, 0, 0), ("THE", 0, 0, 0, 0)]
    body = "".join(f"{w},{i},1,0,0,0,1,{n},{p},{u},{lit},0,0,0,0,1,12of12inf\n"
                   for i, (w, n, p, u, lit) in enumerate(rows, 1))
    path = tmp_path / name
    path.write_text(HEADER + body)
    return path


def test_dictionary_loads_lowercase_words_and_drops_removed_ones(tmp_path):
    d = load_dictionary(_dictionary(tmp_path))
    assert {"loss", "na", "the", "decline"} <= d.words  # "NA" is a word, not a missing value
    assert d.categories["negative"] == {"loss"}  # DECLINE's negative year means it was removed
    assert d.categories["litigious"] == {"lawsuit"} and d.categories["uncertainty"] == {"may"}


def test_a_failed_download_page_is_refused(tmp_path):
    p = tmp_path / "Loughran-McDonald_MasterDictionary_1993-2025.csv"
    p.write_text("<!DOCTYPE html><html><head><title>Google Drive - Quota exceeded</title>")
    with pytest.raises(ValueError, match="web page"):
        load_dictionary(p)


def test_missing_columns_are_named(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("Word,Negative\nLOSS,2009\n")
    with pytest.raises(ValueError, match="positive"):
        load_dictionary(p)


def test_features_on_a_known_pair(tmp_path):
    d = load_dictionary(_dictionary(tmp_path))
    cur = Counter(loss=2, the=6, acme=2)    # 10 words; "acme" isn't in the dictionary
    prev = Counter(loss=1, the=8, gain=1)   # 10 words
    f = lm_features(cur, prev, d)
    assert set(f) == set(lm_columns())
    assert f["lm_negative_pct"] == pytest.approx(20.0) and f["d_lm_negative"] == pytest.approx(10.0)
    assert f["lm_positive_pct"] == pytest.approx(0.0) and f["d_lm_positive"] == pytest.approx(-10.0)
    assert f["lm_coverage_pct"] == pytest.approx(80.0)
    # added words: loss +1 and acme +2, so a third of the new words are negative
    assert f["lm_negative_added_pct"] == pytest.approx(100 / 3)
    assert f["lm_cosine_sim"] == pytest.approx((2 * 1 + 6 * 8) / ((4 + 36) ** 0.5 * (1 + 64 + 1) ** 0.5))


def test_nothing_added_leaves_the_added_shares_blank(tmp_path):
    d = load_dictionary(_dictionary(tmp_path))
    f = lm_features(Counter(the=3), Counter(the=5, loss=1), d)
    assert f["lm_negative_added_pct"] != f["lm_negative_added_pct"]  # NaN


def test_the_newest_dictionary_is_used(tmp_path):
    (tmp_path / "data" / "lm").mkdir(parents=True)
    _dictionary(tmp_path / "data" / "lm", "Loughran-McDonald_MasterDictionary_1993-2023.csv")
    newest = _dictionary(tmp_path / "data" / "lm")
    (tmp_path / "config.yaml").write_text((load_config.__globals__["PROJECT_ROOT"] / "config.yaml").read_text())
    assert find_dictionary(load_config(root=tmp_path)) == newest


def test_config_accepts_lm_cosine(tmp_path):
    text = (load_config.__globals__["PROJECT_ROOT"] / "config.yaml").read_text().replace(
        "bin_measure: cosine", "bin_measure: lm_cosine")
    (tmp_path / "config.yaml").write_text(text)
    assert load_config(root=tmp_path).bin_measure == "lm_cosine"
