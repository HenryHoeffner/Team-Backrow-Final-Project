"""Small SEC EDGAR client for the full sample: rate limit, retries, and a light 10-K download.

The pilot downloads each whole submission (about 40 MB, mostly XBRL and images). For thousands of
filings that takes hours, and T2 reads only the 10-K document and any EX-13 annual report. So the
full sample downloads just those and saves them in the same layout as a full-submission.txt, with
the few header fields T1 reads. Everything downloaded is treated as text and never executed.
"""
from __future__ import annotations

import gzip
import json
import logging
import re
import threading
import time
from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup

log = logging.getLogger("pilot.edgar")

MIN_SECONDS_BETWEEN_REQUESTS = 0.17  # about 6 a second across all threads; the SEC allows 10
MAX_RETRIES = 5
ARCHIVES = "https://www.sec.gov/Archives/"
SUBMISSIONS = "https://data.sec.gov/submissions/"


class Client:
    """Thread-safe GET with a shared rate limit. Identity comes from SEC_USER_NAME / SEC_USER_EMAIL
    and is only sent to sec.gov; it is never written to a file or log."""

    def __init__(self, name: str, email: str, get=None):
        import requests
        self._headers = {"User-Agent": f"{name} {email}", "Accept-Encoding": "gzip, deflate"}
        self._get = get or requests.get
        self._errors = (requests.ConnectionError, requests.Timeout)
        self._lock, self._last = threading.Lock(), 0.0

    def get(self, url: str) -> bytes:
        if not re.match(r"https://(www|data)\.sec\.gov/", url):
            raise ValueError(f"not an SEC address: {url}")
        for attempt in range(1, MAX_RETRIES + 1):
            with self._lock:
                wait = MIN_SECONDS_BETWEEN_REQUESTS - (time.monotonic() - self._last)
                if wait > 0:
                    time.sleep(wait)
                self._last = time.monotonic()
            try:
                r = self._get(url, headers=self._headers, timeout=60)
                if r.status_code == 200:
                    return r.content
                err = f"HTTP {r.status_code}"
                if r.status_code not in (403, 429, 500, 502, 503, 504):
                    break
            except self._errors as e:
                err = type(e).__name__
            if attempt < MAX_RETRIES:
                time.sleep(2 ** attempt)
        raise RuntimeError(f"{err} on {url}")


# --------------------------------------------------------------------------- filing lists


def quarters(start: date, end: date) -> list[tuple[int, int]]:
    out, y, q = [], start.year, (start.month - 1) // 3 + 1
    while (y, q) <= (end.year, (end.month - 1) // 3 + 1):
        out.append((y, q))
        y, q = (y + 1, 1) if q == 4 else (y, q + 1)
    return out


_INDEX_ROW = re.compile(r"^(10-K\S*)\s+(.+?)\s+(\d{1,10})\s+(\d{4}-\d{2}-\d{2})\s+(edgar/\S+)\s*$")


def parse_form_index(text: str) -> list[dict]:
    """Original 10-Ks (no amendments) in an EDGAR quarterly form index."""
    out = []
    for ln in text.splitlines():
        m = _INDEX_ROW.match(ln)
        if m and m.group(1) in ("10-K", "10-KT", "10-K405"):
            out.append({"form": m.group(1), "name": m.group(2), "cik": m.group(3).zfill(10), "filed": m.group(4)})
    return out


def form_index(client: Client, year: int, quarter: int, cache: Path) -> list[dict]:
    """One quarter's 10-K filers, historical: companies that have since gone are in it."""
    f = cache / f"{year}Q{quarter}.json"
    if f.exists():
        return json.loads(f.read_text())
    raw = client.get(f"{ARCHIVES}edgar/full-index/{year}/QTR{quarter}/form.gz")
    rows = parse_form_index(gzip.decompress(raw).decode("latin-1"))
    if not rows:
        raise RuntimeError(f"no 10-Ks read from the {year} Q{quarter} form index")
    cache.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(rows))
    return rows


def list_filings(client: Client, cik: str, after: str, before: str) -> list[dict]:
    """Every 10-K-family filing of one CIK in a filing-date range."""
    first = json.loads(client.get(f"{SUBMISSIONS}CIK{cik.zfill(10)}.json"))
    pages = [first["filings"]["recent"]]
    for extra in first["filings"].get("files", []):  # prolific filers spill into extra pages
        if extra.get("filingTo", "9999") >= after and extra.get("filingFrom", "0") <= before:
            pages.append(json.loads(client.get(SUBMISSIONS + extra["name"])))
    out = []
    for p in pages:
        for acc, form, filed, period in zip(p["accessionNumber"], p["form"], p["filingDate"], p["reportDate"]):
            if form.startswith("10-K") and after <= filed <= before:
                out.append({"accession": acc, "form": form, "filed": filed, "period": period,
                            "cik": cik.zfill(10), "name": first.get("name", "")})
    return out


# --------------------------------------------------------------------------- one filing


def parse_filing_index(html: bytes) -> list[tuple[str, str]]:
    """(document type, path under sec.gov) for each document in a filing's index page."""
    out = []
    for tr in BeautifulSoup(html, "lxml").find_all("tr"):
        td = tr.find_all("td")
        a = td[2].find("a", href=True) if len(td) >= 4 else None
        if a:
            href = a["href"].split("doc=")[-1]  # inline XBRL links go through a viewer: /ix?doc=/Archives/...
            out.append((td[3].get_text(strip=True).upper(), href))
    return out


def assemble(filing: dict, docs: list[tuple[str, bytes]]) -> bytes:
    """Documents plus the header fields T1 reads, laid out like an EDGAR full submission."""
    head = (f"<SEC-HEADER>\nNOTE: assembled by pilot.edgar from the 10-K document and EX-13 only\n"
            f"ACCESSION NUMBER:\t{filing['accession']}\nCONFORMED SUBMISSION TYPE:\t{filing['form']}\n"
            f"CONFORMED PERIOD OF REPORT:\t{filing['period'].replace('-', '')}\n"
            f"FILED AS OF DATE:\t{filing['filed'].replace('-', '')}\n"
            f"COMPANY CONFORMED NAME:\t{filing['name']}\nCENTRAL INDEX KEY:\t{filing['cik']}\n</SEC-HEADER>\n")
    body = b"".join(b"<DOCUMENT>\n<TYPE>" + t.encode() + b"\n<TEXT>\n" + raw + b"\n</TEXT>\n</DOCUMENT>\n"
                    for t, raw in docs)
    return head.encode() + body


def fetch_filing(client: Client, filing: dict, raw_dir: Path) -> bool:
    """Download one 10-K (and its EX-13, if any). False if it is already on disk."""
    out = raw_dir / filing["cik"] / "10-K" / filing["accession"] / "full-submission.txt"
    if out.exists():
        return False
    acc = filing["accession"]
    index = client.get(f"{ARCHIVES}edgar/data/{int(filing['cik'])}/{acc.replace('-', '')}/{acc}-index.html")
    docs, seen = [], set()
    for kind, href in parse_filing_index(index):
        label = "10-K" if kind == "10-K" else "EX-13" if re.match(r"EX-13(\.|$)", kind) else None
        if label and label not in seen and re.search(r"\.(htm|html|txt)$", href, re.I):
            seen.add(label)
            docs.append((label, client.get("https://www.sec.gov" + href)))
    if "10-K" not in seen:
        raise RuntimeError(f"{acc}: no 10-K document in the filing index")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part")
    tmp.write_bytes(assemble(filing, docs))
    tmp.rename(out)  # last, so a stopped run never leaves half a filing
    return True
