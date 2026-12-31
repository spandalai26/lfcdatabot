"""05f_build_model_scorecard.py — E5: Honest pre-kickoff Model Scorecard.

Outputs:
  - data/archive/model_scorecard_league_<season>.json  (background all-league grading archive)
  - public/data/model_scorecard.json                   (public frontend scorecard for #/matches)

Rules (per Enhancements spec E5):
  - Grades ONLY entries locked BEFORE kickoff (`status == "locked"`, `locked == True`,
    valid probabilities, and `logged_at < kickoff_time`).
  - Takes results strictly from `public/data/matches.json` for Liverpool and from
    `data/archive/fpl_match_xg_<season>.json` for all other Premier League clubs,
    joined on `fixture_id`.
  - Evaluates multi-class Brier score (lower is better):
        Brier = (p_H - y_H)^2 + (p_D - y_D)^2 + (p_A - y_A)^2
    against a FROZEN league-wide baseline from the 173 Premier League matches played
    before tracking began: 72 home wins (41.6%), 52 draws (30.1%), 49 away wins (28.3%).
    These baseline rates are frozen so later results cannot influence them.
  - Flags Liverpool's record as "Too early to judge" until at least 10 matches are graded.
  - Keeps the all-league aggregate figure unpublished in `public/data/model_scorecard.json`
    until at least 100 league matches are graded (stored privately in `data/archive/` until then).
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from config import (
    ARCHIVE_DIR,
    PUBLIC_DATA_DIR,
    format_season_label,
    get_season_start_year,
    read_json,
    utc_now_iso,
    write_json,
)

# Frozen pre-tracking Premier League outcome counts (173 matches played before 30 Dec 2026)
BASELINE_SAMPLE_SIZE = 173
BASELINE_HOME_WINS = 72
BASELINE_DRAWS = 52
BASELINE_AWAY_WINS = 49
BASELINE_PROBS = (
    BASELINE_HOME_WINS / BASELINE_SAMPLE_SIZE,
    BASELINE_DRAWS / BASELINE_SAMPLE_SIZE,
    BASELINE_AWAY_WINS / BASELINE_SAMPLE_SIZE,
)

MIN_LFC_TO_JUDGE = 10
MIN_ALL_LEAGUE_TO_PUBLISH = 100
BRIER_SIG_NUMERATOR = 0.45  # Require gap >= 0.45 / sqrt(n) (~0.14 at 10 matches, ~0.10 at 20)


def _verdict_for_sample(
    graded_count: int,
    brier_diff: float | None,
    min_to_judge: int = MIN_LFC_TO_JUDGE,
) -> tuple[bool, float | None, str]:
    """Return (too_early, significance_threshold, verdict_label)."""
    if graded_count <= 0 or brier_diff is None:
        return True, None, "Too early to judge"
    threshold = round(BRIER_SIG_NUMERATOR / math.sqrt(graded_count), 3)
    if graded_count < min_to_judge:
        return True, threshold, "Too early to judge"
    if brier_diff <= -threshold:
        return False, threshold, "Lower error than baseline"
    if brier_diff >= threshold:
        return False, threshold, "Higher error than baseline"
    return False, threshold, "No clear difference yet"


def _summarize_by_version(
    graded: list[dict[str, Any]],
    min_to_judge: int = MIN_LFC_TO_JUDGE,
) -> list[dict[str, Any]]:
    """Compute separate Brier averages for each model_version in order of appearance."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for g in graded:
        ver = str(g.get("model_version") or "unknown")
        groups.setdefault(ver, []).append(g)

    out: list[dict[str, Any]] = []
    for ver, items in groups.items():
        m_brier, b_brier, diff = _summarize_graded(items)
        too_early, threshold, label = _verdict_for_sample(len(items), diff, min_to_judge)
        out.append(
            {
                "model_version": ver,
                "graded_count": len(items),
                "model_brier": m_brier,
                "baseline_brier": b_brier,
                "brier_diff": diff,
                "verdict_threshold": threshold,
                "too_early_to_judge": too_early,
                "verdict_label": label,
            }
        )
    return out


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


