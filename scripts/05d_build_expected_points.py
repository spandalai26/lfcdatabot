"""05d_build_expected_points.py — E3: Per-match & cumulative Expected Points (xPts).

Output:
  - public/data/expected_points.json

Rules (per Enhancements spec E3):
  - Covers finished Liverpool Premier League matches only.
  - Calculates win/draw/loss probabilities from each match's Opta xG and xGA using the
    exact same Poisson method as the season simulation (`05_generate_projection.exact_poisson_probs`).
  - Never estimates xG from goals (P2): if a finished match lacks Opta xG during an outage,
    leaves xPts/verdict null and excludes it from the xPts total.
  - Uses three verdicts based on Poisson win-probability margin (±20 percentage points):
      - "Chances favoured Liverpool"
      - "Even"
      - "Chances favoured opponent"
  - Includes an optional context note per match: prefers manual overrides in
    `data/archive/match_notes_<season>.json` (keyed by `fixture_id`), otherwise auto-notes
    any red cards archived in `data/archive/fpl_match_xg_<season>.json`.
  - Includes the required one-line game-state caveat:
    "xG ignores game state. A team that leads early often stops creating."
"""

from __future__ import annotations

import importlib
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

proj_mod = importlib.import_module("05_generate_projection")

VERDICT_MARGIN_PP = 20.0
GAME_STATE_NOTE = "xG ignores game state. A team that leads early often stops creating."


def classify_verdict(win_pct: float, loss_pct: float) -> tuple[str, str]:
    """Return (verdict_label, verdict_code) using a symmetrical Poisson probability margin."""
    edge = win_pct - loss_pct
    if edge >= VERDICT_MARGIN_PP:
        return "Chances favoured Liverpool", "lfc"
    if edge <= -VERDICT_MARGIN_PP:
        return "Chances favoured opponent", "opp"
    return "Even", "even"


def _auto_red_card_note(opponent: str, rc_lfc: int, rc_opp: int) -> str | None:
    parts: list[str] = []
    if rc_lfc == 1:
        parts.append("Liverpool red card")
    elif rc_lfc > 1:
        parts.append(f"Liverpool {rc_lfc} red cards")
    if rc_opp == 1:
        parts.append(f"{opponent} red card")
    elif rc_opp > 1:
        parts.append(f"{opponent} {rc_opp} red cards")
    return "; ".join(parts) if parts else None


