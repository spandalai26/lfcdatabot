"""05e_build_top4_race.py — E4: Top-4 race tracker & append-only Top-4 odds history.

Outputs:
  - data/archive/top4_history_<season>.json  (append-only history archive)
  - public/data/top4_race.json               (frontend dataset for #/matches & Home teaser)

Rules (per Enhancements spec E4):
  - Consumes all-20 club Top-4 odds from `public/data/projection.json` (`club_projections`),
    whose probabilities sum to 400% within rounding.
  - Maintains an append-only history archive in `data/archive/top4_history_<season>.json`:
      * First valid run records a starting point.
      * Subsequent runs append at most ONE point per UTC calendar day, ONLY when a Premier
        League result has changed the table (`table_signature` differs from the last point).
      * Never adds a point while the projection or standings are stale.
      * Stores `model_version` and `matchday` with every point so version changes can be
        marked on the chart and changes are compared against the last point before the
        current gameweek.
  - If `model_version` differs between the current state and the comparison point, reports
    `change_status = "model_updated"` instead of a numeric point shift.
  - Treats shifts within ±2.0 percentage points as within 3,000-trial simulation noise
    (never describes small moves as a rise or fall).
  - Rivals table shows clubs with a realistic Top-4 chance (5% to 95%) and always includes Liverpool.
  - Lists dates of Liverpool's remaining Premier League matches against those rivals.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from config import (
    ARCHIVE_DIR,
    PUBLIC_DATA_DIR,
    format_season_label,
    get_season_start_year,
    normalize_team_name,
    read_json,
    write_json,
)

NOISE_THRESHOLD_PP = 2.0
RIVAL_MIN_PCT = 5.0
RIVAL_MAX_PCT = 95.0


def _table_signature(standings: list[dict[str, Any]]) -> str:
    """Deterministic fingerprint of the current Premier League table state."""
    canonical = sorted(
        (
            normalize_team_name(r.get("team", "")),
            int(r.get("played") or 0),
            int(r.get("points") or 0),
            int(r.get("gd") or 0),
            int(r.get("gf") or 0),
        )
        for r in standings
    )
    raw = json.dumps(canonical, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:12]


def _write_if_changed(path, payload: dict[str, Any]) -> bool:
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


def _point_matchday(pt: dict[str, Any]) -> int:
    if pt.get("matchday") is not None:
        return int(pt["matchday"])
    return int(pt.get("lfc_played") or 0)


def _find_comparison_point(
    history: list[dict[str, Any]],
    current_matchday: int,
) -> dict[str, Any] | None:
    """Return the last history point recorded BEFORE the current gameweek.

    This prevents a multi-day climb across several matches in one gameweek (or across
    multiple days) from being split into tiny daily steps that each look 'Steady'.
    Falls back to the earliest point if tracking began mid-gameweek and >=2 points exist.
    """
    if len(history) < 2:
        return None
    prior_gw = [pt for pt in history[:-1] if _point_matchday(pt) < current_matchday]
    if prior_gw:
        return prior_gw[-1]
    return history[0]


def _classify_change(
    cur_top4: float,
    cur_model_version: str,
    baseline_pt: dict[str, Any] | None,
) -> tuple[float | None, str, str]:
    if baseline_pt is None:
        return None, "baseline", "Tracking started · updates after matchdays"

    prev_version = str(baseline_pt.get("model_version") or "")
    if cur_model_version and prev_version and cur_model_version != prev_version:
        return None, "model_updated", f"Model updated ({cur_model_version})"

    change_pp = round(cur_top4 - float(baseline_pt["lfc_top4_pct"]), 1)
    prev_gw = _point_matchday(baseline_pt)
    ref_label = f"GW{prev_gw}" if prev_gw > 0 else str(baseline_pt.get("date") or "previous")

    if abs(change_pp) <= NOISE_THRESHOLD_PP:
        sign = "+" if change_pp > 0 else ""
        return change_pp, "steady", f"{sign}{change_pp:.1f} pts since {ref_label} (within ±2 pt sim noise)"
    if change_pp > NOISE_THRESHOLD_PP:
        return change_pp, "up", f"+{change_pp:.1f} pts since {ref_label}"
    return change_pp, "down", f"{change_pp:.1f} pts since {ref_label}"


def _format_list_english(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + f" and {items[-1]}"


def _build_run_in_note(remaining_rival_matches: list[dict[str, Any]]) -> str | None:
    """Summarize if Liverpool finish the season with a dense run of Top-4 rivals (GW33-38)."""
    final_six = [m for m in remaining_rival_matches if 33 <= int(m.get("matchday") or 0) <= 38]
    final_six.sort(key=lambda m: (int(m.get("matchday") or 0), m.get("date") or ""))
    opps = [m["opponent"] for m in final_six]
    if len(opps) == 6:
        return f"Liverpool play a top-4 rival in each of the last six gameweeks: {_format_list_english(opps)}."
    if len(opps) >= 4:
        return f"Liverpool face a top-4 rival in {len(opps)} of their final six gameweeks: {_format_list_english(opps)}."
    return None


def run(now_override: datetime | None = None) -> dict[str, Any]:
    pl_data = read_json(PUBLIC_DATA_DIR / "pl_standings.json", {}) or {}
    proj_data = read_json(PUBLIC_DATA_DIR / "projection.json", {}) or {}
    matches_data = read_json(PUBLIC_DATA_DIR / "matches.json", {}) or {}

    standings = pl_data.get("standings") or []
    club_projs = proj_data.get("club_projections") or []
    season_label = pl_data.get("season") or proj_data.get("season") or format_season_label(get_season_start_year())
    slug = season_label.replace("-", "_")
    archive_path = ARCHIVE_DIR / f"top4_history_{slug}.json"
    public_path = PUBLIC_DATA_DIR / "top4_race.json"

    now_utc = (now_override or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = now_utc.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    today_utc = now_utc.strftime("%Y-%m-%d")

    archive_doc = read_json(archive_path) or {
        "season": season_label,
        "tracking_started_at": now_iso,
        "updated_at": now_iso,
        "points": [],
    }
    history: list[dict[str, Any]] = list(archive_doc.get("points") or [])

    lfc_row = next((r for r in standings if r.get("is_lfc")), None)
    lfc_proj = next((c for c in club_projs if c.get("is_lfc")), None)

    is_stale = (
        bool(proj_data.get("stale"))
        or bool(pl_data.get("stale"))
        or not bool((proj_data.get("model_meta") or {}).get("schedule_integrity_verified"))
    )

    sig = _table_signature(standings) if standings else ""
    total_pl_matches_played = sum(int(r.get("played") or 0) for r in standings) // 2 if standings else 0
    current_matchday = max((int(r.get("played") or 0) for r in standings), default=0)

    # Backfill matchday field on legacy starting point if missing (without altering odds/date)
    archive_modified = False
    for pt in history:
        if pt.get("matchday") is None:
            pt["matchday"] = int(pt.get("lfc_played") or current_matchday)
            archive_modified = True

    appended = False
    if not is_stale and lfc_row and club_projs:
        lfc_top4_now = float(proj_data.get("top4_pct") if proj_data.get("top4_pct") is not None else lfc_proj["top4_pct"])
        lfc_title_now = float(proj_data.get("title_pct") if proj_data.get("title_pct") is not None else lfc_proj["title_pct"])
        lfc_pts_proj = float(
            proj_data.get("projected_points") if proj_data.get("projected_points") is not None else lfc_proj["projected_points"]
        )

        new_point = {
            "date": today_utc,
            "recorded_at": now_iso,
            "model_version": proj_data.get("model_version", ""),
            "matchday": current_matchday,
            "lfc_position": int(lfc_row["position"]),
            "lfc_played": int(lfc_row["played"]),
            "lfc_points": int(lfc_row["points"]),
            "lfc_top4_pct": round(lfc_top4_now, 1),
            "lfc_title_pct": round(lfc_title_now, 1),
            "lfc_projected_points": round(lfc_pts_proj, 1),
            "total_pl_matches_played": total_pl_matches_played,
            "table_signature": sig,
        }

        if not history:
            history.append(new_point)
            appended = True
        else:
            last_pt = history[-1]
            last_date = str(last_pt.get("date") or "")
            last_sig = str(last_pt.get("table_signature") or "")
            if sig != last_sig:
                if today_utc > last_date:
                    history.append(new_point)
                    appended = True
                elif today_utc == last_date:
                    # Same UTC day + later kickoff changed the table -> update today's single daily point
                    # (prior days are never modified)
                    history[-1] = new_point
                    appended = True

        if appended or archive_modified:
            archive_doc["season"] = season_label
            archive_doc["points"] = history
            if appended:
                archive_doc["updated_at"] = now_iso
            _write_if_changed(archive_path, archive_doc)
    elif archive_modified or not archive_path.exists():
        archive_doc["season"] = season_label
        archive_doc["points"] = history
        _write_if_changed(archive_path, archive_doc)

    # Identify model_version transitions across history points
    version_changes: list[dict[str, Any]] = []
    for idx in range(1, len(history)):
        prev_v = history[idx - 1].get("model_version")
        cur_v = history[idx].get("model_version")
        if cur_v and prev_v and cur_v != prev_v:
            version_changes.append(
                {
                    "date": history[idx]["date"],
                    "from_version": prev_v,
                    "to_version": cur_v,
                }
            )

    # Compare against the last point BEFORE the current gameweek (and guard against model version changes)
    cur_top4 = float(
        proj_data.get("top4_pct")
        if proj_data.get("top4_pct") is not None
        else (history[-1]["lfc_top4_pct"] if history else 0.0)
    )
    cur_version = str(proj_data.get("model_version") or (history[-1].get("model_version") if history else ""))
    baseline_pt = _find_comparison_point(history, current_matchday)
    change_pp, change_status, change_label = _classify_change(cur_top4, cur_version, baseline_pt)

    # Rivals table: clubs with realistic Top-4 chance (5% to 95%), always including Liverpool
    rivals = [
        c
        for c in club_projs
        if c.get("is_lfc") or (RIVAL_MIN_PCT <= float(c.get("top4_pct") or 0.0) <= RIVAL_MAX_PCT)
    ]
    rivals.sort(key=lambda c: (-float(c["top4_pct"]), -float(c["projected_points"]), int(c["position"])))

    locked_above = [
        {"team": c["team"], "top4_pct": c["top4_pct"], "points": c["points"], "position": c["position"]}
        for c in club_projs
        if not c.get("is_lfc") and float(c.get("top4_pct") or 0.0) > RIVAL_MAX_PCT
    ]
    below_cutoff_count = sum(
        1 for c in club_projs if not c.get("is_lfc") and float(c.get("top4_pct") or 0.0) < RIVAL_MIN_PCT
    )

    rival_lookup = {normalize_team_name(c["team"]): c for c in rivals if not c.get("is_lfc")}

    # Remaining Liverpool PL head-to-head fixtures against those Top-4 rivals
    remaining_rival_matches: list[dict[str, Any]] = []
    for m in matches_data.get("matches") or []:
        if m.get("competition_code") != "PL" or m.get("status") == "FINISHED":
            continue
        opp = normalize_team_name(m.get("opponent", ""))
        if opp not in rival_lookup:
            continue
        rc = rival_lookup[opp]
        remaining_rival_matches.append(
            {
                "fixture_id": m.get("fixture_id"),
                "matchday": m.get("matchday"),
                "date": m.get("date") or "",
                "kickoff_time": m.get("utc_date") or "",
                "opponent": opp,
                "venue": m.get("venue") or ("Home" if m.get("home_away") == "H" else "Away"),
                "home_away": m.get("home_away") or "H",
                "difficulty": m.get("difficulty"),
                "opponent_position": rc.get("position"),
                "opponent_points": rc.get("points"),
                "opponent_top4_pct": rc.get("top4_pct"),
            }
        )
    remaining_rival_matches.sort(key=lambda x: (x["kickoff_time"] or x["date"] or "9999-99-99", int(x["fixture_id"] or 0)))

    run_in_note = _build_run_in_note(remaining_rival_matches)
    all_top4_sum = round(sum(float(c.get("top4_pct") or 0.0) for c in club_projs), 1)

    payload: dict[str, Any] = {
        "season": season_label,
        "updated_at": now_iso,
        "model_version": cur_version,
        "stale": bool(proj_data.get("stale")),
        "stale_since": proj_data.get("stale_since"),
        "stale_reason": proj_data.get("stale_reason"),
        "trials": proj_data.get("trials", 3000),
        "noise_threshold_pp": NOISE_THRESHOLD_PP,
        "rival_range_pct": [RIVAL_MIN_PCT, RIVAL_MAX_PCT],
        "all_clubs_count": len(club_projs),
        "all_clubs_top4_sum": all_top4_sum,
        "current": {
            "lfc_top4_pct": round(cur_top4, 1),
            "lfc_position": int(lfc_row["position"]) if lfc_row else None,
            "lfc_played": int(lfc_row["played"]) if lfc_row else None,
            "lfc_points": int(lfc_row["points"]) if lfc_row else None,
            "lfc_projected_points": float(lfc_proj["projected_points"]) if lfc_proj else None,
            "matchday": current_matchday,
            "previous_date": baseline_pt["date"] if baseline_pt else None,
            "previous_matchday": _point_matchday(baseline_pt) if baseline_pt else None,
            "previous_top4_pct": float(baseline_pt["lfc_top4_pct"]) if baseline_pt else None,
            "change_pp": change_pp,
            "change_status": change_status,
            "change_label": change_label,
        },
        "history": history,
        "version_changes": version_changes,
        "rivals": rivals,
        "locked_above": locked_above,
        "below_cutoff_count": below_cutoff_count,
        "remaining_rival_matches": remaining_rival_matches,
        "run_in_note": run_in_note,
        "tv_schedule_note": "Dates are provisional and may move for television broadcasts.",
        "all_clubs": club_projs,
    }

    write_json(public_path, payload)
    print(
        f"[05e_build_top4_race] LFC Top-4={cur_top4:.1f}% ({change_status}) | "
        f"20-club sum={all_top4_sum:.1f}% | History={len(history)} pts (appended={appended}) | "
        f"Rivals(5-95%)={len(rivals)} | Remaining rival matches={len(remaining_rival_matches)}"
    )
    return payload


if __name__ == "__main__":
    run()
