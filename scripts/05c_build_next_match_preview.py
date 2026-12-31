"""05c_build_next_match_preview.py — E2: Next-match preview dataset for Liverpool FC.

Output:
  - public/data/next_match_preview.json

Rules (per Enhancements spec E2):
  - Covers Liverpool's immediate next fixture across all competitions.
  - If the next fixture is a cup or Champions League tie, publishes the fixture details
    and sets `is_pl = False` with an explicit note that the model covers Premier League
    matches only.
  - For Premier League matches, pulls win/draw/loss probabilities and expected goals
    directly from `public/data/prediction_log.json` joined by `fixture_id` so the preview
    and E1 log never disagree.
  - Computes the most likely exact scorelines from the same Poisson expected goals.
  - Computes last 5 Premier League results and last-5 xG difference for BOTH clubs from
    `pl_standings.json` and `data/archive/fpl_match_xg_<season>.json`.
  - Lists Liverpool's injured, suspended, and doubtful players from `squad.json`, and
    explicitly states that the model odds do not adjust for absences.
  - Includes "What is at stake" Top-4 odds after a win, draw, and loss directly from the
    grouped 3,000-trial simulation in `projection.json` (`next_pl_match_stakes`).
"""

from __future__ import annotations

import math
from typing import Any

from config import (
    ARCHIVE_DIR,
    PL_STADIUMS,
    PUBLIC_DATA_DIR,
    RAW_DIR,
    format_season_label,
    get_season_start_year,
    normalize_team_name,
    read_json,
    utc_now_iso,
    write_json,
)

ABSENCE_ORDER = {"s": 0, "i": 1, "d": 2}
ABSENCE_LABELS = {"s": "Suspended", "i": "Injured", "d": "Doubtful"}


def _top_poisson_scorelines(
    lam_h: float,
    lam_a: float,
    lfc_is_home: bool,
    top_n: int = 5,
    max_goals: int = 10,
) -> list[dict[str, Any]]:
    """Compute top-N most likely exact scorelines under independent Poisson(lam_h, lam_a)."""
    pmf_h = [math.exp(-lam_h) * (lam_h**k) / math.factorial(k) for k in range(max_goals + 1)]
    pmf_a = [math.exp(-lam_a) * (lam_a**k) / math.factorial(k) for k in range(max_goals + 1)]

    cells: list[tuple[float, int, int]] = []
    for gh, ph in enumerate(pmf_h):
        for ga, pa in enumerate(pmf_a):
            cells.append((ph * pa, gh, ga))
    cells.sort(key=lambda t: (-t[0], t[1] + t[2], t[1]))

    out: list[dict[str, Any]] = []
    for prob, gh, ga in cells[:top_n]:
        lfc_g = gh if lfc_is_home else ga
        opp_g = ga if lfc_is_home else gh
        outcome = "W" if lfc_g > opp_g else ("D" if lfc_g == opp_g else "L")
        out.append(
            {
                "home_goals": gh,
                "away_goals": ga,
                "lfc_goals": lfc_g,
                "opp_goals": opp_g,
                "score_home_away": f"{gh}-{ga}",
                "score_lfc_opp": f"{lfc_g}-{opp_g}",
                "outcome": outcome,
                "probability_pct": round(prob * 100.0, 1),
            }
        )
    return out