def run() -> dict[str, Any]:
    matches_data = read_json(PUBLIC_DATA_DIR / "matches.json", {}) or {}
    season_label = matches_data.get("season") or format_season_label(get_season_start_year())
    slug = season_label.replace("-", "_")

    xg_archive_doc = read_json(ARCHIVE_DIR / f"fpl_match_xg_{slug}.json", {}) or {}
    xg_archive = xg_archive_doc.get("fixtures") or {}

    notes_doc = read_json(ARCHIVE_DIR / f"match_notes_{slug}.json", {}) or {}
    manual_notes: dict[str, str] = notes_doc.get("notes") or {}

    all_matches = matches_data.get("matches") or []
    pl_finished = [
        m for m in all_matches if m.get("competition_code") == "PL" and m.get("status") == "FINISHED"
    ]
    pl_finished.sort(key=lambda m: (m.get("date") or "9999-99-99", int(m.get("matchday") or 0), int(m.get("fixture_id") or 0)))

    rows: list[dict[str, Any]] = []
    cum_actual = 0
    cum_actual_xg = 0
    cum_xpts = 0.0
    xg_count = 0
    verdict_counts = {"lfc": 0, "even": 0, "opp": 0}

    for idx, m in enumerate(pl_finished, start=1):
        fid = m.get("fixture_id")
        fid_s = str(fid) if fid is not None else ""
        is_home = m.get("home_away") == "H"
        opponent = m.get("opponent") or ""
        pts = int(m.get("points") or 0)
        cum_actual += pts

        xg = m.get("xg")
        xga = m.get("xga")
        has_xg = xg is not None and xga is not None

        arch = xg_archive.get(fid_s) or {}
        rc_h = int(arch.get("red_cards_h") or 0)
        rc_a = int(arch.get("red_cards_a") or 0)
        rc_lfc = rc_h if is_home else rc_a
        rc_opp = rc_a if is_home else rc_h

        manual_note = (manual_notes.get(fid_s) or "").strip() if fid_s else ""
        note = manual_note or _auto_red_card_note(opponent, rc_lfc, rc_opp)

        if has_xg:
            xg_f = round(float(xg), 2)
            xga_f = round(float(xga), 2)
            p_win, p_draw, p_loss = proj_mod.exact_poisson_probs(xg_f, xga_f)
            xpts_val = (3.0 * p_win + p_draw) / 100.0
            verdict, v_code = classify_verdict(p_win, p_loss)

            xg_count += 1
            cum_actual_xg += pts
            cum_xpts += xpts_val
            verdict_counts[v_code] += 1

            row = {
                "fixture_id": fid,
                "matchday": int(m.get("matchday") or 0),
                "pl_game_number": int(m.get("pl_game_number") or idx),
                "date": m.get("date") or "",
                "opponent": opponent,
                "venue": m.get("venue") or ("Home" if is_home else "Away"),
                "home_away": "H" if is_home else "A",
                "gf": int(m.get("gf") or 0),
                "ga": int(m.get("ga") or 0),
                "result": m.get("result"),
                "points": pts,
                "xg": xg_f,
                "xga": xga_f,
                "xgd": round(xg_f - xga_f, 2),
                "win_pct": p_win,
                "draw_pct": p_draw,
                "loss_pct": p_loss,
                "xpts": round(xpts_val, 2),
                "pts_minus_xpts": round(pts - xpts_val, 2),
                "cum_points": cum_actual,
                "cum_points_xg_scope": cum_actual_xg,
                "cum_xpts": round(cum_xpts, 2),
                "verdict": verdict,
                "verdict_code": v_code,
                "red_cards_lfc": rc_lfc,
                "red_cards_opp": rc_opp,
                "note": note,
            }
        else:
            row = {
                "fixture_id": fid,
                "matchday": int(m.get("matchday") or 0),
                "pl_game_number": int(m.get("pl_game_number") or idx),
                "date": m.get("date") or "",
                "opponent": opponent,
                "venue": m.get("venue") or ("Home" if is_home else "Away"),
                "home_away": "H" if is_home else "A",
                "gf": int(m.get("gf") or 0),
                "ga": int(m.get("ga") or 0),
                "result": m.get("result"),
                "points": pts,
                "xg": None,
                "xga": None,
                "xgd": None,
                "win_pct": None,
                "draw_pct": None,
                "loss_pct": None,
                "xpts": None,
                "pts_minus_xpts": None,
                "cum_points": cum_actual,
                "cum_points_xg_scope": None,
                "cum_xpts": None,
                "verdict": None,
                "verdict_code": None,
                "red_cards_lfc": rc_lfc,
                "red_cards_opp": rc_opp,
                "note": note,
            }
        rows.append(row)

    exp_1dec = round(cum_xpts, 1)
    pts_diff = round(cum_actual_xg - cum_xpts, 1)

    payload: dict[str, Any] = {
        "season": season_label,
        "updated_at": utc_now_iso(),
        "model_version": proj_mod.MODEL_VERSION,
        "matches_played": len(pl_finished),
        "matches_with_xg": xg_count,
        "actual_points": cum_actual,
        "actual_points_xg_scope": cum_actual_xg,
        "expected_points": exp_1dec,
        "expected_points_exact": round(cum_xpts, 2),
        "points_diff": pts_diff,
        "verdict_margin_pp": VERDICT_MARGIN_PP,
        "verdict_counts": verdict_counts,
        "game_state_note": GAME_STATE_NOTE,
        "matches": rows,
    }

    write_json(PUBLIC_DATA_DIR / "expected_points.json", payload)
    print(
        f"[05d_build_expected_points] {len(pl_finished)} PL matches ({xg_count} with xG) | "
        f"Expected {exp_1dec} xPts vs {cum_actual_xg} actual ({pts_diff:+.1f}) | "
        f"Verdicts: LFC={verdict_counts['lfc']}, Even={verdict_counts['even']}, Opp={verdict_counts['opp']}"
    )
    return payload


if __name__ == "__main__":
    run()
