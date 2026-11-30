"""T2: pull the 10-K document out of each submission and reduce it to clean prose."""
from __future__ import annotations

import hashlib
import inspect
import json
import logging
import os
import random
import re
import unicodedata
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup, Comment, XMLParsedAsHTMLWarning

from pilot.config import Config, write_report
from pilot.tidy import is_stub
from pilot.t2_sections import SECTION_NAMES, extract_sections, section_path

log = logging.getLogger("pilot.t2_clean")
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

MAX_FIRMS_PRINTED = 40
NUMERIC_TABLE_SHARE = 0.15  # Loughran-McDonald / Lazy Prices rule

_DOC_RE = re.compile(r"<DOCUMENT>(.*?)</DOCUMENT>", re.S | re.I)
_TYPE_RE = re.compile(r"<TYPE>\s*([^\s<]+)", re.I)
_TEXT_RE = re.compile(r"<TEXT>(.*)</TEXT>", re.S | re.I)
_IX_HEADER_RE = re.compile(r"<ix:header\b.*?</ix:header>", re.S | re.I)
_HIDDEN_STYLE_RE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.I)
_WORD_RE = re.compile(r"[a-z]+(?:'[a-z]+)?")

_BLOCK_TAGS = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6",
               "table", "ul", "ol", "section", "article", "hr", "center", "blockquote"}
_CELL_TAGS = {"td", "th"}
_QUOTES = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"',
                         "–": "-", "—": "-", " ": " "})


class NoMainDocument(ValueError):
    pass


def extract_main_document(submission: str, form: str = "10-K") -> str:
    """Return the <TEXT> of the <DOCUMENT> whose <TYPE> is `form` (not exhibits/graphics)."""
    for m in _DOC_RE.finditer(submission):
        body = m.group(1)
        t = _TYPE_RE.search(body[:500])
        if t and t.group(1).strip().upper() == form.upper():
            txt = _TEXT_RE.search(body)
            return txt.group(1) if txt else body
    raise NoMainDocument(f"no <DOCUMENT> of type {form}")


def numeric_share(text: str) -> float:
    digits = sum(c.isdigit() for c in text)
    letters = sum(c.isalpha() for c in text)
    total = digits + letters
    return digits / total if total else 0.0


def html_to_text(html: str) -> tuple[str, dict]:
    """Strip hidden XBRL, hidden elements and numeric tables; return lowercase prose."""
    stats = {"tables_total": 0, "tables_removed": 0, "hidden_removed": 0}
    html = _IX_HEADER_RE.sub(" ", html)
    soup = BeautifulSoup(html, "lxml")

    for tag in soup.find_all(["script", "style", "head", "title"]):
        tag.decompose()
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for tag in soup.find_all("ix:header"):  # any the regex missed
        tag.decompose()
    for tag in soup.find_all(style=_HIDDEN_STYLE_RE):
        if not tag.decomposed:
            stats["hidden_removed"] += 1
            tag.decompose()
    for tag in soup.find_all(hidden=True):
        if not tag.decomposed:
            stats["hidden_removed"] += 1
            tag.decompose()

    tables = soup.find_all("table")
    stats["tables_total"] = len(tables)
    for tbl in tables:
        if tbl.decomposed:
            continue
        if numeric_share(tbl.get_text(" ")) > NUMERIC_TABLE_SHARE:
            stats["tables_removed"] += 1
            tbl.decompose()

    for tag in soup.find_all(True):
        if tag.name in _BLOCK_TAGS:
            tag.insert_before("\n")
            tag.append("\n")
        elif tag.name in _CELL_TAGS:
            tag.append(" ")
    return normalize_text(soup.get_text("")), stats


def plain_text_to_text(text: str) -> str:
    """Fallback for old plain-text submissions: drop lines that are mostly numbers."""
    keep = [ln for ln in text.splitlines() if numeric_share(ln) <= NUMERIC_TABLE_SHARE]
    return normalize_text("\n".join(keep))


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_QUOTES).lower()
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    lines = (ln.strip() for ln in text.split("\n"))
    return "\n".join(ln for ln in lines if ln) + "\n"


def tokenize(text: str) -> list[str]:
    return _WORD_RE.findall(text)