def _club_recent_form(
    team: str,
    pl_standings: list[dict[str, Any]],
    match_xg_archive: dict[str, dict[str, Any]],
    fpl_raw: dict[str, Any],
) -> dict[str, Any]:
    """Build last-5 PL results, last-5 xG/xGA/xGD, and table context for any Premier League club."""
    row = next((r for r in pl_standings if normalize_team_name(r.get("team", "")) == team), None)

    # Index finished FPL fixtures by fixture_id for exact scores when available
    fpl_scores: dict[int, tuple[int, int]] = {}
    if fpl_raw.get("live"):
        for fx in fpl_raw.get("fixtures") or []:
            if (fx.get("finished") or fx.get("finished_provisional")) and fx.get("team_h_score") is not None:
                fpl_scores[int(fx["id"])] = (int(fx["team_h_score"]), int(fx["team_a_score"]))

    xg_games: list[dict[str, Any]] = []
    for fid_s, rec in (match_xg_archive or {}).items():
        fid = int(rec.get("fixture_id") or fid_s)
        th = normalize_team_name(rec.get("team_h", ""))
        ta = normalize_team_name(rec.get("team_a", ""))
        if th != team and ta != team:
            continue
        is_home = th == team
        opp = ta if is_home else th
        xg = round(float(rec.get("xg_h" if is_home else "xg_a") or 0.0), 2)
        xga = round(float(rec.get("xga_h" if is_home else "xga_a") or 0.0), 2)
        score = fpl_scores.get(fid)
        gf = (score[0] if is_home else score[1]) if score else None
        ga = (score[1] if is_home else score[0]) if score else None
        res = ("W" if gf > ga else ("D" if gf == ga else "L")) if (gf is not None and ga is not None) else None
        xg_games.append(
            {
                "fixture_id": fid,
                "gameweek": int(rec.get("gw") or 0),
                "kickoff_time": rec.get("kickoff_time") or "",
                "opponent": opp,
                "home_away": "H" if is_home else "A",
                "gf": gf,
                "ga": ga,
                "result": res,
                "xg": xg,
                "xga": xga,
                "xgd": round(xg - xga, 2),
            }
        )

    xg_games.sort(key=lambda g: (g["kickoff_time"] or "9999-99-99", g["fixture_id"]))
    last5 = xg_games[-5:]

    last5_xg = round(sum(g["xg"] for g in last5), 2) if last5 else None
    last5_xga = round(sum(g["xga"] for g in last5), 2) if last5 else None
    last5_xgd = round(last5_xg - last5_xga, 2) if (last5_xg is not None and last5_xga is not None) else None

    # Prefer standings form string (already chronological oldest -> newest), fallback to derived results
    form_str = (row.get("form") if row else "") or "".join(g["result"] for g in last5 if g.get("result"))

    return {
        "team": team,
        "position": row.get("position") if row else None,
        "played": row.get("played") if row else None,
        "points": row.get("points") if row else None,
        "gd": row.get("gd") if row else None,
        "form": form_str,
        "last_5_count": len(last5),
        "last_5_xg": last5_xg,
        "last_5_xga": last5_xga,
        "last_5_xgd": last5_xgd,
        "last_5_matches": last5,
    }


def _extract_lfc_absences(squad_data: dict[str, Any]) -> dict[str, Any]:
    """Extract Liverpool's injured, suspended, and doubtful players from squad.json."""
    players = squad_data.get("players") or []
    absences: list[dict[str, Any]] = []
    for p in players:
        st = str(p.get("status") or "a").lower()
        if st not in ABSENCE_ORDER:
            continue
        absences.append(
            {
                "id": p.get("id"),
                "name": p.get("name") or p.get("web_name") or "",
                "web_name": p.get("web_name") or p.get("name") or "",
                "position": p.get("position") or "",
                "shirt_number": p.get("shirt_number"),
                "status": st,
                "status_label": ABSENCE_LABELS[st],
                "news": (p.get("news") or "").strip(),
                "minutes": int(p.get("minutes") or 0),
            }
        )

    absences.sort(key=lambda a: (ABSENCE_ORDER.get(a["status"], 9), -a["minutes"], a["name"]))
    counts = {
        "total": len(absences),
        "suspended": sum(1 for a in absences if a["status"] == "s"),
        "injured": sum(1 for a in absences if a["status"] == "i"),
        "doubtful": sum(1 for a in absences if a["status"] == "d"),
    }
    return {
        "counts": counts,
        "players": absences,
        "note": "Model odds and expected goals are team-level ratings and do not adjust for individual player absences.",
        "source": squad_data.get("source", "Official FPL API"),
        "stale": bool(squad_data.get("stale")),
    }


