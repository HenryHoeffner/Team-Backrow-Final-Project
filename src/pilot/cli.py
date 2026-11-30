"""Command line entry point: python -m pilot <step>."""
from __future__ import annotations

import argparse
import dataclasses
import logging
import random
import sys

from pilot.config import load_config


class CheckFailed(RuntimeError):
    """A task's check did not pass for a reason other than a recorded data gap."""


def _universe(cfg, args):
    from pilot.universe import run_universe
    run_universe(cfg)


def _link(cfg, args):
    from pilot.cik_link import run_link
    run_link(cfg)


def _tidy(cfg, args):
    from pilot.tidy import run_tidy
    run_tidy(cfg)


def _need_firms(cfg):
    if not cfg.firms:
        raise SystemExit("no firms: run the `universe` step first, with data/cik_link.csv in place "
                         "(see src/pilot/universe.py)")


def _download(cfg, args):
    from pilot.t1_download import run_download
    run_download(cfg)


def _clean(cfg, args):
    from pilot.t2_clean import run_clean
    run_clean(cfg)


def _score(cfg, args):
    from pilot.t3_score import run_score
    run_score(cfg)


def _bins(cfg, args):
    from pilot.t4_bins import run_bins
    run_bins(cfg)


def _returns(cfg, args):
    from pilot.t5_returns import run_returns
    run_returns(cfg)


def _plot(cfg, args):
    from pilot.t6_plot import run_plot
    run_plot(cfg)


def _coverage(cfg, args):
    from pilot.t7_coverage import run_coverage
    run_coverage(cfg)


def _diff(cfg, args):
    from pilot.t8_diff import run_diff
    run_diff(cfg, ticker=args.ticker, fy=args.fy, lowest=args.lowest)


def _all(cfg, args):
    for step in (_download, _clean, _score, _bins, _returns, _plot, _coverage):
        step(cfg, args)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m pilot",
        description="Lazy Prices pilot: score year-over-year 10-K changes and plot next-year returns.",
    )
    p.add_argument("--config", help="path to config.yaml (default: project root)")
    p.add_argument("--sample", type=int, metavar="N", help="full sample: a random N firms (seed 0), to test a run")
    p.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = p.add_subparsers(dest="cmd", required=True, metavar="STEP")
    sub.add_parser("link", help="T0: match CRSP companies to SEC CIKs from public data (full sample only)").set_defaults(fn=_link)
    sub.add_parser("universe", help="T0: point-in-time firm list (full sample only)").set_defaults(fn=_universe)
    sub.add_parser("download", help="T1: download 10-Ks and write data/filings_manifest.csv").set_defaults(fn=_download)
    sub.add_parser("clean", help="T2: extract and clean the 10-K document text").set_defaults(fn=_clean)
    sub.add_parser("score", help="T3: cosine and Jaccard similarity vs. prior-year 10-K").set_defaults(fn=_score)
    sub.add_parser("bins", help="T4: rank firms within each year into bins B1..B5").set_defaults(fn=_bins)
    sub.add_parser("returns", help="T5: 12-month firm and S&P 500 returns after each filing (CRSP)").set_defaults(fn=_returns)
    sub.add_parser("plot", help="T6: one PNG per firm in outputs/figures/").set_defaults(fn=_plot)
    sub.add_parser("coverage", help="T7: write outputs/coverage.txt").set_defaults(fn=_coverage)
    d = sub.add_parser("diff", help="T8: HTML of sentences added/removed between two 10-Ks")
    d.add_argument("--ticker")
    d.add_argument("--fy", type=int)
    d.add_argument("--lowest", type=int, help="do the N lowest-similarity filings instead")
    d.set_defaults(fn=_diff)
    sub.add_parser("tidy", help="full sample: delete full 10-Ks, keep the scored sections").set_defaults(fn=_tidy)
    sub.add_parser("all", help="run T1..T7 in order").set_defaults(fn=_all)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    cfg = load_config(args.config)
    if args.fn not in (_universe, _link):
        _need_firms(cfg)
        if args.sample and cfg.point_in_time:
            picked = random.Random(0).sample(cfg.firms, min(args.sample, len(cfg.firms)))
            cfg = dataclasses.replace(cfg, firms=sorted(picked, key=lambda f: f.ticker))
    try:
        args.fn(cfg, args)
    except CheckFailed as e:
        logging.getLogger("pilot").error("CHECK FAILED: %s", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
