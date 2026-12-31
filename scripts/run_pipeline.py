"""run_pipeline.py — Orchestrate the complete LFC Data Bot ETL pipeline (00 -> 99).

Usage:
  python scripts/run_pipeline.py            # Live fetch (FPL + Football-Data.org + RSS) with safe fallback
  python scripts/run_pipeline.py --offline  # Deterministic offline build (no network calls)
"""

from __future__ import annotations

import argparse
import importlib
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the LFC Data Bot data pipeline.")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Skip live HTTP calls and build datasets from cached/seed data.",
    )
    args = parser.parse_args()

    steps = [
        ("00_seed_historical", False),
        ("01_fetch_football_data", True),
        ("02_fetch_fpl_data", True),
        ("02b_fetch_espn_cups_and_roster", True),
        ("03_build_standings_and_matches", False),
        ("04_build_player_stats", False),
        ("05_generate_projection", False),
        ("05b_update_prediction_log", False),
        ("05c_build_next_match_preview", False),
        ("05d_build_expected_points", False),
        ("05e_build_top4_race", False),
        ("05f_build_model_scorecard", False),
        ("06_fetch_news_and_moves", True),
        ("07_build_summary", False),
        ("08_generate_og_image", False),
        ("99_publish_manifest", False),
    ]

    print(f"=== LFC Data Bot Pipeline (offline={args.offline}) ===")
    for mod_name, accepts_offline in steps:
        mod = importlib.import_module(mod_name)
        if accepts_offline:
            mod.run(offline=args.offline)
        else:
            mod.run()

    print("=== Pipeline complete ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