def run() -> dict[str, Any]:
    matches_data = read_json(PUBLIC_DATA_DIR / "matches.json", {}) or {}
    pl_data = read_json(PUBLIC_DATA_DIR / "pl_standings.json", {}) or {}
    proj_data = read_json(PUBLIC_DATA_DIR / "projection.json", {}) or {}
    pred_log_data = read_json(PUBLIC_DATA_DIR / "prediction_log.json", {}) or {}
    squad_data = read_json(PUBLIC_DATA_DIR / "squad.json", {}) or {}
    fpl_raw = read_json(RAW_DIR / "fpl_raw.json", {}) or {}

    season_label = pl_data.get("season") or matches_data.get("season") or format_season_label(get_season_start_year())
    slug = season_label.replace("-", "_")
    match_xg_doc = read_json(ARCHIVE_DIR / f"fpl_match_xg_{slug}.json", {}) or {}
    match_xg_archive = dict(match_xg_doc.get("fixtures") or {})

    pl_standings = pl_data.get("standings") or []
    all_matches = matches_data.get("matches") or []
    upcoming = [m for m in all_matches if m.get("status") != "FINISHED"]
    upcoming.sort(key=lambda m: (m.get("utc_date") or m.get("date") or "9999-99-99", m.get("id") or ""))

    absences = _extract_lfc_absences(squad_data)

    if not upcoming:
        payload: dict[str, Any] = {
            "season": season_label,
            "updated_at": utc_now_iso(),
            "has_next_match": False,
            "is_pl": False,
            "model_available": False,
            "model_note": "No upcoming fixtures scheduled for this season.",
            "fixture": None,
            "prediction": None,
            "scorelines": [],
            "form_comparison": None,
            "stakes": None,
            "absences": absences,
        }
        write_json(PUBLIC_DATA_DIR / "next_match_preview.json", payload)
        print("[05c_build_next_match_preview] No upcoming fixtures found")
        return payload

    nxt = upcoming[0]
    comp_code = nxt.get("competition_code") or ""
    is_pl = comp_code == "PL"
    is_home = nxt.get("home_away") == "H"
    opponent = normalize_team_name(nxt.get("opponent") or "")
    home_team = "Liverpool" if is_home else opponent
    away_team = opponent if is_home else "Liverpool"
    stadium = PL_STADIUMS.get(home_team, (None, None, None))[0] if is_pl else ("Anfield" if is_home else None)

    fixture_info: dict[str, Any] = {
        "id": nxt.get("id"),
        "fixture_id": nxt.get("fixture_id"),
        "competition": nxt.get("competition") or comp_code,
        "competition_code": comp_code,
        "matchday": nxt.get("matchday"),
        "round": nxt.get("round"),
        "date": nxt.get("date"),
        "kickoff_time": nxt.get("utc_date") or "",
        "home_team": home_team,
        "away_team": away_team,
        "opponent": opponent,
        "venue": nxt.get("venue") or ("Home" if is_home else "Away"),
        "lfc_venue": "H" if is_home else "A",
        "stadium": stadium,
        "difficulty": nxt.get("difficulty"),
    }

    # Non-PL fixture (Champions League / Carabao Cup / FA Cup): show fixture and state league-only rule
    if not is_pl:
        payload = {
            "season": season_label,
            "updated_at": utc_now_iso(),
            "has_next_match": True,
            "is_pl": False,
            "model_available": False,
            "model_note": "The prediction model covers Premier League matches only. No win/draw/loss odds or Top-4 stakes are generated for cup or Champions League ties.",
            "fixture": fixture_info,
            "prediction": None,
            "scorelines": [],
            "form_comparison": {
                "liverpool": _club_recent_form("Liverpool", pl_standings, match_xg_archive, fpl_raw),
                "opponent": None,
            },
            "stakes": None,
            "absences": absences,
        }
        write_json(PUBLIC_DATA_DIR / "next_match_preview.json", payload)
        print(
            f"[05c_build_next_match_preview] Next fixture is {comp_code} vs {opponent} — league-only model note published"
        )
        return payload

    # Premier League match: join with prediction_log.json strictly by fixture_id
    fid = nxt.get("fixture_id")
    log_entries = pred_log_data.get("entries") or []
    log_entry = next((e for e in log_entries if fid is not None and e.get("fixture_id") == fid), None)

    prediction_block: dict[str, Any] | None = None
    scorelines: list[dict[str, Any]] = []
    if log_entry and log_entry.get("home_win_pct") is not None:
        exp_h = float(log_entry["expected_goals_home"])
        exp_a = float(log_entry["expected_goals_away"])
        lfc_win = float(log_entry.get("lfc_win_pct") if log_entry.get("lfc_win_pct") is not None else (log_entry["home_win_pct"] if is_home else log_entry["away_win_pct"]))
        lfc_draw = float(log_entry.get("lfc_draw_pct") if log_entry.get("lfc_draw_pct") is not None else log_entry["draw_pct"])
        lfc_loss = float(log_entry.get("lfc_loss_pct") if log_entry.get("lfc_loss_pct") is not None else (log_entry["away_win_pct"] if is_home else log_entry["home_win_pct"]))

        prediction_block = {
            "fixture_id": fid,
            "home_win_pct": float(log_entry["home_win_pct"]),
            "draw_pct": float(log_entry["draw_pct"]),
            "away_win_pct": float(log_entry["away_win_pct"]),
            "lfc_win_pct": lfc_win,
            "lfc_draw_pct": lfc_draw,
            "lfc_loss_pct": lfc_loss,
            "expected_goals_home": round(exp_h, 2),
            "expected_goals_away": round(exp_a, 2),
            "expected_goals_lfc": round(exp_h if is_home else exp_a, 2),
            "expected_goals_opp": round(exp_a if is_home else exp_h, 2),
            "logged_at": log_entry.get("logged_at"),
            "status": log_entry.get("status"),
            "model_version": log_entry.get("model_version"),
            "from_prediction_log": True,
            "absence_disclaimer": "Odds and expected goals do not adjust for player absences.",
        }
        scorelines = _top_poisson_scorelines(exp_h, exp_a, lfc_is_home=is_home, top_n=5)

    # What is at stake: directly from projection.json grouped 3,000 trials (must match fixture_id!)
    raw_stakes = proj_data.get("next_pl_match_stakes")
    stakes_block: dict[str, Any] | None = None
    if raw_stakes and fid is not None and raw_stakes.get("fixture_id") == fid:
        stakes_block = dict(raw_stakes)
        stakes_block["trials"] = proj_data.get("trials", 3000)
        stakes_block["stale"] = bool(proj_data.get("stale"))
        stakes_block["stale_since"] = proj_data.get("stale_since")
        stakes_block["note"] = (
            f"Grouped from the existing {stakes_block['trials']:,} season simulations by this match's simulated result."
        )

    form_comparison = {
        "liverpool": _club_recent_form("Liverpool", pl_standings, match_xg_archive, fpl_raw),
        "opponent": _club_recent_form(opponent, pl_standings, match_xg_archive, fpl_raw),
    }

    payload = {
        "season": season_label,
        "updated_at": utc_now_iso(),
        "has_next_match": True,
        "is_pl": True,
        "model_available": prediction_block is not None,
        "model_note": "Odds and expected goals are team-level Poisson ratings and do not adjust for individual absences.",
        "stale": bool(proj_data.get("stale")),
        "stale_since": proj_data.get("stale_since"),
        "stale_reason": proj_data.get("stale_reason"),
        "fixture": fixture_info,
        "prediction": prediction_block,
        "scorelines": scorelines,
        "form_comparison": form_comparison,
        "stakes": stakes_block,
        "absences": absences,
    }

    write_json(PUBLIC_DATA_DIR / "next_match_preview.json", payload)
    print(
        f"[05c_build_next_match_preview] Built PL preview for #{fid} {home_team} vs {away_team} | "
        f"LFC W/D/L={prediction_block['lfc_win_pct']}/{prediction_block['lfc_draw_pct']}/{prediction_block['lfc_loss_pct']}% | "
        f"Top-4 stakes={stakes_block['top4_if_win'] if stakes_block else None}/"
        f"{stakes_block['top4_if_draw'] if stakes_block else None}/"
        f"{stakes_block['top4_if_loss'] if stakes_block else None}% | "
        f"Absences={absences['counts']['total']}"
    )
    return payload


if __name__ == "__main__":
    run()
