"""02_fetch_fpl_data.py — Fetch keyless Premier League team, fixture & Opta xG/xA player data from FPL API.

Fetches:
  - https://fantasy.premierleague.com/api/bootstrap-static/
  - https://fantasy.premierleague.com/api/fixtures/
  - https://fantasy.premierleague.com/api/element-summary/{id}/ for top Liverpool regulars
"""

from __future__ import annotations

import time
from typing import Any

from config import (
    FPL_BASE,
    LFC_FPL_CODE,
    LFC_FPL_NAME,
    RAW_DIR,
    format_season_label,
    get_season_start_year,
    http_get_json,
    normalize_team_name,
    read_json,
    utc_now_iso,
    write_json,
)


def _aggregate_team_xg(
    teams: list[dict[str, Any]],
    elements: list[dict[str, Any]],
    fixtures: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Aggregate Opta xG, xGA, and FPL pre-season/rolling strength priors for all 20 PL clubs."""
    played_counts: dict[int, int] = {}
    for fx in fixtures:
        if fx.get("finished") and fx.get("team_h_score") is not None:
            h, a = int(fx["team_h"]), int(fx["team_a"])
            played_counts[h] = played_counts.get(h, 0) + 1
            played_counts[a] = played_counts.get(a, 0) + 1

    xg_sum: dict[int, float] = {}
    xgc_sum: dict[int, float] = {}
    min_sum: dict[int, int] = {}
    for p in elements:
        tid = int(p.get("team") or 0)
        mins = int(p.get("minutes") or 0)
        if not tid or mins <= 0:
            continue
        xg_sum[tid] = xg_sum.get(tid, 0.0) + float(p.get("expected_goals") or 0.0)
        xgc_sum[tid] = xgc_sum.get(tid, 0.0) + float(p.get("expected_goals_conceded") or 0.0)
        min_sum[tid] = min_sum.get(tid, 0) + mins

    out: dict[str, dict[str, Any]] = {}
    for t in teams:
        tid = int(t["id"])
        name = normalize_team_name(t.get("name", ""))
        played = played_counts.get(tid, 0)
        mins_total = min_sum.get(tid, 0)
        # Every outfield+GK player accumulates team xGC while on pitch (~11 * 90 mins per match)
        team_xga = (xgc_sum.get(tid, 0.0) / mins_total) * (90.0 * played) if (mins_total > 0 and played > 0) else 0.0
        out[name] = {
            "fpl_team_id": tid,
            "played": played,
            "xg": round(xg_sum.get(tid, 0.0), 2),
            "xga": round(team_xga, 2),
            "strength_att_home": int(t.get("strength_attack_home") or 1100),
            "strength_att_away": int(t.get("strength_attack_away") or 1100),
            "strength_def_home": int(t.get("strength_defence_home") or 1100),
            "strength_def_away": int(t.get("strength_defence_away") or 1100),
        }
    return out


def _find_lfc_team_id(teams: list[dict[str, Any]]) -> int | None:
    for team in teams:
        if team.get("code") == LFC_FPL_CODE or team.get("name") == LFC_FPL_NAME:
            return int(team["id"])
    return None


def run(offline: bool = False) -> dict[str, Any]:
    out_path = RAW_DIR / "fpl_raw.json"
    season_year = get_season_start_year()

    if offline:
        existing = read_json(out_path)
        if existing and existing.get("live"):
            print("[02_fetch_fpl_data] Keeping cached live FPL payload (offline mode)")
            return existing
        stub = {
            "live": False,
            "reason": "offline mode requested",
            "season": format_season_label(season_year),
            "fetched_at": utc_now_iso(),
        }
        write_json(out_path, stub)
        print("[02_fetch_fpl_data] Offline mode — downstream will use curated seed dataset")
        return stub

    try:
        bootstrap = http_get_json(f"{FPL_BASE}/bootstrap-static/")
        fixtures = http_get_json(f"{FPL_BASE}/fixtures/")
    except Exception as exc:  # noqa: BLE001
        print(f"[02_fetch_fpl_data] Live FPL fetch unavailable ({exc}); falling back to seed dataset")
        stub = {
            "live": False,
            "reason": str(exc),
            "season": format_season_label(season_year),
            "fetched_at": utc_now_iso(),
        }
        write_json(out_path, stub)
        return stub

    teams = bootstrap.get("teams", [])
    elements = bootstrap.get("elements", [])
    events = bootstrap.get("events", [])
    lfc_id = _find_lfc_team_id(teams)

    # Detect actual FPL season from Gameweek 1 deadline_time
    detected_year = season_year
    if events and events[0].get("deadline_time"):
        dl = str(events[0]["deadline_time"])
        if len(dl) >= 4 and dl[:4].isdigit():
            detected_year = int(dl[:4])

    lfc_players = [p for p in elements if p.get("team") == lfc_id]
    # Fetch per-match history for top 14 Liverpool players by minutes for rolling xGI sparklines
    top_players = sorted(lfc_players, key=lambda p: p.get("minutes", 0), reverse=True)[:14]
    element_summaries: dict[str, Any] = {}
    for player in top_players:
        pid = player["id"]
        try:
            summary = http_get_json(f"{FPL_BASE}/element-summary/{pid}/", timeout=12, retries=1)
            element_summaries[str(pid)] = {
                "history": summary.get("history", []),
                "fixtures": summary.get("fixtures", [])[:6],
            }
            time.sleep(0.25)
        except Exception as exc:  # noqa: BLE001
            print(f"[02_fetch_fpl_data] Skipping element-summary/{pid}: {exc}")

    team_xg = _aggregate_team_xg(teams, elements, fixtures)

    payload = {
        "live": True,
        "season_year": detected_year,
        "season": format_season_label(detected_year),
        "fetched_at": utc_now_iso(),
        "lfc_fpl_team_id": lfc_id,
        "teams": teams,
        "team_xg": team_xg,
        "events": events,
        "lfc_players": lfc_players,
        "all_players_count": len(elements),
        "fixtures": fixtures,
        "element_summaries": element_summaries,
    }
    write_json(out_path, payload)
    print(
        f"[02_fetch_fpl_data] Live FPL fetch complete: {len(lfc_players)} LFC players, "
        f"{len(element_summaries)} match histories, {len(fixtures)} PL fixtures"
    )
    return payload


if __name__ == "__main__":
    run()
