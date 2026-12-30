"""05b_update_prediction_log.py — E1: Honest pre-kickoff prediction log for Premier League matches.

Rules (per Enhancements spec E1):
  - Uses the EXACT same ratings, league avg goals, home advantage, and model_version as `05_generate_projection.py`.
  - Stores for each fixture: fixture_id, kickoff_time, teams, win/draw/loss probabilities (summing to 100.0%),
    expected goals for both sides, logged_at, and model_version.
  - Refreshes open pre-kickoff entries on every run until kickoff, then locks them immutably.
  - Never creates or edits predictions after kickoff; if a tracked match passes kickoff without an entry,
    records it as `status: "missed"`.
  - If a match is postponed (kickoff cleared or rescheduled into the future without having started),
    reopens the entry under the exact same `fixture_id`.
  - Skips logging new/updated pre-kickoff entries whenever `projection.json` is stale.
  - Logs ALL Premier League matches in `data/archive/prediction_log_<season>.json` (for E5 calibration),
    and publishes Liverpool's matches ONLY to `public/data/prediction_log.json`.
"""

from __future__ import annotations

import importlib
import json
from datetime import datetime, timezone
from typing import Any

from config import (
    ARCHIVE_DIR,
    PUBLIC_DATA_DIR,
    RAW_DIR,
    format_season_label,
    get_season_start_year,
    normalize_team_name,
    read_json,
    utc_now_iso,
    write_json,
)

proj_mod = importlib.import_module("05_generate_projection")


def _parse_utc(iso_str: str | None) -> datetime | None:
    if not iso_str:
        return None
    s = str(iso_str).strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _write_if_changed(path, payload: dict[str, Any]) -> bool:
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


def _build_public_payload(archive_doc: dict[str, Any]) -> dict[str, Any]:
    """Filter background all-league prediction log down to Liverpool's Premier League matches only."""
    lfc_entries = [
        entry
        for entry in (archive_doc.get("entries") or {}).values()
        if entry.get("is_lfc")
    ]
    lfc_entries.sort(key=lambda e: (e.get("kickoff_time") or "9999-99-99", int(e.get("fixture_id") or 0)))

    locked_count = sum(1 for e in lfc_entries if e.get("status") == "locked")
    open_count = sum(1 for e in lfc_entries if e.get("status") == "open")
    missed_count = sum(1 for e in lfc_entries if e.get("status") == "missed")

    return {
        "season": archive_doc.get("season", ""),
        "model_version": archive_doc.get("model_version", proj_mod.MODEL_VERSION),
        "tracking_started_at": archive_doc.get("tracking_started_at"),
        "updated_at": archive_doc.get("updated_at"),
        "counts": {
            "total": len(lfc_entries),
            "open": open_count,
            "locked": locked_count,
            "missed": missed_count,
        },
        "entries": lfc_entries,
    }