def _clean_document(doc: str) -> tuple[str, dict]:
    if re.search(r"<html|<body|<div|<p[ >]", doc[:5000], re.I):
        return html_to_text(doc)
    return plain_text_to_text(doc), {"tables_total": 0, "tables_removed": 0, "hidden_removed": 0}


def clean_submission(raw: str) -> tuple[str, dict]:
    return _clean_document(extract_main_document(raw, "10-K"))


def clean_exhibit13(raw: str) -> str | None:
    """Clean text of the EX-13 annual report, if the submission has one. Some filers
    incorporate MD&A into the 10-K by reference from it."""
    try:
        doc = extract_main_document(raw, "EX-13")
    except NoMainDocument:
        return None
    return _clean_document(doc)[0]


# --------------------------------------------------------------------------- main step


def clean_key() -> str:
    """Changes whenever the cleaning code changes, so cached clean text is never stale. Finding the
    sections is fast and always reruns, so editing t2_sections.py does not re-clean anything."""
    fns = (extract_main_document, numeric_share, html_to_text, plain_text_to_text, normalize_text, _clean_document)
    parts = [inspect.getsource(f) for f in fns] + [
        str(NUMERIC_TABLE_SHARE), _SYMBOL_RE.pattern, _DOC_RE.pattern, _TYPE_RE.pattern, _TEXT_RE.pattern, _IX_HEADER_RE.pattern,
        _HIDDEN_STYLE_RE.pattern, str(sorted(_BLOCK_TAGS)), str(sorted(_CELL_TAGS)), str(sorted(_QUOTES.items()))]
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]


_LEFTOVER_RE = re.compile(r"<[a-z/!][^>]{0,40}>|&[a-z]+;|&#\d+;|ix:|xbrli|us-gaap:")


_SYMBOL_RE = re.compile(r"<ix:nonNumeric\b[^>]*dei:TradingSymbol[^>]*>(.*?)</ix:nonNumeric>", re.S | re.I)


def trading_symbols(raw: str) -> list[str]:
    """Trading symbols tagged on the cover page (10-Ks from about 2019), to check the CIK links."""
    found = (re.sub(r"<[^>]+>|&[#\w]+;", " ", m) for m in _SYMBOL_RE.findall(raw[:3_000_000]))
    return sorted({re.sub(r"[^A-Z]", "", f.upper()) for f in found} - {""})


def clean_one(raw_path: Path, out: Path, accession: str, sections: list[str], key: str) -> dict:
    """Clean one filing (or reuse its cached text) and find its sections. Never raises: a bad filing
    comes back as {"error": ...} so it can't stop a run of thousands. Runs in a worker process."""
    meta_path = out.with_suffix(".meta.json")
    ex_path = out.with_name(out.stem + "_ex13.txt")
    try:
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        cached = meta.get("key") == key and meta.get("accession") == accession and out.exists()
        if cached and meta["has_exhibit"] and not ex_path.exists():
            cached = False
        if cached:
            text = out.read_text(encoding="utf-8")
            exhibit = ex_path.read_text(encoding="utf-8") if meta["has_exhibit"] else None
        else:
            raw = raw_path.read_text(encoding="utf-8", errors="replace")
            text, stats = clean_submission(raw)
            exhibit = clean_exhibit13(raw)
            out.write_text(text, encoding="utf-8")
            if exhibit is not None:
                ex_path.write_text(exhibit, encoding="utf-8")
            hits = _LEFTOVER_RE.findall(text)
            meta = {"key": key, "accession": accession, "has_exhibit": exhibit is not None, "stats": stats,
                    "symbols": trading_symbols(raw), "n_words": len(tokenize(text)), "n_leftovers": len(hits), "leftovers": hits[:5]}
            meta_path.write_text(json.dumps(meta))  # last, so a killed run leaves no half-made cache entry
        found = extract_sections(text, exhibit, sections)
        return {"meta": meta, "cached": cached, "found": found,
                "section_words": {s: len(tokenize(t)) for s, (t, _) in found.items()}}
    except NoMainDocument as e:
        return {"gap": str(e)}
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


def _clean_all(jobs: list[tuple], workers: int):
    """clean_one for every job, in order."""
    if workers <= 1 or len(jobs) < 2:
        yield from (clean_one(*j) for j in jobs)
        return
    with ProcessPoolExecutor(workers) as pool:
        yield from pool.map(clean_one, *zip(*jobs), chunksize=2)


