"""02_fetch_fpl_data.py — Fetch keyless Premier League fixtures, Opta xG/xA, and immutable per-match xG.

Fetches:
  - https://fantasy.premierleague.com/api/bootstrap-static/
  - https://fantasy.premierleague.com/api/fixtures/
  - https://fantasy.premierleague.com/api/event/{gw}/live/ for newly finished Gameweeks
  - https://fantasy.premierleague.com/api/element-summary/{id}/ for top Liverpool regulars (rolling xGI sparklines)

Maintains `data/archive/fpl_match_xg_<season>.json` keyed by fixture_id so:
  1. Every player who played in a match (not just top 14 by minutes) is included in match xG.
  2. Finished matches are locked to the clubs the players represented on matchday, preventing
     mid-season (January) transfers from dragging old-club xG into a new club's team totals.
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from typing import Any

from config import (
    ARCHIVE_DIR,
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


def _find_lfc_team_id(teams: list[dict[str, Any]]) -> int | None:
    for team in teams:
        if team.get("code") == LFC_FPL_CODE or team.get("name") == LFC_FPL_NAME:
            return int(team["id"])
    return None


def _is_fixture_done(fx: dict[str, Any]) -> bool:
    return bool(fx.get("finished") or fx.get("finished_provisional"))


def _extract_fixture_red_cards(fx: dict[str, Any]) -> tuple[int, int]:
    """Return (home_red_cards, away_red_cards) from an FPL fixture's stats array."""
    for st in fx.get("stats") or []:
        if st.get("identifier") == "red_cards":
            rc_h = sum(int(item.get("value") or 1) for item in (st.get("h") or []))
            rc_a = sum(int(item.get("value") or 1) for item in (st.get("a") or []))
            return rc_h, rc_a
    return 0, 0