def _is_gradable_pre_kickoff(entry: dict[str, Any]) -> bool:
    """Return True ONLY if this prediction entry was locked with valid probabilities before kickoff."""
    if entry.get("status") != "locked" or not bool(entry.get("locked")):
        return False
    if (
        entry.get("home_win_pct") is None
        or entry.get("draw_pct") is None
        or entry.get("away_win_pct") is None
    ):
        return False
    logged_dt = _parse_utc(entry.get("logged_at"))
    kickoff_dt = _parse_utc(entry.get("kickoff_time"))
    if logged_dt is None or kickoff_dt is None:
        return False
    return logged_dt < kickoff_dt


def multiclass_brier(p_h: float, p_d: float, p_a: float, goals_h: int, goals_a: int) -> float:
    """Compute 3-outcome Brier score (0 = perfect, 0.667 = uniform 1/3 each, lower is better)."""
    y_h = 1.0 if goals_h > goals_a else 0.0
    y_d = 1.0 if goals_h == goals_a else 0.0
    y_a = 1.0 if goals_h < goals_a else 0.0
    return (p_h - y_h) ** 2 + (p_d - y_d) ** 2 + (p_a - y_a) ** 2


def _grade_entry(entry: dict[str, Any], goals_h: int, goals_a: int) -> dict[str, Any]:
    p_h = float(entry["home_win_pct"]) / 100.0
    p_d = float(entry["draw_pct"]) / 100.0
    p_a = float(entry["away_win_pct"]) / 100.0

    m_brier = multiclass_brier(p_h, p_d, p_a, goals_h, goals_a)
    b_brier = multiclass_brier(BASELINE_PROBS[0], BASELINE_PROBS[1], BASELINE_PROBS[2], goals_h, goals_a)

    if goals_h > goals_a:
        actual_outcome = "H"
        outcome_prob = float(entry["home_win_pct"])
    elif goals_h == goals_a:
        actual_outcome = "D"
        outcome_prob = float(entry["draw_pct"])
    else:
        actual_outcome = "A"
        outcome_prob = float(entry["away_win_pct"])

    return {
        "fixture_id": int(entry["fixture_id"]),
        "gameweek": entry.get("gameweek"),
        "kickoff_time": entry.get("kickoff_time") or "",
        "date": (entry.get("kickoff_time") or "")[:10],
        "home_team": entry.get("home_team") or "",
        "away_team": entry.get("away_team") or "",
        "is_lfc": bool(entry.get("is_lfc")),
        "goals_home": goals_h,
        "goals_away": goals_a,
        "actual_outcome": actual_outcome,
        "home_win_pct": float(entry["home_win_pct"]),
        "draw_pct": float(entry["draw_pct"]),
        "away_win_pct": float(entry["away_win_pct"]),
        "expected_goals_home": entry.get("expected_goals_home"),
        "expected_goals_away": entry.get("expected_goals_away"),
        "outcome_prob_pct": outcome_prob,
        "model_brier": round(m_brier, 3),
        "baseline_brier": round(b_brier, 3),
        "model_brier_exact": round(m_brier, 6),
        "baseline_brier_exact": round(b_brier, 6),
        "logged_at": entry.get("logged_at"),
        "locked_at": entry.get("locked_at"),
        "model_version": entry.get("model_version"),
    }


def _summarize_graded(graded: list[dict[str, Any]]) -> tuple[float | None, float | None, float | None]:
    if not graded:
        return None, None, None
    avg_m = sum(g["model_brier_exact"] for g in graded) / len(graded)
    avg_b = sum(g["baseline_brier_exact"] for g in graded) / len(graded)
    return round(avg_m, 3), round(avg_b, 3), round(avg_m - avg_b, 3)


