"""05c_build_next_match_preview.py — E2: Next-match preview dataset for Liverpool FC.

Output:
  - public/data/next_match_preview.json

Rules (per Enhancements spec E2):
  - Covers Liverpool's immediate next fixture across all competitions.
  - If the next fixture is a cup or Champions League tie, publishes that fixture at the top
    with an explicit note that the model covers Premier League matches only, AND also
    includes the next upcoming Premier League match with its odds, scorelines, form, and
    Top-4 stakes so odds never disappear during cup stretches.
  - For Premier League matches, pulls win/draw/loss probabilities and expected goals
    directly from `public/data/prediction_log.json` joined by `fixture_id` so the preview
    and E1 log never disagree.
  - Computes the most likely exact scorelines from the same Poisson expected goals.
  - Computes last 5 Premier League results and last-5 xG difference for BOTH clubs from
    `pl_standings.json` and `data/archive/fpl_match_xg_<season>.json` (which archives
    final scores alongside xG so scores stay intact during an FPL outage), and labels
    the exact gameweeks covered by the xG figures.
  - Lists Liverpool's injured, suspended, and doubtful players from `squad.json` (preserving
    its `stale` / `stale_since` metadata), and explicitly states that model odds do not
    adjust for absences.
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


def _format_gw_range(gws: list[int]) -> str:
    """Format a chronological list of gameweeks concisely (e.g. 'GW14-18' or 'GW14, 16-18')."""
    ordered = [g for g in gws if g]
    if not ordered:
        return ""
    uniq = sorted(set(ordered))
    if len(uniq) == 1:
        return f"GW{uniq[0]}"
    runs: list[tuple[int, int]] = []
    start = prev = uniq[0]
    for g in uniq[1:]:
        if g == prev + 1:
            prev = g
        else:
            runs.append((start, prev))
            start = prev = g
    runs.append((start, prev))
    parts = [f"{a}–{b}" if a != b else str(a) for a, b in runs]
    return f"GW{', '.join(parts)}"


def _build_fixture_info(match_obj: dict[str, Any]) -> dict[str, Any]:
    comp_code = match_obj.get("competition_code") or ""
    is_pl = comp_code == "PL"
    is_home = match_obj.get("home_away") == "H"
    opponent = normalize_team_name(match_obj.get("opponent") or "")
    home_team = "Liverpool" if is_home else opponent
    away_team = opponent if is_home else "Liverpool"
    stadium = PL_STADIUMS.get(home_team, (None, None, None))[0] if is_pl else ("Anfield" if is_home else None)

    return {
        "id": match_obj.get("id"),
        "fixture_id": match_obj.get("fixture_id"),
        "competition": match_obj.get("competition") or comp_code,
        "competition_code": comp_code,
        "matchday": match_obj.get("matchday"),
        "round": match_obj.get("round"),
        "date": match_obj.get("date"),
        "kickoff_time": match_obj.get("utc_date") or "",
        "home_team": home_team,
        "away_team": away_team,
        "opponent": opponent,
        "venue": match_obj.get("venue") or ("Home" if is_home else "Away"),
        "lfc_venue": "H" if is_home else "A",
        "stadium": stadium,
        "difficulty": match_obj.get("difficulty"),
    }


def _club_recent_form(
    team: str,
    pl_standings: list[dict[str, Any]],
    match_xg_archive: dict[str, dict[str, Any]],
    fpl_raw: dict[str, Any],
) -> dict[str, Any]:
    """Build last-5 PL results, last-5 xG/xGA/xGD, and coverage metadata for any PL club."""
    row = next((r for r in pl_standings if normalize_team_name(r.get("team", "")) == team), None)

    # Index finished FPL fixtures by fixture_id for scores when live
    fpl_scores: dict[int, tuple[int, int]] = {}
    if fpl_raw.get("live") and not fpl_raw.get("fetch_failed"):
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

        # Prefer archived final scores (always available even during an FPL outage), else live FPL
        score = fpl_scores.get(fid)
        if score is None and rec.get("goals_h") is not None and rec.get("goals_a") is not None:
            score = (int(rec["goals_h"]), int(rec["goals_a"]))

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

    gws = [g["gameweek"] for g in last5 if g.get("gameweek")]
    gw_range = _format_gw_range(gws)
    played_total = int(row.get("played") or 0) if row else len(xg_games)
    xg_matches_behind = max(0, played_total - len(xg_games))

    if gw_range and xg_matches_behind > 0:
        noun = "result" if xg_matches_behind == 1 else "results"
        xg_coverage_label = f"{gw_range} (excludes {xg_matches_behind} newer {noun})"
    elif gw_range:
        xg_coverage_label = gw_range
    else:
        xg_coverage_label = f"Last {len(last5)} matches" if last5 else ""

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
        "xg_from_gw": gws[0] if gws else None,
        "xg_through_gw": gws[-1] if gws else None,
        "xg_range_label": gw_range,
        "xg_games_archived": len(xg_games),
        "xg_matches_behind": xg_matches_behind,
        "xg_coverage_label": xg_coverage_label,
        "last_5_matches": last5,
    }


def _extract_lfc_absences(squad_data: dict[str, Any], lfc_played: int = 0) -> dict[str, Any]:
    """Extract Liverpool's injured, suspended, and doubtful players with E6 absence impact metrics."""
    players = squad_data.get("players") or []
    avail_minutes = max(1, int(lfc_played) * 90) if lfc_played > 0 else max(
        (int(p.get("minutes") or 0) for p in players), default=90
    )
    team_total_xgi = sum(float(p.get("xg") or 0.0) + float(p.get("xa") or 0.0) for p in players)

    absences: list[dict[str, Any]] = []
    out_xgi = 0.0
    doubtful_xgi = 0.0

    for p in players:
        st = str(p.get("status") or "a").lower()
        if st not in ABSENCE_ORDER:
            continue
        pos = str(p.get("position") or "").upper()
        is_def_or_gk = pos in ("DEF", "GKP")
        mins = int(p.get("minutes") or 0)
        min_share_pct = round((mins / avail_minutes) * 100.0, 1) if avail_minutes > 0 else 0.0
        xgi = round(float(p.get("xg") or 0.0) + float(p.get("xa") or 0.0), 2)
        xgi_share_pct = round((xgi / team_total_xgi) * 100.0, 1) if team_total_xgi > 0 else 0.0
        xgi_per_90 = None if is_def_or_gk else round(float(p.get("xgi_per_90") or 0.0), 2)

        if st in ("i", "s"):
            out_xgi += xgi
        elif st == "d":
            doubtful_xgi += xgi

        absences.append(
            {
                "id": p.get("id"),
                "name": p.get("name") or p.get("web_name") or "",
                "web_name": p.get("web_name") or p.get("name") or "",
                "position": pos,
                "shirt_number": p.get("shirt_number"),
                "status": st,
                "status_label": ABSENCE_LABELS[st],
                "news": (p.get("news") or "").strip(),
                "minutes": mins,
                "minutes_share_pct": min_share_pct,
                "xgi": xgi,
                "xgi_share_pct": xgi_share_pct,
                "xgi_per_90": xgi_per_90,
                "minutes_only": is_def_or_gk,
            }
        )

    absences.sort(key=lambda a: (ABSENCE_ORDER.get(a["status"], 9), -a["minutes"], a["name"]))
    counts = {
        "total": len(absences),
        "out": sum(1 for a in absences if a["status"] in ("i", "s")),
        "suspended": sum(1 for a in absences if a["status"] == "s"),
        "injured": sum(1 for a in absences if a["status"] == "i"),
        "doubtful": sum(1 for a in absences if a["status"] == "d"),
    }
    out_share = round((out_xgi / team_total_xgi) * 100.0, 1) if team_total_xgi > 0 else 0.0
    doubtful_share = round((doubtful_xgi / team_total_xgi) * 100.0, 1) if team_total_xgi > 0 else 0.0
    combined_share = round(((out_xgi + doubtful_xgi) / team_total_xgi) * 100.0, 1) if team_total_xgi > 0 else 0.0

    is_stale = bool(squad_data.get("stale"))
    stale_since = squad_data.get("stale_since") or (squad_data.get("updated_at") if is_stale else None)
    return {
        "counts": counts,
        "available_minutes": avail_minutes,
        "team_total_xgi": round(team_total_xgi, 2),
        "impact": {
            "out_xgi_share_pct": out_share,
            "doubtful_xgi_share_pct": doubtful_share,
            "combined_xgi_share_pct": combined_share,
            "summary_out": f"Players out (injured or suspended) account for {out_share:.1f}% of Liverpool's xG + xA this season.",
            "summary_doubtful": f"Doubtful players account for {doubtful_share:.1f}% of Liverpool's xG + xA this season.",
            "framing_note": (
                "Measures attacking output missing, not points lost. For defenders and goalkeepers, "
                "minutes share is shown instead because xG + xA does not measure their value."
            ),
        },
        "players": absences,
        "note": "Model odds and expected goals are team-level ratings and do not adjust for individual player absences.",
        "source": squad_data.get("source", "Official FPL API"),
        "stale": is_stale,
        "stale_since": stale_since,
    }