def _update_match_xg_archive(
    season_label: str,
    teams: list[dict[str, Any]],
    elements: list[dict[str, Any]],
    fixtures: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Fetch FPL event/{gw}/live/ for unlocked finished fixtures and lock exact per-match Opta xG."""
    slug = season_label.replace("-", "_")
    archive_path = ARCHIVE_DIR / f"fpl_match_xg_{slug}.json"
    archive = read_json(archive_path, {}) or {}
    match_xg: dict[str, dict[str, Any]] = dict(archive.get("fixtures") or {})

    team_name_by_id = {int(t["id"]): normalize_team_name(t.get("name", "")) for t in teams}
    player_team_by_id = {int(p["id"]): int(p.get("team") or 0) for p in elements}
    fx_by_id = {int(fx["id"]): fx for fx in fixtures if fx.get("id") is not None}

    # Determine which Gameweeks have finished/provisional fixtures not yet locked in archive
    gws_to_fetch: set[int] = set()
    for fx in fixtures:
        if not _is_fixture_done(fx):
            continue
        fid_s = str(fx["id"])
        gw = fx.get("event")
        if not gw:
            continue
        existing = match_xg.get(fid_s)
        # Backfill final scores & red card counts on previously archived fixtures without altering locked xG
        if existing:
            if (existing.get("goals_h") is None or existing.get("goals_a") is None) and (
                fx.get("team_h_score") is not None and fx.get("team_a_score") is not None
            ):
                existing["goals_h"] = int(fx["team_h_score"])
                existing["goals_a"] = int(fx["team_a_score"])
            if existing.get("red_cards_h") is None or existing.get("red_cards_a") is None:
                rc_h, rc_a = _extract_fixture_red_cards(fx)
                existing["red_cards_h"] = rc_h
                existing["red_cards_a"] = rc_a
        # Re-fetch if missing OR previously saved while only provisional and now officially finished
        if not existing or (not existing.get("locked") and bool(fx.get("finished"))):
            gws_to_fetch.add(int(gw))

    fetched_gws = 0
    for gw in sorted(gws_to_fetch):
        try:
            live = http_get_json(f"{FPL_BASE}/event/{gw}/live/", timeout=15, retries=1)
        except Exception as exc:  # noqa: BLE001
            print(f"[02_fetch_fpl_data] Warning fetching event/{gw}/live/: {exc}")
            continue
        fetched_gws += 1

        # Aggregate per-fixture team xG and team xGC across EVERY participating player
        # Structure: per_fx[fid][team_id] = {"xg": float, "xgc_max": float, "xgc_min_w": float, "mins": int}
        per_fx: dict[int, dict[int, dict[str, float]]] = defaultdict(
            lambda: defaultdict(lambda: {"xg": 0.0, "xgc_max": 0.0, "xgc_sum": 0.0, "mins": 0.0})
        )

        for el in live.get("elements") or []:
            pid = int(el.get("id") or 0)
            stats = el.get("stats") or {}
            mins = int(stats.get("minutes") or 0)
            if mins <= 0:
                continue
            tid = player_team_by_id.get(pid, 0)
            if not tid:
                continue
            explains = el.get("explain") or []
            if not explains:
                continue

            xg_val = float(stats.get("expected_goals") or 0.0)
            xgc_val = float(stats.get("expected_goals_conceded") or 0.0)

            if len(explains) == 1:
                fid = int(explains[0].get("fixture") or 0)
                fx = fx_by_id.get(fid)
                if not fx or tid not in (int(fx["team_h"]), int(fx["team_a"])):
                    continue
                bucket = per_fx[fid][tid]
                bucket["xg"] += xg_val
                bucket["xgc_sum"] += xgc_val
                bucket["mins"] += mins
                if mins >= 80 and xgc_val > bucket["xgc_max"]:
                    bucket["xgc_max"] = xgc_val
            else:
                # Double Gameweek: split player's GW xG/xGC across their fixtures proportionally by fixture minutes
                fx_mins: list[tuple[int, int]] = []
                for ex in explains:
                    fid = int(ex.get("fixture") or 0)
                    fx = fx_by_id.get(fid)
                    if not fx or tid not in (int(fx["team_h"]), int(fx["team_a"])):
                        continue
                    ex_m = 0
                    for st in ex.get("stats") or []:
                        if st.get("identifier") == "minutes":
                            ex_m = int(st.get("value") or 0)
                            break
                    if ex_m > 0:
                        fx_mins.append((fid, ex_m))
                total_ex_m = sum(m for _, m in fx_mins) or mins
                for fid, ex_m in fx_mins:
                    share = ex_m / total_ex_m
                    bucket = per_fx[fid][tid]
                    bucket["xg"] += xg_val * share
                    bucket["xgc_sum"] += xgc_val * share
                    bucket["mins"] += ex_m
                    if ex_m >= 80 and (xgc_val * share) > bucket["xgc_max"]:
                        bucket["xgc_max"] = xgc_val * share

        for fid, team_buckets in per_fx.items():
            fx = fx_by_id.get(fid)
            if not fx or not _is_fixture_done(fx):
                continue
            fid_s = str(fid)
            if match_xg.get(fid_s, {}).get("locked"):
                continue
            th = int(fx["team_h"])
            ta = int(fx["team_a"])
            bh = team_buckets.get(th, {"xg": 0.0, "xgc_max": 0.0, "xgc_sum": 0.0, "mins": 0.0})
            ba = team_buckets.get(ta, {"xg": 0.0, "xgc_max": 0.0, "xgc_sum": 0.0, "mins": 0.0})

            xg_h = round(bh["xg"], 2)
            xg_a = round(ba["xg"], 2)
            # Prefer full-match player xGC when available; fall back to opponent's summed xG
            xga_h = round(bh["xgc_max"], 2) if bh["xgc_max"] > 0 else (
                round((bh["xgc_sum"] / bh["mins"]) * 90.0, 2) if bh["mins"] > 0 else xg_a
            )
            xga_a = round(ba["xgc_max"], 2) if ba["xgc_max"] > 0 else (
                round((ba["xgc_sum"] / ba["mins"]) * 90.0, 2) if ba["mins"] > 0 else xg_h
            )

            rc_h, rc_a = _extract_fixture_red_cards(fx)
            match_xg[fid_s] = {
                "fixture_id": fid,
                "gw": int(fx.get("event") or gw),
                "kickoff_time": fx.get("kickoff_time") or "",
                "team_h_id": th,
                "team_a_id": ta,
                "team_h": team_name_by_id.get(th, f"Team {th}"),
                "team_a": team_name_by_id.get(ta, f"Team {ta}"),
                "goals_h": int(fx["team_h_score"]) if fx.get("team_h_score") is not None else None,
                "goals_a": int(fx["team_a_score"]) if fx.get("team_a_score") is not None else None,
                "red_cards_h": rc_h,
                "red_cards_a": rc_a,
                "xg_h": xg_h,
                "xg_a": xg_a,
                "xga_h": xga_h,
                "xga_a": xga_a,
                "locked": bool(fx.get("finished")),
            }

        time.sleep(0.15)

    out_payload = {
        "season": season_label,
        "source": "Official FPL API (event/{gw}/live/)",
        "fixture_count": len(match_xg),
        "fixtures": dict(sorted(match_xg.items(), key=lambda kv: (kv[1].get("gw", 0), int(kv[0])))),
    }
    new_text = json.dumps(out_payload, indent=2, ensure_ascii=False) + "\n"
    if not archive_path.exists() or archive_path.read_text(encoding="utf-8") != new_text:
        archive_path.parent.mkdir(parents=True, exist_ok=True)
        archive_path.write_text(new_text, encoding="utf-8")

    print(
        f"[02_fetch_fpl_data] Match xG archive ({season_label}): {len(match_xg)} fixtures "
        f"(fetched {fetched_gws} live GWs)"
    )
    return match_xg


def _aggregate_team_xg_from_matches(
    teams: list[dict[str, Any]],
    match_xg: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Build per-club season xG and xGA strictly from locked per-match records (immune to January transfers)."""
    totals: dict[str, dict[str, Any]] = {}
    for t in teams:
        tid = int(t["id"])
        name = normalize_team_name(t.get("name", ""))
        totals[name] = {
            "fpl_team_id": tid,
            "played": 0,
            "xg": 0.0,
            "xga": 0.0,
            "strength_att_home": int(t.get("strength_attack_home") or 1100),
            "strength_att_away": int(t.get("strength_attack_away") or 1100),
            "strength_def_home": int(t.get("strength_defence_home") or 1100),
            "strength_def_away": int(t.get("strength_defence_away") or 1100),
        }

    for rec in match_xg.values():
        th_name = rec.get("team_h", "")
        ta_name = rec.get("team_a", "")
        if th_name in totals:
            totals[th_name]["played"] += 1
            totals[th_name]["xg"] += float(rec.get("xg_h") or 0.0)
            totals[th_name]["xga"] += float(rec.get("xga_h") or 0.0)
        if ta_name in totals:
            totals[ta_name]["played"] += 1
            totals[ta_name]["xg"] += float(rec.get("xg_a") or 0.0)
            totals[ta_name]["xga"] += float(rec.get("xga_a") or 0.0)

    for info in totals.values():
        info["xg"] = round(info["xg"], 2)
        info["xga"] = round(info["xga"], 2)
    return totals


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
        print("[02_fetch_fpl_data] Offline mode — downstream will preserve last-good data")
        return stub

    try:
        bootstrap = http_get_json(f"{FPL_BASE}/bootstrap-static/")
        fixtures = http_get_json(f"{FPL_BASE}/fixtures/")
    except Exception as exc:  # noqa: BLE001
        existing = read_json(out_path)
        if existing and existing.get("live"):
            existing["fetch_failed"] = True
            existing["fetch_error"] = str(exc)
            write_json(out_path, existing)
            print(f"[02_fetch_fpl_data] Live FPL fetch failed ({exc}); preserving last-good cached payload")
            return existing
        print(f"[02_fetch_fpl_data] Live FPL fetch unavailable ({exc}); no cached payload available")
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
    season_label = format_season_label(detected_year)

    # Build immutable per-match Opta xG/xGA across ALL 20 clubs and ALL participating players
    match_xg = _update_match_xg_archive(season_label, teams, elements, fixtures)
    team_xg = _aggregate_team_xg_from_matches(teams, match_xg)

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
            time.sleep(0.2)
        except Exception as exc:  # noqa: BLE001
            print(f"[02_fetch_fpl_data] Skipping element-summary/{pid}: {exc}")

    payload = {
        "live": True,
        "fetch_failed": False,
        "season_year": detected_year,
        "season": season_label,
        "fetched_at": utc_now_iso(),
        "lfc_fpl_team_id": lfc_id,
        "teams": teams,
        "team_xg": team_xg,
        "match_xg": match_xg,
        "events": events,
        "lfc_players": lfc_players,
        "all_players_count": len(elements),
        "fixtures": fixtures,
        "element_summaries": element_summaries,
    }
    write_json(out_path, payload)
    print(
        f"[02_fetch_fpl_data] Live FPL fetch complete: {len(lfc_players)} LFC players, "
        f"{len(element_summaries)} match histories, {len(fixtures)} PL fixtures, "
        f"{len(match_xg)} per-match xG records"
    )
    return payload


if __name__ == "__main__":
    run()
