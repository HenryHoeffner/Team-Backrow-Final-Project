"""Full sample: delete the full 10-Ks once their sections have been cut out.

    python -m pilot --config config_full.yaml tidy

Each downloaded filing is replaced by its few header lines (so the manifest still rebuilds and nothing is
downloaded twice), and the full clean text is deleted. What stays is data/full/sections/: the Item 1A and
Item 7 text that scoring reads. Only the full sample's own folder is touched, never the pilot's, and only
filings that T2 has processed. Re-cleaning afterward needs a new download; T3 onward does not.
"""
from __future__ import annotations

import json
from pathlib import Path

from pilot.config import Config

STUB_NOTE = b"NOTE: full text removed by pilot.tidy after its sections were saved\n"


def is_stub(raw_path: Path) -> bool:
    with raw_path.open("rb") as f:
        return STUB_NOTE in f.read(400)


def stub(raw: bytes) -> bytes:
    """The header, with the note after its first line."""
    end = raw.index(b"</SEC-HEADER>\n") + len(b"</SEC-HEADER>\n")
    first = raw.index(b"\n") + 1
    return raw[:first] + STUB_NOTE + raw[first:end]


def run_tidy(cfg: Config) -> dict:
    from pilot.t1_download import load_manifest

    if not cfg.point_in_time:
        raise SystemExit("tidy only touches the full sample (config_full.yaml)")
    p = cfg.paths
    freed, done, kept = 0, 0, []
    for r in load_manifest(cfg).itertuples():
        raw, text = p.root / r.path, p.clean / f"{r.cik}_{r.fy}.txt"
        meta = text.with_suffix(".meta.json")
        processed = meta.exists() and json.loads(meta.read_text()).get("accession") == r.accession
        if not processed:
            kept.append(f"{r.ticker} FY{r.fy}")  # never cleaned: keep it so it can be looked at
            continue
        if not is_stub(raw):
            data = raw.read_bytes()
            new = stub(data)
            tmp = raw.with_suffix(".part")
            tmp.write_bytes(new)
            tmp.replace(raw)
            freed += len(data) - len(new)
        for f in (text, text.with_name(text.stem + "_ex13.txt")):
            if f.exists():
                freed += f.stat().st_size
                f.unlink()
        done += 1
    # Downloads outside the manifest (years before or after the sample, superseded duplicates).
    wanted = {str(p.root / x) for x in load_manifest(cfg)["path"]}
    for raw in p.raw.rglob("full-submission.txt"):
        if str(raw) not in wanted and not is_stub(raw):
            data = raw.read_bytes()
            new = stub(data)
            raw.write_bytes(new)
            freed += len(data) - len(new)
    print(f"[tidy] {done} filings reduced to headers and sections, {freed / 1e9:.1f} GB freed; "
          f"kept in full: {kept or 'none'}")
    return {"done": done, "freed": freed, "kept": kept}
