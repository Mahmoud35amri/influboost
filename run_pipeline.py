"""End-to-end orchestrator: Engine 1 outputs → Engine 2 → Engine 3.

This does NOT re-run Engine 1 (scraping is rate-limited and expensive).
It assumes `engine 1/output/` already contains influencer profile JSONs.

Usage:
    python run_pipeline.py [--mock] [--profile tunisia_default] \\
        [--cache .cache/engine2.sqlite] [--target-country TN]

Exit codes:
    0  full pipeline succeeded
    1  Engine 1 outputs missing, or Engine 2/3 failed
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

ENGINE1_OUTPUT = "engine 1/output"
ENGINE2_OUTPUT = "engine2/output"
ENGINE3_OUTPUT = "engine3/output"


def _has_influencer_profiles(directory: str) -> bool:
    if not os.path.isdir(directory):
        return False
    for name in os.listdir(directory):
        if not name.endswith(".json"):
            continue
        if name.startswith("brand_") or name == "admin_state.json":
            continue
        if "_instagram." in name or "_tiktok." in name:
            return True
    return False


def _run(label: str, cmd: list[str]) -> int:
    print(f"\n=== {label} ===")
    print(f"$ {' '.join(cmd)}")
    proc = subprocess.run(cmd)
    return proc.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run Engine 2 + Engine 3 over existing Engine 1 outputs."
    )
    parser.add_argument("--mock", action="store_true",
                        help="Use mock NLP outputs (fast, no model downloads)")
    parser.add_argument("--profile", default="tunisia_default",
                        help="Cultural weight profile for Engine 3 (default: tunisia_default)")
    parser.add_argument("--target-country", default="", dest="target_country",
                        help="Override audience target country for cultural relevance scoring")
    parser.add_argument("--cache", default=None, dest="cache_db",
                        help="SQLite cache path for Engine 2")
    parser.add_argument("--engine1-dir", default=ENGINE1_OUTPUT, dest="engine1_dir")
    parser.add_argument("--engine2-dir", default=ENGINE2_OUTPUT, dest="engine2_dir")
    args = parser.parse_args(argv)

    if not _has_influencer_profiles(args.engine1_dir):
        print(f"ERROR: no influencer profile JSONs in {args.engine1_dir}/", file=sys.stderr)
        print("Run Engine 1 first (python -m engine_1.collector influencer ...)", file=sys.stderr)
        return 1

    # ── Engine 2 batch ────────────────────────────────────────────────────────
    e2_cmd = [
        sys.executable, "-m", "engine2.pipeline", "--batch",
        "--input-dir", args.engine1_dir,
        "--output-dir", args.engine2_dir,
    ]
    if args.cache_db:
        e2_cmd += ["--cache", args.cache_db]
    if args.mock:
        e2_cmd += ["--mock"]
    rc = _run("Engine 2 — sentiment + authenticity (batch)", e2_cmd)
    if rc != 0:
        print(f"\nEngine 2 failed (exit {rc}); aborting before Engine 3.", file=sys.stderr)
        return 1

    # ── Engine 3 batch ────────────────────────────────────────────────────────
    e3_cmd = [
        sys.executable, "-m", "engine3.cli", "score-all",
        "--profile", args.profile,
        "--engine2-dir", args.engine2_dir,
    ]
    if args.target_country:
        e3_cmd += ["--target-country", args.target_country]
    rc = _run("Engine 3 — scoring", e3_cmd)
    if rc != 0:
        print(f"\nEngine 3 failed (exit {rc}).", file=sys.stderr)
        return 1

    print(f"\nPipeline complete. Scored outputs -> {ENGINE3_OUTPUT}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