def _build_pl_preview_blocks(
    pl_match: dict[str, Any] | None,
    pl_standings: list[dict[str, Any]],
    proj_data: dict[str, Any],
    pred_log_data: dict[str, Any],
    match_xg_archive: dict[str, dict[str, Any]],
    fpl_raw: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], dict[str, Any] | None, dict[str, Any] | None]:
    """Build (prediction, scorelines, form_comparison, stakes) for Liverpool's next PL fixture."""
    if not pl_match:
        return (
            None,
            [],
            {"liverpool": _club_recent_form("Liverpool", pl_standings, match_xg_archive, fpl_raw), "opponent": None},
            None,
        )

    is_home = pl_match.get("home_away") == "H"
    opponent = normalize_team_name(pl_match.get("opponent") or "")
    fid = pl_match.get("fixture_id")
    log_entries = pred_log_data.get("entries") or []
    log_entry = next((e for e in log_entries if fid is not None and e.get("fixture_id") == fid), None)

    prediction_block: dict[str, Any] | None = None
    scorelines: list[dict[str, Any]] = []
    if log_entry and log_entry.get("home_win_pct") is not None:
        exp_h = float(log_entry["expected_goals_home"])
        exp_a = float(log_entry["expected_goals_away"])
        lfc_win = float(
            log_entry.get("lfc_win_pct")
            if log_entry.get("lfc_win_pct") is not None
            else (log_entry["home_win_pct"] if is_home else log_entry["away_win_pct"])
        )
        lfc_draw = float(
            log_entry.get("lfc_draw_pct") if log_entry.get("lfc_draw_pct") is not None else log_entry["draw_pct"]
        )
        lfc_loss = float(
            log_entry.get("lfc_loss_pct")
            if log_entry.get("lfc_loss_pct") is not None
            else (log_entry["away_win_pct"] if is_home else log_entry["home_win_pct"])
        )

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

    return prediction_block, scorelines, form_comparison, stakes_block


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
    lfc_row = next((r for r in pl_standings if r.get("is_lfc")), None)
    lfc_played = int(lfc_row.get("played") or 0) if lfc_row else 0
    all_matches = matches_data.get("matches") or []
    upcoming = [m for m in all_matches if m.get("status") != "FINISHED"]
    upcoming.sort(key=lambda m: (m.get("utc_date") or m.get("date") or "9999-99-99", m.get("id") or ""))

    absences = _extract_lfc_absences(squad_data, lfc_played=lfc_played)

    if not upcoming:
        payload: dict[str, Any] = {
            "season": season_label,
            "updated_at": utc_now_iso(),
            "has_next_match": False,
            "is_pl": False,
            "model_available": False,
            "model_note": "No upcoming fixtures scheduled for this season.",
            "stale": bool(proj_data.get("stale")),
            "stale_since": proj_data.get("stale_since"),
            "stale_reason": proj_data.get("stale_reason"),
            "fixture": None,
            "next_pl_fixture": None,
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
    next_pl = next((m for m in upcoming if m.get("competition_code") == "PL"), None)

    fixture_info = _build_fixture_info(nxt)
    is_pl = fixture_info["competition_code"] == "PL"
    next_pl_fixture = None if is_pl else (_build_fixture_info(next_pl) if next_pl else None)

    prediction_block, scorelines, form_comparison, stakes_block = _build_pl_preview_blocks(
        pl_match=nxt if is_pl else next_pl,
        pl_standings=pl_standings,
        proj_data=proj_data,
        pred_log_data=pred_log_data,
        match_xg_archive=match_xg_archive,
        fpl_raw=fpl_raw,
    )

    model_note = (
        "Odds and expected goals are team-level Poisson ratings and do not adjust for individual absences."
        if is_pl
        else "The prediction model covers Premier League matches only. No win/draw/loss odds or Top-4 stakes are generated for cup or Champions League ties."
    )

    payload = {
        "season": season_label,
        "updated_at": utc_now_iso(),
        "has_next_match": True,
        "is_pl": is_pl,
        "model_available": prediction_block is not None,
        "model_note": model_note,
        "stale": bool(proj_data.get("stale")),
        "stale_since": proj_data.get("stale_since"),
        "stale_reason": proj_data.get("stale_reason"),
        "fixture": fixture_info,
        "next_pl_fixture": next_pl_fixture,
        "prediction": prediction_block,
        "scorelines": scorelines,
        "form_comparison": form_comparison,
        "stakes": stakes_block,
        "absences": absences,
    }

    write_json(PUBLIC_DATA_DIR / "next_match_preview.json", payload)
    if is_pl:
        print(
            f"[05c_build_next_match_preview] Built PL preview for #{fixture_info['fixture_id']} "
            f"{fixture_info['home_team']} vs {fixture_info['away_team']} | "
            f"LFC W/D/L={prediction_block['lfc_win_pct'] if prediction_block else None}/"
            f"{prediction_block['lfc_draw_pct'] if prediction_block else None}/"
            f"{prediction_block['lfc_loss_pct'] if prediction_block else None}% | "
            f"Top-4 stakes={stakes_block['top4_if_win'] if stakes_block else None}/"
            f"{stakes_block['top4_if_draw'] if stakes_block else None}/"
            f"{stakes_block['top4_if_loss'] if stakes_block else None}% | "
            f"Absences={absences['counts']['total']}"
        )
    else:
        pl_desc = (
            f" + next PL #{next_pl_fixture['fixture_id']} vs {next_pl_fixture['opponent']}"
            if next_pl_fixture
            else ""
        )
        print(
            f"[05c_build_next_match_preview] Next fixture is {fixture_info['competition_code']} "
            f"vs {fixture_info['opponent']}{pl_desc} | Absences={absences['counts']['total']}"
        )
    return payload


if __name__ == "__main__":
    run()
