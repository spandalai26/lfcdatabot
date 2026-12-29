"""07_build_summary.py — Generate hero dateline, trend icon, KPI cards, and historical comparisons.

Output:
  - public/data/summary.json
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from config import PUBLIC_DATA_DIR, read_json, utc_now_iso, write_json
from season_phase import detect_season_phase


def _ordinal(n: int) -> str:
    if 11 <= (n % 100) <= 13:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _rank_of_lfc(standings: list[dict[str, Any]], key: str, reverse: bool = True) -> int:
    ordered = sorted(standings, key=lambda r: r.get(key, 0), reverse=reverse)
    for idx, r in enumerate(ordered, start=1):
        if r.get("is_lfc"):
            return idx
    return 1


def run() -> dict[str, Any]:
    pl_data = read_json(PUBLIC_DATA_DIR / "pl_standings.json", {}) or {}
    cl_data = read_json(PUBLIC_DATA_DIR / "cl_standings.json", {}) or {}
    cups_data = read_json(PUBLIC_DATA_DIR / "domestic_cups.json", {}) or {}
    matches_data = read_json(PUBLIC_DATA_DIR / "matches.json", {}) or {}
    hist_data = read_json(PUBLIC_DATA_DIR / "historical_seasons.json", {}) or {}
    proj_data = read_json(PUBLIC_DATA_DIR / "projection.json", {}) or {}
    squad_data = read_json(PUBLIC_DATA_DIR / "squad.json", {}) or {}

    pl_standings = pl_data.get("standings") or []
    cl_standings = cl_data.get("standings") or []
    matches = matches_data.get("matches") or []
    season = pl_data.get("season") or "2025-26"

    lfc_pl = next((r for r in pl_standings if r.get("is_lfc")), pl_standings[0])
    lfc_cl = next((r for r in cl_standings if r.get("is_lfc")), None)

    pl_played_matches = [m for m in matches if m["competition_code"] == "PL" and m["status"] == "FINISHED"]
    cl_played_matches = [m for m in matches if m["competition_code"] == "CL" and m["status"] == "FINISHED"]
    all_played = [m for m in matches if m["status"] == "FINISHED"]
    all_upcoming = [m for m in matches if m["status"] != "FINISHED"]

    last_match = all_played[-1] if all_played else None
    next_match = all_upcoming[0] if all_upcoming else None
    last_pl = pl_played_matches[-1] if pl_played_matches else None

    # Compare against same matchday in the most recent archived prior season (e.g., 2025-26)
    seasons_list = hist_data.get("seasons") or []
    prior_seasons = [s for s in seasons_list if s.get("season") != season]
    prev_season = prior_seasons[-1] if prior_seasons else (seasons_list[-1] if seasons_list else None)
    prev_season_label = prev_season["season"] if prev_season else "last season"
    pl_n = max(1, lfc_pl["played"])
    prev_at_point = None
    if prev_season and prev_season.get("games"):
        idx = min(len(prev_season["games"]) - 1, pl_n - 1)
        prev_at_point = prev_season["games"][idx]

    # Points gap to 1st or lead over 2nd
    leader = pl_standings[0] if pl_standings else lfc_pl
    second = pl_standings[1] if len(pl_standings) > 1 else lfc_pl
    if lfc_pl["position"] == 1:
        gap_value = lfc_pl["points"] - second["points"]
        gap_label = "Points clear"
        gap_sub = f"Ahead of {second['team']} ({second['points']} pts)"
    else:
        gap_value = leader["points"] - lfc_pl["points"]
        gap_label = "Points back"
        gap_sub = f"Behind {leader['team']} ({leader['points']} pts)"

    # Clean sheets & xG metrics strictly from PL matches that have verified Opta xG
    # (so Finishing over xG and Goals prevented always compare apples-to-apples during FPL outages)
    clean_sheets = sum(1 for m in pl_played_matches if m.get("ga") == 0)
    xg_matches = [m for m in pl_played_matches if m.get("xg") is not None and m.get("xga") is not None]
    xg_count = len(xg_matches)
    xg_n = max(1, xg_count)
    total_xg = round(sum(float(m["xg"]) for m in xg_matches), 1)
    total_xga = round(sum(float(m["xga"]) for m in xg_matches), 1)
    xg_gf = sum(int(m.get("gf") or 0) for m in xg_matches)
    xg_ga = sum(int(m.get("ga") or 0) for m in xg_matches)
    xg_diff = round(total_xg - total_xga, 1)
    xg_scope_suffix = f" ({xg_count} of {pl_n} matches)" if xg_count < pl_n else ""
    gf_per_game = round(lfc_pl["gf"] / pl_n, 2)
    ga_per_game = round(lfc_pl["ga"] / pl_n, 2)
    xg_per_game = round(total_xg / xg_n, 2)
    xga_per_game = round(total_xga / xg_n, 2)
    win_pct = round((lfc_pl["won"] / pl_n) * 100)
    clean_sheet_pct = round((clean_sheets / pl_n) * 100)
    home_matches = [m for m in pl_played_matches if m["home_away"] == "H"]
    away_matches = [m for m in pl_played_matches if m["home_away"] == "A"]
    home_pts = sum(int(m.get("points") or 0) for m in home_matches)
    away_pts = sum(int(m.get("points") or 0) for m in away_matches)

    gf_rank = _rank_of_lfc(pl_standings, "gf", reverse=True)
    ga_rank = _rank_of_lfc(pl_standings, "ga", reverse=False)
    gd_rank = _rank_of_lfc(pl_standings, "gd", reverse=True)

    # Top scorer & creator from squad
    players = squad_data.get("players") or []
    top_scorer = max(players, key=lambda p: (p["goals"], p["xg"]), default=None)
    top_creator = max(players, key=lambda p: (p["assists"], p["xa"]), default=None)

    # Trend arrow direction: compare latest 5-match PL xGD block against the preceding 5-match block
    last5_pl = xg_matches[-5:]
    prev5_pl = xg_matches[-10:-5]
    rolling_5_xg = round(sum(float(m.get("xg") or 0.0) for m in last5_pl), 2)
    rolling_5_xga = round(sum(float(m.get("xga") or 0.0) for m in last5_pl), 2)
    rolling_5_xgd = round(rolling_5_xg - rolling_5_xga, 2)

    if len(prev5_pl) == 5:
        prev_5_xgd = round(
            sum(float(m.get("xg") or 0.0) - float(m.get("xga") or 0.0) for m in prev5_pl),
            2,
        )
        rolling_5_xgd_delta = round(rolling_5_xgd - prev_5_xgd, 2)
        trend = "up" if rolling_5_xgd_delta >= 0 else "down"
        trend_basis = (
            f"5-match PL xGD: {rolling_5_xgd:+.2f} vs {prev_5_xgd:+.2f} prior 5 "
            f"({rolling_5_xgd_delta:+.2f})"
        )
    else:
        prev_5_xgd = None
        rolling_5_xgd_delta = None
        trend = "up" if rolling_5_xgd >= 0 else "down"
        trend_basis = (
            f"5-match PL xGD: {rolling_5_xgd:+.2f} ({rolling_5_xg:.1f} xG vs {rolling_5_xga:.1f} xGA)"
            if last5_pl
            else "No completed PL matches yet"
        )

    now_utc = datetime.now(timezone.utc)
    now_str = f"{now_utc.strftime('%B')} {now_utc.day}"
    updated_display = f"{now_utc.strftime('%B')} {now_utc.day}, {now_utc.year} at {now_utc.strftime('%H:%M')} UTC"
    prev_pts_phrase = (
        f"compared with {prev_at_point['cum_points']} points at this stage in {prev_season_label}"
        if prev_at_point
        else ""
    )

    last_clause = ""
    if last_match:
        verb = (
            "defeated"
            if last_match["result"] == "W"
            else ("drew with" if last_match["result"] == "D" else "fell to")
        )
        venue_prep = "at Anfield" if last_match["home_away"] == "H" else "away"
        last_clause = (
            f" In their most recent outing ({last_match['competition']}), Liverpool {verb} "
            f"{last_match['opponent']} {last_match['gf']}-{last_match['ga']} {venue_prep}."
        )

    cl_clause = ""
    if lfc_cl:
        cl_clause = (
            f" In the Champions League, Liverpool sit {_ordinal(lfc_cl['position'])} "
            f"({lfc_cl['won']}W-{lfc_cl['drawn']}D-{lfc_cl['lost']}L, {lfc_cl['points']} pts)."
        )

    cup_clause = ""
    efl = cups_data.get("carabao_cup") or {}
    if efl.get("played", 0) > 0:
        cup_clause = f" In the Carabao Cup, Liverpool are {efl['won']}W-{efl['lost']}L ({efl['status']})."

    phase_info = detect_season_phase(matches)

    summary = {
        "updated_at": utc_now_iso(),
        "updated_display": updated_display,
        "dateline_date": now_str,
        "season": season,
        "phase": phase_info,
        "trend": trend,
        "trend_basis": trend_basis,
        "rolling_5_xg": rolling_5_xg,
        "rolling_5_xga": rolling_5_xga,
        "rolling_5_xgd": rolling_5_xgd,
        "prev_5_xgd": prev_5_xgd,
        "rolling_5_xgd_delta": rolling_5_xgd_delta,
        "headline": "How are Liverpool doing?",
        "record_str": f"{lfc_pl['won']}-{lfc_pl['drawn']}-{lfc_pl['lost']}",
        "points": lfc_pl["points"],
        "position": lfc_pl["position"],
        "position_ordinal": _ordinal(lfc_pl["position"]),
        "ppg": lfc_pl["ppg"],
        "win_pct": win_pct,
        "lead_text": (
            f"LIVERPOOL ({now_str}) — Liverpool sit {_ordinal(lfc_pl['position'])} in the Premier League "
            f"with {lfc_pl['points']} points ({lfc_pl['won']}-{lfc_pl['drawn']}-{lfc_pl['lost']}, "
            f"{lfc_pl['ppg']:.2f} PPG) through {lfc_pl['played']} matches"
            + (f", {prev_pts_phrase}" if prev_pts_phrase else "")
            + "."
            + last_clause
            + cl_clause
            + cup_clause
        ),
        "last_match": last_match,
        "next_match": next_match,
        "performance_kpis": [
            {
                "label": "Points",
                "value": str(lfc_pl["points"]),
                "sub": f"{prev_at_point['cum_points']} pts at MD{pl_n} in {prev_season_label}" if prev_at_point else f"{lfc_pl['played']} played",
                "tone": "primary",
            },
            {
                "label": "Premier League rank",
                "value": _ordinal(lfc_pl["position"]),
                "sub": gap_sub,
                "tone": "primary" if lfc_pl["position"] <= 4 else "neutral",
            },
            {
                "label": "Record (W-D-L)",
                "value": f"{lfc_pl['won']}-{lfc_pl['drawn']}-{lfc_pl['lost']}",
                "sub": f"{win_pct}% win rate · {lfc_pl['ppg']:.2f} PPG",
                "tone": "primary",
            },
            {
                "label": gap_label,
                "value": f"+{gap_value}" if lfc_pl["position"] == 1 else f"-{gap_value}",
                "sub": "Top of the table" if lfc_pl["position"] == 1 else f"{leader['team']} lead",
                "tone": "teal" if lfc_pl["position"] == 1 else "alert",
            },
            {
                "label": "Goals scored",
                "value": str(lfc_pl["gf"]),
                "sub": f"{_ordinal(gf_rank)} in PL · {gf_per_game:.2f}/match",
                "tone": "primary",
            },
            {
                "label": "Goals conceded",
                "value": str(lfc_pl["ga"]),
                "sub": f"{_ordinal(ga_rank)} best defense · {ga_per_game:.2f}/match",
                "tone": "teal" if ga_rank <= 4 else "neutral",
            },
            {
                "label": "Goal differential",
                "value": f"+{lfc_pl['gd']}" if lfc_pl["gd"] > 0 else str(lfc_pl["gd"]),
                "sub": f"{_ordinal(gd_rank)} in PL · xGD {xg_diff:+.1f}",
                "tone": "primary" if lfc_pl["gd"] >= 0 else "alert",
            },
            {
                "label": "Clean sheets",
                "value": str(clean_sheets),
                "sub": f"{clean_sheet_pct}% of PL matches",
                "tone": "teal",
            },
            {
                "label": "Projected points",
                "value": str(round(proj_data.get("projected_points", lfc_pl["ppg"] * 38))),
                "sub": f"Title odds: {proj_data.get('title_pct', 0)}% · Top 4: {proj_data.get('top4_pct', 0)}%",
                "tone": "primary",
            },
        ],
        "attacking_kpis": [
            {"label": "Expected goals (xG)", "value": f"{total_xg:.1f}", "sub": f"{xg_per_game:.2f} xG per match{xg_scope_suffix}"},
            {"label": "Finishing over xG", "value": f"{(xg_gf - total_xg):+.1f}", "sub": f"{xg_gf} actual vs {total_xg:.1f} xG{xg_scope_suffix}"},
            {"label": "Goals / match", "value": f"{gf_per_game:.2f}", "sub": f"{_ordinal(gf_rank)} in Premier League"},
            {
                "label": "Top scorer (PL)",
                "value": f"{top_scorer['web_name']} ({top_scorer['goals']})" if top_scorer else "—",
                "sub": f"{top_scorer['xg']:.1f} xG · {top_scorer['g_per_90']:.2f}/90" if top_scorer else "",
            },
            {
                "label": "Top creator (PL)",
                "value": f"{top_creator['web_name']} ({top_creator['assists']})" if top_creator else "—",
                "sub": f"{top_creator['xa']:.1f} xA · {top_creator['xa_per_90']:.2f}/90" if top_creator else "",
            },
            {
                "label": "Anfield / Away pts",
                "value": f"{home_pts} / {away_pts}",
                "sub": f"{len(home_matches)} home · {len(away_matches)} away matches",
            },
        ],
        "defending_kpis": [
            {"label": "Expected goals against", "value": f"{total_xga:.1f}", "sub": f"{xga_per_game:.2f} xGA per match{xg_scope_suffix}"},
            {"label": "Goals prevented", "value": f"{(total_xga - xg_ga):+.1f}", "sub": f"{xg_ga} conceded vs {total_xga:.1f} xGA{xg_scope_suffix}"},
            {"label": "Goals against / match", "value": f"{ga_per_game:.2f}", "sub": f"{_ordinal(ga_rank)} stingiest in PL"},
            {"label": "Clean sheet rate", "value": f"{clean_sheet_pct}%", "sub": f"{clean_sheets} shutouts in {pl_n} matches"},
            {
                "label": "Champions League",
                "value": f"{_ordinal(lfc_cl['position'])} ({lfc_cl['points']} pts)" if lfc_cl else "—",
                "sub": f"{lfc_cl['won']}-{lfc_cl['drawn']}-{lfc_cl['lost']} · GD {lfc_cl['gd']:+d}" if lfc_cl else "Add Football-Data key",
            },
            {
                "label": "Rolling 5-match PPG",
                "value": f"{(last_pl.get('rolling_5_ppg', lfc_pl['ppg'])):.2f}" if last_pl else f"{lfc_pl['ppg']:.2f}",
                "sub": f"Recent form: {lfc_pl.get('form', '')}",
            },
        ],
    }

    write_json(PUBLIC_DATA_DIR / "summary.json", summary)
    print(f"[07_build_summary] Summary built for {season}: {lfc_pl['points']} pts ({_ordinal(lfc_pl['position'])})")
    return summary


if __name__ == "__main__":
    run()