def run(now_override: datetime | None = None) -> dict[str, Any]:
    pl_data = read_json(PUBLIC_DATA_DIR / "pl_standings.json", {}) or {}
    proj_data = read_json(PUBLIC_DATA_DIR / "projection.json", {}) or {}
    fpl_raw = read_json(RAW_DIR / "fpl_raw.json", {}) or {}

    standings = pl_data.get("standings") or []
    season_label = pl_data.get("season") or format_season_label(get_season_start_year())
    slug = season_label.replace("-", "_")
    archive_path = ARCHIVE_DIR / f"prediction_log_{slug}.json"
    public_path = PUBLIC_DATA_DIR / "prediction_log.json"

    now_utc = (now_override or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = now_utc.replace(microsecond=0).isoformat().replace("+00:00", "Z")

    archive_doc = read_json(archive_path) or {
        "season": season_label,
        "model_version": proj_mod.MODEL_VERSION,
        "tracking_started_at": now_iso,
        "updated_at": now_iso,
        "entries": {},
    }
    tracking_started_dt = _parse_utc(archive_doc.get("tracking_started_at")) or now_utc
    entries: dict[str, dict[str, Any]] = dict(archive_doc.get("entries") or {})

    fpl_live = bool(fpl_raw.get("live")) and not bool(fpl_raw.get("fetch_failed"))
    fixtures = fpl_raw.get("fixtures") or []
    proj_stale = bool(proj_data.get("stale")) or not bool(
        (proj_data.get("model_meta") or {}).get("schedule_integrity_verified")
    )

    if not fpl_live or not fixtures or not standings:
        print("[05b_update_prediction_log] Skipped — FPL fixtures or PL standings unavailable (existing log preserved)")
        if archive_path.exists():
            _write_if_changed(public_path, _build_public_payload(archive_doc))
        return archive_doc

    teams_by_id = {int(t["id"]): normalize_team_name(t.get("name", "")) for t in fpl_raw.get("teams") or []}
    valid_teams = {r["team"] for r in standings}

    # Build ratings ONLY if projection is fresh (skip logging when projection is stale!)
    ratings: dict[str, tuple[float, float, float, float]] = {}
    avg_gpg = 1.4
    if not proj_stale:
        ratings, avg_gpg, _ = proj_mod._build_pl_ratings(standings, fpl_raw)

    locked_now = 0
    refreshed_now = 0
    reopened_now = 0
    missed_now = 0
    changed_any = False

    for fx in fixtures:
        fid = fx.get("id")
        if fid is None:
            continue
        fid_int = int(fid)
        fid_s = str(fid_int)

        home_team = teams_by_id.get(int(fx.get("team_h") or 0), "")
        away_team = teams_by_id.get(int(fx.get("team_a") or 0), "")
        if home_team not in valid_teams or away_team not in valid_teams or home_team == away_team:
            continue

        is_lfc = home_team == "Liverpool" or away_team == "Liverpool"
        lfc_venue = "H" if home_team == "Liverpool" else ("A" if away_team == "Liverpool" else None)
        gw = int(fx.get("event")) if fx.get("event") is not None else None
        kickoff_raw = fx.get("kickoff_time")
        kickoff_dt = _parse_utc(kickoff_raw)

        fx_started_flag = bool(fx.get("started") or fx.get("finished") or fx.get("finished_provisional"))
        kickoff_passed = fx_started_flag or (kickoff_dt is not None and now_utc >= kickoff_dt)

        prev = entries.get(fid_s)

        # 1. Postponement handling: reopen under the SAME fixture_id if match has NOT started/finished
        #    and either its kickoff was cleared (TBD) or rescheduled into the future!
        if prev is not None and not fx_started_flag:
            if kickoff_dt is None:
                if prev.get("status") != "postponed":
                    updated_post = dict(prev)
                    updated_post["status"] = "postponed"
                    updated_post["locked"] = False
                    updated_post["locked_at"] = None
                    updated_post["kickoff_time"] = None
                    updated_post["gameweek"] = gw
                    updated_post["postponed_from_kickoff"] = prev.get("kickoff_time")
                    entries[fid_s] = updated_post
                    reopened_now += 1
                    changed_any = True
                continue

            if kickoff_dt > now_utc and (prev.get("locked") or prev.get("status") in ("locked", "missed", "postponed")):
                # Rescheduled to a new future kickoff — reopen under the same fixture_id!
                prev = dict(prev)
                prev["status"] = "open"
                prev["locked"] = False
                prev["locked_at"] = None
                prev["reopened_from_kickoff"] = prev.get("postponed_from_kickoff") or prev.get("kickoff_time")
                prev["kickoff_time"] = kickoff_raw
                prev["gameweek"] = gw
                entries[fid_s] = prev
                reopened_now += 1
                changed_any = True

        # 2. Match has kicked off (or finished): NEVER create/edit probabilities after kickoff!
        if kickoff_passed:
            if prev is not None:
                if prev.get("status") == "open":
                    # Lock existing pre-kickoff entry immutably without altering probabilities/xG/logged_at
                    locked_entry = dict(prev)
                    locked_entry["status"] = "locked"
                    locked_entry["locked"] = True
                    locked_entry["locked_at"] = now_iso
                    entries[fid_s] = locked_entry
                    locked_now += 1
                    changed_any = True
                # If already "locked" or "missed": leave 100% untouched!
                continue

            # No pre-kickoff entry exists: if this fixture kicked off AFTER E1 tracking began, record as missed
            if kickoff_dt is not None and kickoff_dt >= tracking_started_dt:
                entries[fid_s] = {
                    "fixture_id": fid_int,
                    "gameweek": gw,
                    "kickoff_time": kickoff_raw,
                    "home_team": home_team,
                    "away_team": away_team,
                    "is_lfc": is_lfc,
                    "lfc_venue": lfc_venue,
                    "home_win_pct": None,
                    "draw_pct": None,
                    "away_win_pct": None,
                    "expected_goals_home": None,
                    "expected_goals_away": None,
                    "logged_at": None,
                    "locked": True,
                    "locked_at": now_iso,
                    "status": "missed",
                    "model_version": None,
                }
                missed_now += 1
                changed_any = True
            continue

        # 3. Pre-kickoff match with a scheduled future kickoff_time:
        #    Skip logging/refreshing when projection is stale!
        if proj_stale or kickoff_dt is None:
            continue

        lam_h, lam_a = proj_mod.match_lambdas(ratings, avg_gpg, home_team, away_team)
        p_h, p_d, p_a = proj_mod.exact_poisson_probs(lam_h, lam_a)
        assert round(p_h + p_d + p_a, 1) == 100.0, f"Probabilities did not sum to 100%: {p_h}+{p_d}+{p_a}"

        new_entry: dict[str, Any] = {
            "fixture_id": fid_int,
            "gameweek": gw,
            "kickoff_time": kickoff_raw,
            "home_team": home_team,
            "away_team": away_team,
            "is_lfc": is_lfc,
            "lfc_venue": lfc_venue,
            "home_win_pct": p_h,
            "draw_pct": p_d,
            "away_win_pct": p_a,
            "expected_goals_home": round(lam_h, 2),
            "expected_goals_away": round(lam_a, 2),
            "logged_at": now_iso,
            "locked": False,
            "locked_at": None,
            "status": "open",
            "model_version": proj_mod.MODEL_VERSION,
        }
        if is_lfc:
            new_entry["lfc_win_pct"] = p_h if lfc_venue == "H" else p_a
            new_entry["lfc_draw_pct"] = p_d
            new_entry["lfc_loss_pct"] = p_a if lfc_venue == "H" else p_h
        if prev and prev.get("reopened_from_kickoff"):
            new_entry["reopened_from_kickoff"] = prev["reopened_from_kickoff"]

        entries[fid_s] = new_entry
        refreshed_now += 1
        changed_any = True

    if proj_stale:
        print(
            f"[05b_update_prediction_log] Projection is stale — skipped logging pre-kickoff predictions "
            f"(locked={locked_now}, reopened={reopened_now}, missed={missed_now})"
        )

    # Sort archive entries deterministically by kickoff_time then fixture_id
    sorted_entries = dict(
        sorted(entries.items(), key=lambda kv: (kv[1].get("kickoff_time") or "9999-99-99", int(kv[0])))
    )
    archive_doc["season"] = season_label
    archive_doc["model_version"] = proj_mod.MODEL_VERSION
    archive_doc["entries"] = sorted_entries
    if changed_any or not archive_path.exists():
        archive_doc["updated_at"] = now_iso

    _write_if_changed(archive_path, archive_doc)
    public_payload = _build_public_payload(archive_doc)
    _write_if_changed(public_path, public_payload)

    lfc_total = public_payload["counts"]["total"]
    print(
        f"[05b_update_prediction_log] Archive={len(sorted_entries)} PL fixtures | "
        f"Published={lfc_total} LFC fixtures | refreshed={refreshed_now}, locked={locked_now}, "
        f"reopened={reopened_now}, missed={missed_now}"
    )
    return public_payload


if __name__ == "__main__":
    run()