def run_clean(cfg: Config, workers: int | None = None) -> pd.DataFrame:
    from pilot.cli import CheckFailed
    from pilot.t1_download import load_manifest

    p = cfg.paths
    p.clean.mkdir(parents=True, exist_ok=True)
    p.sections.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest(cfg)
    absent = [f"{r.ticker} FY{r.fy}" for r in manifest.itertuples() if not (p.root / r.path).exists()]
    if absent:  # stop before touching the sections saved from them
        raise CheckFailed(f"{len(absent)} downloaded filings are missing (deleted to save space?): {absent[:5]}. "
                          "Run `download` first, or start from the saved scores with `bins`")
    # After `tidy` the full text is gone. Stop before touching the sections, which would be lost too.
    if cfg.point_in_time:
        gone = [f"{r.ticker} FY{r.fy}" for r in manifest.itertuples()
                if is_stub(p.root / r.path) and not (p.clean / f"{r.cik}_{r.fy}.txt").exists()]
        if gone:
            raise CheckFailed(f"{len(gone)} filings were reduced to their sections by `tidy`, so they can't be cleaned "
                              f"again. The saved sections are untouched: run `score` onward. To re-clean, delete "
                              f"{p.raw.relative_to(p.root)} and download again")
    rows, gaps, sec_rows, leftovers, errors, n_cached = [], [], [], [], [], 0
    key = clean_key()
    jobs = [(p.root / r.path, p.clean / f"{r.cik}_{r.fy}.txt", r.accession, cfg.sections, key)
            for r in manifest.itertuples()]
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    for i, (r, job, res) in enumerate(zip(manifest.itertuples(), jobs, _clean_all(jobs, workers)), 1):
        out = job[1]
        if "found" not in res:
            msg = res.get("gap") or res["error"]
            gaps.append(f"{r.ticker} FY{r.fy}: {msg}")
            if "error" in res:
                errors.append(f"{r.ticker} FY{r.fy}: {msg}")
            for sec in cfg.sections:  # a section left by an earlier run must not be scored
                section_path(cfg, r.cik, r.fy, sec).unlink(missing_ok=True)
            continue
        meta = res["meta"]
        n_cached += res["cached"]
        for sec, (sec_text, info) in res["found"].items():
            sp = section_path(cfg, r.cik, r.fy, sec)
            if sec_text:
                sp.write_text(sec_text, encoding="utf-8")
            else:
                sp.unlink(missing_ok=True)
                gaps.append(f"{r.ticker} FY{r.fy}: {SECTION_NAMES[sec]} not found "
                            f"(longest candidate {info['n_words']} words); filing not scored")
            sec_rows.append({"ticker": r.ticker, "fy": r.fy, "section": sec,
                             "n_words": res["section_words"][sec], "source": info["source"],
                             "heading": info["heading"], "lines": f"{info['start_line']}-{info['end_line']}"})
        if meta["n_leftovers"] > 20:
            leftovers.append((r.ticker, r.fy, meta["n_leftovers"], meta["leftovers"]))
        rows.append({"ticker": r.ticker, "cik": r.cik, "fy": r.fy, "n_words": meta["n_words"],
                     "path": str(out.relative_to(p.root)), **meta["stats"]})
        log.info("[%d/%d] %s FY%d: %d words (%d/%d tables removed as numeric)%s", i, len(jobs), r.ticker, r.fy,
                 meta["n_words"], meta["stats"]["tables_removed"], meta["stats"]["tables_total"],
                 " (cached)" if res["cached"] else "")
    if not rows:
        raise CheckFailed("no filing could be cleaned")

    wc = pd.DataFrame(rows)
    wc.to_csv(p.clean / "word_counts.csv", index=False)
    secs = pd.DataFrame(sec_rows)
    secs.to_csv(p.sections / "section_word_counts.csv", index=False)
    smed = secs.groupby(["ticker", "section"])["n_words"].transform("median")
    secs["ratio_to_median"] = (secs["n_words"] / smed).round(3)
    sec_outliers = secs[(secs["n_words"] > 0) & ((secs["ratio_to_median"] > 3) | (secs["ratio_to_median"] < 1 / 3))]

    # ---- check
    med = wc.groupby("ticker")["n_words"].transform("median")
    wc["ratio_to_median"] = (wc["n_words"] / med).round(3)
    flagged = wc[(wc["ratio_to_median"] > 3) | (wc["ratio_to_median"] < 1 / 3)]
    sample = random.Random(0).sample(list(wc.itertuples()), k=min(3, len(wc)))
    report = {
        "files": len(wc), "manifest_rows": len(manifest), "gaps": gaps,
        "word_counts": wc[["ticker", "fy", "n_words", "ratio_to_median"]].to_dict("records"),
        "size_outliers": flagged[["ticker", "fy", "n_words", "ratio_to_median"]].to_dict("records"),
        "markup_leftovers": leftovers, "spot_check": [s.path for s in sample],
        "sections": cfg.sections,
        "section_word_counts": secs[["ticker", "fy", "section", "n_words", "source"]].to_dict("records"),
        "section_outliers": sec_outliers[["ticker", "fy", "section", "n_words", "ratio_to_median"]].to_dict("records"),
        "sections_from_exhibit": secs[secs["source"].str.startswith("EX-13")][["ticker", "fy", "section"]].to_dict("records"),
    }
    wide = len(cfg.firms) <= MAX_FIRMS_PRINTED  # firm-by-year tables are unreadable for hundreds of firms
    if cfg.point_in_time:
        ok = secs.assign(found=secs["n_words"] > 0)
        report["section_found_rate"] = ok.groupby("section")["found"].mean().round(4).to_dict()
        report["all_sections_found_rate"] = round(float(ok.groupby(["ticker", "fy"])["found"].all().mean()), 4)
        report["all_sections_found_rate_by_fy"] = {
            int(k): round(float(v), 4) for k, v in
            ok.groupby(["ticker", "fy"])["found"].all().groupby("fy").mean().items()}
        never = ok.groupby(["ticker", "section"])["found"].any()
        report["firms_section_never_found"] = [list(k) for k, v in never.items() if not v]
        report["clean_errors"] = errors
        report["sections_by_rule"] = ok[ok["found"]].groupby("source").size().to_dict()
    write_report(cfg, "clean", report)
    print(f"\n[T2 check] clean files: {len(wc)} / {len(manifest)} manifest rows")
    print(f"[T2 check] reused from an earlier run: {n_cached}; failed: {errors or 'none'}")
    if cfg.point_in_time:
        print(f"[T2 check] share of filings with every section found: {report['all_sections_found_rate']:.1%}; "
              f"by section: {report['section_found_rate']}; by fiscal year: {report['all_sections_found_rate_by_fy']}")
        print(f"[T2 check] firms where a section is never found: {len(report['firms_section_never_found'])} "
              "(list in the clean report; their layouts need heading rules)")
    if wide:
        print(wc.pivot(index="ticker", columns="fy", values="n_words").to_string())
    print(f"[T2 check] size outliers (>3x or <1/3 of firm median): "
          f"{report['size_outliers'] or 'none'}")
    print(f"[T2 check] files with leftover markup: {leftovers or 'none'}")
    for sec in cfg.sections if wide else []:
        print(f"\n[T2 check] {SECTION_NAMES[sec]} words (0 = not found):")
        print(secs[secs.section == sec].pivot(index="ticker", columns="fy", values="n_words").to_string())
    ex = report["sections_from_exhibit"]
    print(f"[T2 check] sections taken from an EX-13 exhibit: "
          f"{[(x['ticker'], x['fy'], x['section']) for x in ex] or 'none'}")
    print(f"[T2 check] section size outliers (>3x or <1/3 of firm median): "
          f"{report['section_outliers'] or 'none'}")
    print(f"[T2 check] gaps: {(gaps or 'none') if wide else len(gaps)}")
    for s in sample:
        body = (p.root / s.path).read_text(encoding="utf-8")
        mid = len(body) // 2
        print(f"\n--- spot check {s.ticker} FY{s.fy} ({s.path}) ---\n{body[mid:mid + 600]}")
    if len(wc) < len(manifest) - len(gaps):
        raise CheckFailed("some filings have no clean file")
    if errors and not cfg.point_in_time:
        raise CheckFailed(f"filings that could not be cleaned: {errors}")
    if leftovers and not cfg.point_in_time:
        raise CheckFailed(f"markup left in clean text: {leftovers}")
    return wc
