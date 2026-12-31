"""99_publish_manifest.py — Publish public/data/manifest.json indexing all frontend datasets.

Mirrors stiles/dodgers `99_publish_manifest.py` so the frontend resolves every dataset
through a single manifest with timestamps, hashes, and live/fallback source metadata.
"""

from __future__ import annotations

import hashlib
from typing import Any

from config import PUBLIC_DATA_DIR, read_json, utc_now_iso, write_json

DATASETS = [
    ("summary", "summary.json", "Hero summary, dateline, and KPI cards"),
    ("pl_standings", "pl_standings.json", "Premier League 20-club standings"),
    ("cl_standings", "cl_standings.json", "Champions League standings"),
    ("domestic_cups", "domestic_cups.json", "Carabao Cup (EFL Cup) & FA Cup rounds and results"),
    ("matches", "matches.json", "Match-by-match PL, CL & Cup results, GD, xG, cumulative stats"),
    ("historical_seasons", "historical_seasons.json", "Premier League era (1995-96 to 2024-25) trajectories"),
    ("player_attacking", "player_attacking.json", "Top attackers Goals, Assists, xG, xA, per-90"),
    ("player_defending", "player_defending.json", "Defenders & goalkeepers CS, xGC, Saves, BPS"),
    ("player_form_xgi", "player_form_xgi.json", "Rolling match-by-match xGI sparklines"),
    ("squad", "squad.json", "Full Liverpool FC squad & availability status"),
    ("schedule", "schedule.json", "Last 10 results & Next 10 fixtures across PL & CL"),
    ("attendance", "attendance.json", "Premier League home attendance & capacity comparison"),
    ("projection", "projection.json", "Monte Carlo season points & title/top-4 odds"),
    ("prediction_log", "prediction_log.json", "Pre-kickoff Liverpool Premier League match prediction log (E1)"),
    ("next_match_preview", "next_match_preview.json", "Next Liverpool match preview, scorelines, form, absences & Top-4 stakes (E2)"),
    ("expected_points", "expected_points.json", "Per-match and cumulative Premier League expected points (E3)"),
    ("top4_race", "top4_race.json", "Top-4 race tracker, all-20 club odds, history & remaining rival dates (E4)"),
    ("model_scorecard", "model_scorecard.json", "Pre-kickoff prediction scorecard & Brier scores against frozen baseline (E5)"),
    ("news_ticker", "news_ticker.json", "Latest RSS news & squad updates for marquee"),
    ("transfers", "transfers.json", "Club signings, contracts, availability & LFC news"),
]


def run() -> dict[str, Any]:
    summary = read_json(PUBLIC_DATA_DIR / "summary.json", {}) or {}
    pl_standings = read_json(PUBLIC_DATA_DIR / "pl_standings.json", {}) or {}
    cl_standings = read_json(PUBLIC_DATA_DIR / "cl_standings.json", {}) or {}

    files_meta: dict[str, Any] = {}
    for key, filename, desc in DATASETS:
        fpath = PUBLIC_DATA_DIR / filename
        if not fpath.exists():
            continue
        raw_bytes = fpath.read_bytes()
        sha = hashlib.sha256(raw_bytes).hexdigest()[:10]
        files_meta[key] = {
            "path": f"./data/{filename}",
            "filename": filename,
            "description": desc,
            "bytes": len(raw_bytes),
            "hash": sha,
        }

    manifest = {
        "generated_at": utc_now_iso(),
        "season": summary.get("season", ""),
        "phase": summary.get("phase", {}),
        "sources": {
            "premier_league": pl_standings.get("source", ""),
            "champions_league": cl_standings.get("source", ""),
            "pl_live": bool(pl_standings.get("live")),
            "cl_live": bool(cl_standings.get("live")),
        },
        "datasets": files_meta,
    }
    write_json(PUBLIC_DATA_DIR / "manifest.json", manifest)
    print(f"[99_publish_manifest] Indexed {len(files_meta)} datasets in public/data/manifest.json")
    return manifest


if __name__ == "__main__":
    run()
