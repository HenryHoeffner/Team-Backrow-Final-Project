"""Loughran-McDonald (LM) Master Dictionary: what kind of words a 10-K added, not just how much it changed.

Loughran and McDonald (2011, Journal of Finance) built word lists for financial text: negative,
positive, uncertainty, litigious and others. Their Master Dictionary (Notre Dame SRAF,
https://sraf.nd.edu/loughranmcdonald-master-dictionary/) is free for academic research and needs a
license for commercial use. It isn't redistributed here: `make lm-dictionary` downloads it into
data/lm/, which git ignores, and only scores computed from it are committed.

Each sentiment column holds the year a word was added to that list, and a negative year means it was
later removed, so a word belongs to a category when its value is positive.

Measures, for the scored sections together (Item 1A + Item 7), each filing against the firm's prior one:
  lm_cosine_sim       cosine of word counts using only dictionary words (drops names and numbers)
  lm_coverage_pct     share of all words that are in the dictionary (a diagnostic)
  lm_<cat>_pct        share of all words in the category, in percent
  d_lm_<cat>          change in that share from the prior year, in percentage points
  lm_<cat>_added_pct  of the words this year's filing has more of than last year's, the share in the
                      category (in percent): what the new text is made of
"""
from __future__ import annotations

import logging
import math
import sys
import urllib.request
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from pilot.config import Config, load_config

log = logging.getLogger("pilot.lm")

CATEGORIES = ("negative", "positive", "uncertainty", "litigious")
ADDED = ("negative", "uncertainty", "litigious")
PATTERN = "Loughran-McDonald_MasterDictionary_*.csv"
# The SRAF page links the CSV on Google Drive (Master Dictionary 1993-2025, updated March 2026).
SOURCE_PAGE = "https://sraf.nd.edu/loughranmcdonald-master-dictionary/"
DRIVE_ID = "1iq2RUf8qGFEAk1g8wQntP3habOnR3fXF"
FILENAME = "Loughran-McDonald_MasterDictionary_1993-2025.csv"


def lm_columns() -> list[str]:
    """The columns T3 adds to similarity.parquet when the dictionary is present."""
    return (["lm_cosine_sim", "lm_coverage_pct"] + [f"lm_{c}_pct" for c in CATEGORIES]
            + [f"d_lm_{c}" for c in CATEGORIES] + [f"lm_{c}_added_pct" for c in ADDED])


@dataclass(frozen=True)
class LMDictionary:
    words: frozenset[str]
    categories: dict[str, frozenset[str]]
    source: str

    def tags(self) -> dict[str, tuple[str, ...]]:
        """word -> the categories it belongs to (only words in at least one)."""
        out: dict[str, list[str]] = {}
        for cat, ws in self.categories.items():
            for w in ws:
                out.setdefault(w, []).append(cat)
        return {w: tuple(c) for w, c in out.items()}


def find_dictionary(cfg: Config) -> Path | None:
    """The newest Master Dictionary CSV in data/lm/, or None."""
    found = sorted((cfg.paths.shared / "lm").glob(PATTERN))
    return found[-1] if found else None


def load_dictionary(path: Path) -> LMDictionary:
    """Read the Master Dictionary CSV. Words are lowercased to match pilot.t2_clean.tokenize()."""
    head = path.read_bytes()[:200].lstrip().lower()
    if head.startswith(b"<!doctype html") or head.startswith(b"<html"):
        raise ValueError(f"{path.name} is a web page, not the dictionary (a failed download?); see `make lm-dictionary`")
    # keep_default_na=False: words such as NA and NULL are words, not missing values
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    raw.columns = [c.strip().lower().replace(" ", "_") for c in raw.columns]
    missing = {"word", *CATEGORIES} - set(raw.columns)
    if missing:
        raise ValueError(f"{path.name} has no column(s) {sorted(missing)}; columns are {list(raw.columns)}")
    words = raw["word"].str.strip().str.lower()
    cats = {}
    for c in CATEGORIES:
        year = pd.to_numeric(raw[c], errors="coerce").fillna(0)
        cats[c] = frozenset(words[year > 0])  # added in that year; a negative year means removed since
    return LMDictionary(frozenset(words[words != ""]), cats, path.name)


def _cosine(a: dict, b: dict) -> float:
    if not a or not b:
        return 0.0
    dot = math.fsum(v * b[w] for w, v in a.items() if w in b)
    na = math.sqrt(math.fsum(v * v for v in a.values()))
    nb = math.sqrt(math.fsum(v * v for v in b.values()))
    return min(1.0, max(0.0, dot / (na * nb)))


def lm_features(cur: Counter, prev: Counter, d: LMDictionary, tags: dict[str, tuple[str, ...]] | None = None) -> dict:
    """The LM measures for one filing (cur) against the firm's prior one (prev). Shares use all words
    as the denominator, as Loughran and McDonald do."""
    tags = d.tags() if tags is None else tags
    cur_d = {w: n for w, n in cur.items() if w in d.words}
    prev_d = {w: n for w, n in prev.items() if w in d.words}
    n_cur, n_prev = sum(cur.values()), sum(prev.values())
    out = {"lm_cosine_sim": _cosine(cur_d, prev_d),
           "lm_coverage_pct": 100 * sum(cur_d.values()) / n_cur if n_cur else math.nan}

    def shares(counts: Counter, total: int) -> dict[str, float]:
        s = dict.fromkeys(CATEGORIES, 0)
        for w, n in counts.items():
            for c in tags.get(w, ()):
                s[c] += n
        return {c: 100 * v / total if total else math.nan for c, v in s.items()}

    now, before = shares(cur, n_cur), shares(prev, n_prev)
    added = Counter({w: n - prev.get(w, 0) for w, n in cur.items() if n > prev.get(w, 0)})
    in_added, n_added = shares(added, sum(added.values())), sum(added.values())
    for c in CATEGORIES:
        out[f"lm_{c}_pct"] = now[c]
        out[f"d_lm_{c}"] = now[c] - before[c]
    for c in ADDED:
        out[f"lm_{c}_added_pct"] = in_added[c] if n_added else math.nan
    return out


# --------------------------------------------------------------------------- download

def download(cfg: Config) -> Path:
    """Fetch the Master Dictionary CSV into data/lm/. Google Drive sometimes refuses with a quota page;
    then download it in a browser from SOURCE_PAGE and save it in data/lm/ under its own name."""
    out = cfg.paths.shared / "lm" / FILENAME
    out.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://drive.usercontent.google.com/download?id={DRIVE_ID}&export=download&confirm=t"
    tmp = out.with_suffix(".part")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "lazy-prices-pilot"}), timeout=300) as r:
        tmp.write_bytes(r.read())
    try:
        d = load_dictionary(tmp)
    except ValueError as e:
        tmp.unlink(missing_ok=True)
        raise SystemExit(f"download failed ({e}). Google Drive limits downloads of popular files: open "
                         f"{SOURCE_PAGE} in a browser, download the CSV, and save it as data/lm/{FILENAME}.")
    tmp.replace(out)
    print(f"[lm] saved {out.relative_to(cfg.paths.root)}: {len(d.words):,} words; "
          + ", ".join(f"{c} {len(w):,}" for c, w in d.categories.items()))
    return out


if __name__ == "__main__":
    cfg = load_config(sys.argv[1] if len(sys.argv) > 1 else None)
    existing = find_dictionary(cfg)
    if existing:
        d = load_dictionary(existing)
        print(f"[lm] {existing.name} already in data/lm/: {len(d.words):,} words; "
              + ", ".join(f"{c} {len(w):,}" for c, w in d.categories.items()))
    else:
        download(cfg)