def run() -> dict[str, Any]:
    matches_data = read_json(PUBLIC_DATA_DIR / "matches.json", {}) or {}
    lfc_pred_data = read_json(PUBLIC_DATA_DIR / "prediction_log.json", {}) or {}

    season_label = (
        lfc_pred_data.get("season")
        or matches_data.get("season")
        or format_season_label(get_season_start_year())
    )
    slug = season_label.replace("-", "_")

    all_pred_doc = read_json(ARCHIVE_DIR / f"prediction_log_{slug}.json", {}) or {}
    xg_archive_doc = read_json(ARCHIVE_DIR / f"fpl_match_xg_{slug}.json", {}) or {}
    xg_fixtures = xg_archive_doc.get("fixtures") or {}

    # 1. Index finished Liverpool Premier League results strictly from matches.json by fixture_id
    lfc_results_by_fid: dict[int, dict[str, Any]] = {}
    for m in matches_data.get("matches") or []:
        if (
            m.get("competition_code") == "PL"
            and m.get("status") == "FINISHED"
            and m.get("fixture_id") is not None
            and m.get("gf") is not None
            and m.get("ga") is not None
        ):
            lfc_results_by_fid[int(m["fixture_id"])] = m

    # 2. Grade Liverpool pre-kickoff locked predictions using matches.json results
    lfc_entries = lfc_pred_data.get("entries") or []
    lfc_graded: list[dict[str, Any]] = []
    lfc_missed = sum(1 for e in lfc_entries if e.get("status") == "missed")
    lfc_locked_pending = 0

    for entry in lfc_entries:
        if not _is_gradable_pre_kickoff(entry):
            continue
        fid = int(entry["fixture_id"])
        m = lfc_results_by_fid.get(fid)
        if not m:
            lfc_locked_pending += 1
            continue

        is_home = m.get("home_away") == "H"
        gf = int(m["gf"])
        ga = int(m["ga"])
        goals_h = gf if is_home else ga
        goals_a = ga if is_home else gf

        graded = _grade_entry(entry, goals_h, goals_a)
        graded["opponent"] = m.get("opponent") or (entry["away_team"] if is_home else entry["home_team"])
        graded["venue"] = m.get("venue") or ("Home" if is_home else "Away")
        graded["home_away"] = "H" if is_home else "A"
        graded["gf"] = gf
        graded["ga"] = ga
        graded["result"] = m.get("result") or ("W" if gf > ga else ("D" if gf == ga else "L"))
        graded["lfc_win_pct"] = float(
            entry.get("lfc_win_pct")
            if entry.get("lfc_win_pct") is not None
            else (entry["home_win_pct"] if is_home else entry["away_win_pct"])
        )
        graded["lfc_draw_pct"] = float(
            entry.get("lfc_draw_pct") if entry.get("lfc_draw_pct") is not None else entry["draw_pct"]
        )
        graded["lfc_loss_pct"] = float(
            entry.get("lfc_loss_pct")
            if entry.get("lfc_loss_pct") is not None
            else (entry["away_win_pct"] if is_home else entry["home_win_pct"])
        )
        exp_h = entry.get("expected_goals_home")
        exp_a = entry.get("expected_goals_away")
        graded["expected_goals_lfc"] = exp_h if is_home else exp_a
        graded["expected_goals_opp"] = exp_a if is_home else exp_h
        lfc_graded.append(graded)

    lfc_graded.sort(key=lambda g: (g["kickoff_time"] or g["date"] or "9999-99-99", g["fixture_id"]))
    lfc_model_brier, lfc_base_brier, lfc_brier_diff = _summarize_graded(lfc_graded)
    lfc_too_early, lfc_threshold, lfc_verdict = _verdict_for_sample(len(lfc_graded), lfc_brier_diff, MIN_LFC_TO_JUDGE)
    lfc_by_version = _summarize_by_version(lfc_graded, MIN_LFC_TO_JUDGE)

    # 3. Grade ALL Premier League locked predictions in background archive
    #    (Liverpool from matches.json; all other clubs from fpl_match_xg_<season>.json by fixture_id)
    all_entries = (all_pred_doc.get("entries") or {}).values()
    league_graded: list[dict[str, Any]] = []
    for entry in all_entries:
        if not _is_gradable_pre_kickoff(entry):
            continue
        fid = int(entry["fixture_id"])
        goals_h: int | None = None
        goals_a: int | None = None

        if entry.get("is_lfc") and fid in lfc_results_by_fid:
            m = lfc_results_by_fid[fid]
            is_home = m.get("home_away") == "H"
            goals_h = int(m["gf"]) if is_home else int(m["ga"])
            goals_a = int(m["ga"]) if is_home else int(m["gf"])
        else:
            rec = xg_fixtures.get(str(fid))
            if rec and rec.get("goals_h") is not None and rec.get("goals_a") is not None:
                goals_h = int(rec["goals_h"])
                goals_a = int(rec["goals_a"])

        if goals_h is None or goals_a is None:
            continue
        league_graded.append(_grade_entry(entry, goals_h, goals_a))

    league_graded.sort(key=lambda g: (g["kickoff_time"] or g["date"] or "9999-99-99", g["fixture_id"]))
    lg_model_brier, lg_base_brier, lg_brier_diff = _summarize_graded(league_graded)
    lg_by_version = _summarize_by_version(league_graded, MIN_ALL_LEAGUE_TO_PUBLISH)
    now_iso = utc_now_iso()

    baseline_meta = {
        "sample_size": BASELINE_SAMPLE_SIZE,
        "home_wins": BASELINE_HOME_WINS,
        "draws": BASELINE_DRAWS,
        "away_wins": BASELINE_AWAY_WINS,
        "home_win_pct": round(BASELINE_PROBS[0] * 100.0, 1),
        "draw_pct": round(BASELINE_PROBS[1] * 100.0, 1),
        "away_win_pct": round(BASELINE_PROBS[2] * 100.0, 1),
        "description": (
            f"Frozen league-wide outcome rates from the {BASELINE_SAMPLE_SIZE} Premier League matches "
            f"played before tracking began (41.6% home win, 30.1% draw, 28.3% away win)."
        ),
    }

    # Save background all-league grading archive (kept private until >= 100 graded!)
    league_archive_payload = {
        "season": season_label,
        "updated_at": now_iso,
        "model_version": lfc_pred_data.get("model_version") or all_pred_doc.get("model_version", ""),
        "baseline": baseline_meta,
        "graded_count": len(league_graded),
        "calibration_ready": len(league_graded) >= MIN_ALL_LEAGUE_TO_PUBLISH,
        "model_brier": lg_model_brier,
        "baseline_brier": lg_base_brier,
        "brier_diff": lg_brier_diff,
        "by_version": lg_by_version,
        "entries": league_graded,
    }
    write_json(ARCHIVE_DIR / f"model_scorecard_league_{slug}.json", league_archive_payload)

    # Publish public scorecard: NEVER expose all-league Brier score until >= 100 league matches are graded
    all_league_public = (
        {
            "graded_count": len(league_graded),
            "model_brier": lg_model_brier,
            "baseline_brier": lg_base_brier,
            "brier_diff": lg_brier_diff,
            "by_version": lg_by_version,
            "calibration_ready": True,
        }
        if len(league_graded) >= MIN_ALL_LEAGUE_TO_PUBLISH
        else None
    )

    public_payload: dict[str, Any] = {
        "season": season_label,
        "updated_at": now_iso,
        "model_version": lfc_pred_data.get("model_version") or all_pred_doc.get("model_version", ""),
        "tracking_started_at": lfc_pred_data.get("tracking_started_at"),
        "min_matches_to_judge": MIN_LFC_TO_JUDGE,
        "all_league_min_to_publish": MIN_ALL_LEAGUE_TO_PUBLISH,
        "baseline": baseline_meta,
        "record_note": (
            "This record covers Liverpool's last 21 league matches of the season, so treat it as "
            "an honest public record rather than proof of model accuracy."
        ),
        "brier_note": (
            "Brier score measures probability error across win, draw and loss (0.000 is perfect, "
            "0.667 is guessing one-third each; lower is better)."
        ),
        "liverpool": {
            "graded_count": len(lfc_graded),
            "missed_count": lfc_missed,
            "locked_pending_count": lfc_locked_pending,
            "too_early_to_judge": lfc_too_early,
            "verdict_threshold": lfc_threshold,
            "verdict_label": lfc_verdict,
            "model_brier": lfc_model_brier,
            "baseline_brier": lfc_base_brier,
            "brier_diff": lfc_brier_diff,
            "by_version": lfc_by_version,
            "entries": lfc_graded,
        },
        "all_league": all_league_public,
    }

    write_json(PUBLIC_DATA_DIR / "model_scorecard.json", public_payload)
    print(
        f"[05f_build_model_scorecard] LFC graded={len(lfc_graded)} "
        f"(model={lfc_model_brier}, baseline={lfc_base_brier}, verdict='{lfc_verdict}') | "
        f"Background league graded={len(league_graded)} "
        f"(model={lg_model_brier}, baseline={lg_base_brier}, published={all_league_public is not None})"
    )
    return public_payload


if __name__ == "__main__":
    run()
