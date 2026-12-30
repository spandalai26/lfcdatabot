"""03_build_standings_and_matches.py — Unify Football-Data.org v4 & FPL data into dashboard datasets.

Outputs:
  - public/data/pl_standings.json
  - public/data/cl_standings.json
  - public/data/matches.json
  - public/data/schedule.json
  - public/data/attendance.json
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from config import (
    ARCHIVE_DIR,
    LFC_FOOTBALL_DATA_ID,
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
from seed_fallback import (
    get_fallback_cl_standings,
    get_fallback_matches,
    get_fallback_pl_standings,
)


def _parse_fd_standings(standings_payload: dict[str, Any] | None, is_cl: bool = False) -> list[dict[str, Any]]:
    if not standings_payload:
        return []
    blocks = standings_payload.get("standings", [])
    total_block = next((b for b in blocks if b.get("type") == "TOTAL"), blocks[0] if blocks else None)
    if not total_block:
        return []
    rows = []
    for entry in total_block.get("table", []):
        team_obj = entry.get("team", {})
        team_name = normalize_team_name(team_obj.get("shortName") or team_obj.get("name", ""))
        played = int(entry.get("playedGames", 0))
        pts = int(entry.get("points", 0))
        pos = int(entry.get("position", 0))
        # Football-Data.org returns form newest-first (e.g. "D,W,D,L,W");
        # reverse so all form dots consistently read oldest -> newest (left -> right).
        form_raw = (entry.get("form") or "").replace(",", "").strip()
        form_chrono = form_raw[:5][::-1]
        is_lfc = team_obj.get("id") == LFC_FOOTBALL_DATA_ID or team_name == "Liverpool"
        if is_cl:
            zone = "top8" if pos <= 8 else ("playoff" if pos <= 24 else "eliminated")
        else:
            zone = "ucl" if pos <= 4 else ("uel" if pos == 5 else ("relegation" if pos >= 18 else "mid"))
        rows.append(
            {
                "position": pos,
                "team": team_name,
                "is_lfc": is_lfc,
                "played": played,
                "won": int(entry.get("won", 0)),
                "drawn": int(entry.get("draw", 0)),
                "lost": int(entry.get("lost", 0)),
                "gf": int(entry.get("goalsFor", 0)),
                "ga": int(entry.get("goalsAgainst", 0)),
                "gd": int(entry.get("goalDifference", 0)),
                "points": pts,
                "ppg": round(pts / played, 2) if played else 0.0,
                "form": form_chrono,
                "zone": zone,
            }
        )
    return rows


def _build_pl_standings_from_fpl(fpl_raw: dict[str, Any]) -> list[dict[str, Any]]:
    """Derive exact Premier League table directly from keyless FPL fixtures."""
    teams_by_id = {int(t["id"]): normalize_team_name(t["name"]) for t in fpl_raw.get("teams", [])}
    fixtures = fpl_raw.get("fixtures", [])
    table: dict[int, dict[str, Any]] = {}
    for tid, name in teams_by_id.items():
        table[tid] = {
            "team": name,
            "is_lfc": name == "Liverpool",
            "played": 0,
            "won": 0,
            "drawn": 0,
            "lost": 0,
            "gf": 0,
            "ga": 0,
            "gd": 0,
            "points": 0,
            "form_list": [],
        }

    finished = [
        f
        for f in fixtures
        if (f.get("finished") or f.get("finished_provisional"))
        and f.get("team_h_score") is not None
        and f.get("team_a_score") is not None
    ]
    finished.sort(key=lambda f: (f.get("event") or 99, f.get("kickoff_time") or ""))

    for fx in finished:
        h, a = int(fx["team_h"]), int(fx["team_a"])
        hs, as_ = int(fx["team_h_score"]), int(fx["team_a_score"])
        if h not in table or a not in table:
            continue
        for tid, gf, ga in ((h, hs, as_), (a, as_, hs)):
            row = table[tid]
            row["played"] += 1
            row["gf"] += gf
            row["ga"] += ga
            row["gd"] = row["gf"] - row["ga"]
            if gf > ga:
                row["won"] += 1
                row["points"] += 3
                row["form_list"].append("W")
            elif gf == ga:
                row["drawn"] += 1
                row["points"] += 1
                row["form_list"].append("D")
            else:
                row["lost"] += 1
                row["form_list"].append("L")

    ordered = sorted(
        table.values(),
        key=lambda r: (-r["points"], -r["gd"], -r["gf"], r["team"]),
    )
    out = []
    for idx, row in enumerate(ordered, start=1):
        played = row["played"]
        out.append(
            {
                "position": idx,
                "team": row["team"],
                "is_lfc": row["is_lfc"],
                "played": played,
                "won": row["won"],
                "drawn": row["drawn"],
                "lost": row["lost"],
                "gf": row["gf"],
                "ga": row["ga"],
                "gd": row["gd"],
                "points": row["points"],
                "ppg": round(row["points"] / played, 2) if played else 0.0,
                "form": "".join(row["form_list"][-5:]),
                "zone": "ucl" if idx <= 4 else ("uel" if idx == 5 else ("relegation" if idx >= 18 else "mid")),
            }
        )
    return out


def _compute_lfc_positions_by_matchday(fpl_raw: dict[str, Any]) -> dict[int, int]:
    """Replay FPL fixtures gameweek-by-gameweek to compute Liverpool's exact table position after each GW."""
    teams = {int(t["id"]): normalize_team_name(t["name"]) for t in fpl_raw.get("teams", [])}
    lfc_id = fpl_raw.get("lfc_fpl_team_id")
    if not lfc_id:
        return {}
    by_gw: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for fx in fpl_raw.get("fixtures", []):
        if fx.get("finished") and fx.get("event") and fx.get("team_h_score") is not None:
            by_gw[int(fx["event"])].append(fx)

    pts = {tid: 0 for tid in teams}
    gd = {tid: 0 for tid in teams}
    gf = {tid: 0 for tid in teams}
    positions: dict[int, int] = {}

    for gw in sorted(by_gw.keys()):
        for fx in by_gw[gw]:
            h, a = int(fx["team_h"]), int(fx["team_a"])
            hs, as_ = int(fx["team_h_score"]), int(fx["team_a_score"])
            if h not in pts or a not in pts:
                continue
            gf[h] += hs
            gf[a] += as_
            gd[h] += hs - as_
            gd[a] += as_ - hs
            if hs > as_:
                pts[h] += 3
            elif hs < as_:
                pts[a] += 3
            else:
                pts[h] += 1
                pts[a] += 1
        ranked = sorted(teams.keys(), key=lambda tid: (-pts[tid], -gd[tid], -gf[tid], teams[tid]))
        if lfc_id in ranked:
            positions[gw] = ranked.index(lfc_id) + 1
    return positions


def _extract_fpl_match_xg(fpl_raw: dict[str, Any]) -> dict[int, tuple[float, float]]:
    """Return exact per-fixture Liverpool (xG, xGA) from full-squad FPL event/{gw}/live/ archive.

    Falls back to element_summaries only if match_xg archive is absent.
    """
    lfc_id = fpl_raw.get("lfc_fpl_team_id")
    match_xg = fpl_raw.get("match_xg") or {}
    if match_xg and lfc_id:
        out: dict[int, tuple[float, float]] = {}
        for fid_s, rec in match_xg.items():
            th = rec.get("team_h_id")
            ta = rec.get("team_a_id")
            if th == lfc_id:
                out[int(fid_s)] = (round(float(rec.get("xg_h") or 0.0), 2), round(float(rec.get("xga_h") or 0.0), 2))
            elif ta == lfc_id:
                out[int(fid_s)] = (round(float(rec.get("xg_a") or 0.0), 2), round(float(rec.get("xga_a") or 0.0), 2))
        if out:
            return out

    summaries = fpl_raw.get("element_summaries", {})
    xg_by_fixture: dict[int, float] = defaultdict(float)
    xga_by_fixture: dict[int, list[float]] = defaultdict(list)
    for pdata in summaries.values():
        for h in pdata.get("history", []):
            fid = h.get("fixture")
            if not fid:
                continue
            xg_by_fixture[int(fid)] += float(h.get("expected_goals", 0) or 0)
            if int(h.get("minutes", 0)) >= 60:
                xga_by_fixture[int(fid)].append(float(h.get("expected_goals_conceded", 0) or 0))
    out_fb: dict[int, tuple[float, float]] = {}
    for fid in set(xg_by_fixture.keys()) | set(xga_by_fixture.keys()):
        xg_val = round(xg_by_fixture.get(fid, 0.0), 2)
        xga_vals = xga_by_fixture.get(fid, [])
        xga_val = round(max(xga_vals), 2) if xga_vals else 0.0
        out_fb[fid] = (xg_val, xga_val)
    return out_fb


def _extract_matches_from_fpl(fpl_raw: dict[str, Any]) -> list[dict[str, Any]]:
    lfc_id = fpl_raw.get("lfc_fpl_team_id")
    if not lfc_id:
        return []
    teams = {int(t["id"]): normalize_team_name(t["name"]) for t in fpl_raw.get("teams", [])}
    gw_positions = _compute_lfc_positions_by_matchday(fpl_raw)
    xg_map = _extract_fpl_match_xg(fpl_raw)
    matches = []

    for fx in fpl_raw.get("fixtures", []):
        if fx.get("team_h") != lfc_id and fx.get("team_a") != lfc_id:
            continue
        is_home = fx.get("team_h") == lfc_id
        opp_id = int(fx["team_a"] if is_home else fx["team_h"])
        opp = teams.get(opp_id, f"Team {opp_id}")
        gw = int(fx.get("event") or 0)
        kickoff = fx.get("kickoff_time") or ""
        date_str = kickoff[:10] if kickoff else ""
        finished = bool(fx.get("finished") or fx.get("finished_provisional")) and fx.get("team_h_score") is not None
        fid = int(fx["id"])

        gf = int(fx["team_h_score"] if is_home else fx["team_a_score"]) if finished else None
        ga = int(fx["team_a_score"] if is_home else fx["team_h_score"]) if finished else None
        gd = (gf - ga) if (gf is not None and ga is not None) else None
        res = ("W" if gd > 0 else ("D" if gd == 0 else "L")) if gd is not None else None
        pts = (3 if res == "W" else (1 if res == "D" else 0)) if res else None
        xg, xga = xg_map.get(fid, (None, None)) if finished else (None, None)

        matches.append(
            {
                "id": f"PL-{fid}",
                "fixture_id": fid,
                "competition": "Premier League",
                "competition_code": "PL",
                "matchday": gw,
                "date": date_str,
                "utc_date": kickoff,
                "opponent": opp,
                "venue": "Home" if is_home else "Away",
                "home_away": "H" if is_home else "A",
                "status": "FINISHED" if finished else "SCHEDULED",
                "gf": gf,
                "ga": ga,
                "gd": gd,
                "result": res,
                "points": pts,
                "xg": xg,
                "xga": xga,
                "table_position": gw_positions.get(gw) if finished else None,
                "difficulty": int(fx.get("team_h_difficulty" if is_home else "team_a_difficulty") or 3),
            }
        )
    matches.sort(key=lambda m: (m["date"] or "9999-99-99", m["matchday"]))
    return matches


def _extract_matches_from_fd(fd_raw: dict[str, Any], comp_filter: set[str]) -> list[dict[str, Any]]:
    matches = []
    for m in fd_raw.get("matches") or []:
        comp = m.get("competition", {})
        code = comp.get("code", "")
        if code not in comp_filter:
            continue
        home = m.get("homeTeam", {})
        away = m.get("awayTeam", {})
        is_home = home.get("id") == LFC_FOOTBALL_DATA_ID or normalize_team_name(home.get("name", "")) == "Liverpool"
        opp_obj = away if is_home else home
        opp = normalize_team_name(opp_obj.get("shortName") or opp_obj.get("name", ""))
        status = m.get("status", "SCHEDULED")
        finished = status == "FINISHED"
        ft = (m.get("score") or {}).get("fullTime") or {}
        gf = ft.get("home" if is_home else "away") if finished else None
        ga = ft.get("away" if is_home else "home") if finished else None
        gd = (gf - ga) if (gf is not None and ga is not None) else None
        res = ("W" if gd > 0 else ("D" if gd == 0 else "L")) if gd is not None else None
        pts = (3 if res == "W" else (1 if res == "D" else 0)) if res else None
        utc_date = m.get("utcDate") or ""
        matches.append(
            {
                "id": f"{code}-{m.get('matchday') or m.get('id')}",
                "competition": comp.get("name", "Champions League" if code == "CL" else "Premier League"),
                "competition_code": code,
                "matchday": int(m.get("matchday") or 0),
                "date": utc_date[:10],
                "utc_date": utc_date,
                "opponent": opp,
                "venue": "Home" if is_home else "Away",
                "home_away": "H" if is_home else "A",
                "status": "FINISHED" if finished else "SCHEDULED",
                "gf": gf,
                "ga": ga,
                "gd": gd,
                "result": res,
                "points": pts,
                "xg": None,
                "xga": None,
                "table_position": None,
                "difficulty": 4 if code == "CL" else 3,
            }
        )
    matches.sort(key=lambda m: (m["date"] or "9999-99-99", m["matchday"]))
    return matches


def _load_match_xg_archive(season_label: str, fpl_raw: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Load immutable per-match Opta xG archive from disk (works even during an FPL outage)."""
    slug = season_label.replace("-", "_")
    archive = read_json(ARCHIVE_DIR / f"fpl_match_xg_{slug}.json", {}) or {}
    archived = dict(archive.get("fixtures") or {})
    if fpl_raw.get("match_xg"):
        archived.update(fpl_raw["match_xg"])
    return archived


def _attach_archived_xg(
    pl_matches: list[dict[str, Any]],
    match_xg_archive: dict[str, dict[str, Any]],
    existing_matches: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Attach exact FPL fixture_id and archived Opta (xG, xGA) to Liverpool PL matches.

    Works even during an FPL outage when match results come from Football-Data.org.
    """
    by_fid: dict[int, tuple[float, float]] = {}
    by_opp_ha: dict[tuple[str, str], tuple[int, float, float]] = {}
    by_date_opp: dict[tuple[str, str], tuple[int, float, float]] = {}

    for fid_s, rec in match_xg_archive.items():
        fid = int(rec.get("fixture_id") or fid_s)
        th = normalize_team_name(rec.get("team_h", ""))
        ta = normalize_team_name(rec.get("team_a", ""))
        dt = (rec.get("kickoff_time") or "")[:10]
        if th == "Liverpool":
            xg, xga = round(float(rec.get("xg_h") or 0.0), 2), round(float(rec.get("xga_h") or 0.0), 2)
            by_fid[fid] = (xg, xga)
            by_opp_ha[(ta, "H")] = (fid, xg, xga)
            if dt:
                by_date_opp[(dt, ta)] = (fid, xg, xga)
        elif ta == "Liverpool":
            xg, xga = round(float(rec.get("xg_a") or 0.0), 2), round(float(rec.get("xga_a") or 0.0), 2)
            by_fid[fid] = (xg, xga)
            by_opp_ha[(th, "A")] = (fid, xg, xga)
            if dt:
                by_date_opp[(dt, th)] = (fid, xg, xga)

    # Also build (opponent, home_away) -> fixture_id lookup from previous matches.json (covers upcoming matches on FPL outage)
    prev_fid_by_opp_ha: dict[tuple[str, str], int] = {}
    for pm in (existing_matches or {}).get("matches") or []:
        if pm.get("competition_code") == "PL":
            prev_fid = pm.get("fixture_id") if pm.get("fixture_id") is not None else pm.get("fpl_fixture_id")
            if prev_fid is not None:
                prev_fid_by_opp_ha[(normalize_team_name(pm.get("opponent", "")), pm.get("home_away", ""))] = int(prev_fid)

    for m in pl_matches:
        if m.get("competition_code") != "PL":
            continue
        opp = normalize_team_name(m.get("opponent", ""))
        ha = m.get("home_away", "")
        dt = (m.get("date") or "")[:10]

        # Normalize any legacy cached fpl_fixture_id key
        if m.get("fixture_id") is None and m.get("fpl_fixture_id") is not None:
            m["fixture_id"] = int(m.pop("fpl_fixture_id"))
        else:
            m.pop("fpl_fixture_id", None)

        # Ensure every PL match carries integer fixture_id and unique PL-{fid} id (P3)
        if m.get("fixture_id") is None:
            hit = by_date_opp.get((dt, opp)) or by_opp_ha.get((opp, ha))
            fid_found = hit[0] if hit else prev_fid_by_opp_ha.get((opp, ha))
            if fid_found is not None:
                m["fixture_id"] = fid_found
                m["id"] = f"PL-{fid_found}"

        if m.get("status") != "FINISHED":
            continue
        if m.get("xg") is not None and m.get("xga") is not None:
            continue

        fid_val = m.get("fixture_id")
        if fid_val is not None and int(fid_val) in by_fid:
            m["xg"], m["xga"] = by_fid[int(fid_val)]
        else:
            hit = by_date_opp.get((dt, opp)) or by_opp_ha.get((opp, ha))
            if hit:
                m["xg"], m["xga"] = hit[1], hit[2]
    return pl_matches


def _annotate_pl_cumulative(matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Add cumulative PL points, goals, GD, real Opta xG/xGA (never fabricated), and 5-match rolling PPG."""
    cum_pts = 0
    cum_gf = 0
    cum_ga = 0
    cum_xg = 0.0
    cum_xga = 0.0
    pl_game_num = 0
    recent_pts: list[int] = []

    for m in matches:
        if m["competition_code"] != "PL" or m["status"] != "FINISHED":
            continue
        pl_game_num += 1
        pts = int(m["points"] or 0)
        gf = int(m["gf"] or 0)
        ga = int(m["ga"] or 0)
        has_real_xg = m.get("xg") is not None and m.get("xga") is not None

        cum_pts += pts
        cum_gf += gf
        cum_ga += ga
        if has_real_xg:
            xg = round(float(m["xg"]), 2)
            xga = round(float(m["xga"]), 2)
            cum_xg = round(cum_xg + xg, 2)
            cum_xga = round(cum_xga + xga, 2)
            m["xg"] = xg
            m["xga"] = xga
            m["cum_xg"] = cum_xg
            m["cum_xga"] = cum_xga
        else:
            # Never fabricate xG from goals if Opta match xG is unavailable
            m["xg"] = None
            m["xga"] = None
            m["cum_xg"] = cum_xg if cum_xg > 0 else None
            m["cum_xga"] = cum_xga if cum_xga > 0 else None

        recent_pts.append(pts)
        win5 = recent_pts[-5:]

        m["pl_game_number"] = pl_game_num
        m["cum_points"] = cum_pts
        m["cum_gf"] = cum_gf
        m["cum_ga"] = cum_ga
        m["cum_gd"] = cum_gf - cum_ga
        m["rolling_5_ppg"] = round(sum(win5) / len(win5), 2)
        m["rolling_5_pct"] = round(sum(win5) / (3 * len(win5)), 3)
    return matches


def _build_attendance(pl_standings: list[dict[str, Any]]) -> dict[str, Any]:
    rows = []
    for entry in pl_standings:
        team = entry["team"]
        stadium, avg_att, cap = PL_STADIUMS.get(team, (f"{team} Ground", 30000, 32000))
        rows.append(
            {
                "team": team,
                "is_lfc": entry["is_lfc"],
                "stadium": stadium,
                "avg_attendance": avg_att,
                "capacity": cap,
                "fill_pct": round((avg_att / cap) * 100, 1) if cap else 95.0,
            }
        )
    rows.sort(key=lambda r: -r["avg_attendance"])
    for idx, r in enumerate(rows, start=1):
        r["rank"] = idx
    return {
        "is_static_reference": True,
        "benchmark_season": "2024-25 / 2025-26 stadium reference",
        "note": (
            "Static reference table — historical average home attendance and stadium capacities "
            "(Anfield Road Stand expansion: 61,276). Not live 2026-27 matchday turnstile counts."
        ),
        "clubs": rows,
    }


def _write_json_if_changed(path, payload: dict[str, Any]) -> None:
    import json as _json

    text = _json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _compute_form_from_fd_matches(raw_matches: list[dict[str, Any]]) -> dict[str, str]:
    """Compute exact last-5 W/D/L form string per club from finished Football-Data.org matches."""
    history: dict[str, list[str]] = defaultdict(list)
    finished = [m for m in (raw_matches or []) if m.get("status") == "FINISHED"]
    finished.sort(key=lambda m: (m.get("utcDate") or "", m.get("matchday") or 0))
    for m in finished:
        ft = (m.get("score") or {}).get("fullTime") or {}
        hs, as_ = ft.get("home"), ft.get("away")
        if hs is None or as_ is None:
            continue
        h_obj = m.get("homeTeam") or {}
        a_obj = m.get("awayTeam") or {}
        h_name = normalize_team_name(h_obj.get("shortName") or h_obj.get("name", ""))
        a_name = normalize_team_name(a_obj.get("shortName") or a_obj.get("name", ""))
        if hs > as_:
            history[h_name].append("W")
            history[a_name].append("L")
        elif hs < as_:
            history[h_name].append("L")
            history[a_name].append("W")
        else:
            history[h_name].append("D")
            history[a_name].append("D")
    return {team: "".join(res[-5:]) for team, res in history.items()}


def _backfill_standings_form(
    standings: list[dict[str, Any]],
    form_map: dict[str, str],
    lfc_matches: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Populate missing form strings on any club row using derived match results."""
    lfc_fallback = ""
    if lfc_matches:
        lfc_finished = [m for m in lfc_matches if m.get("status") == "FINISHED" and m.get("result")]
        lfc_fallback = "".join(m["result"] for m in lfc_finished[-5:])

    for row in standings:
        if not row.get("form"):
            derived = form_map.get(row["team"], "")
            if not derived and row.get("is_lfc"):
                derived = lfc_fallback
            row["form"] = derived
    return standings


def _summarize_cup(name: str, code: str, matches: list[dict[str, Any]], entry_note: str) -> dict[str, Any]:
    played = [m for m in matches if m.get("status") == "FINISHED"]
    upcoming = [m for m in matches if m.get("status") != "FINISHED"]
    won = sum(1 for m in played if m.get("result") == "W")
    drawn = sum(1 for m in played if m.get("result") == "D")
    lost = sum(1 for m in played if m.get("result") == "L")
    gf = sum(int(m.get("gf") or 0) for m in played)
    ga = sum(int(m.get("ga") or 0) for m in played)

    if upcoming:
        nxt = upcoming[0]
        status = f"Active — {nxt.get('round') or 'Next Round'} vs {nxt.get('opponent')}"
    elif played:
        last = played[-1]
        if last.get("result") == "L":
            status = f"Eliminated — {last.get('round') or 'Knockout'} ({last.get('gf')}-{last.get('ga')} vs {last.get('opponent')})"
        else:
            status = f"Active — Advanced past {last.get('round') or 'previous round'}"
    else:
        status = entry_note

    return {
        "name": name,
        "code": code,
        "played": len(played),
        "won": won,
        "drawn": drawn,
        "lost": lost,
        "gf": gf,
        "ga": ga,
        "gd": gf - ga,
        "status": status,
        "next_match": upcoming[0] if upcoming else None,
        "matches": matches,
    }


def run() -> dict[str, Any]:
    fd_raw = read_json(RAW_DIR / "football_data_raw.json", {}) or {}
    fpl_raw = read_json(RAW_DIR / "fpl_raw.json", {}) or {}
    espn_raw = read_json(RAW_DIR / "espn_raw.json", {}) or {}

    fd_live = bool(fd_raw.get("live")) and not bool(fd_raw.get("fetch_failed"))
    fpl_live = bool(fpl_raw.get("live")) and not bool(fpl_raw.get("fetch_failed"))
    espn_live = bool(espn_raw.get("live"))

    existing_pl = read_json(PUBLIC_DATA_DIR / "pl_standings.json", {}) or {}
    existing_cl = read_json(PUBLIC_DATA_DIR / "cl_standings.json", {}) or {}
    existing_matches = read_json(PUBLIC_DATA_DIR / "matches.json", {}) or {}

    # Prefer live API-detected season year over local clock
    season_year = (
        fd_raw.get("season_year")
        if fd_raw.get("live") and fd_raw.get("season_year")
        else (fpl_raw.get("season_year") if fpl_raw.get("live") and fpl_raw.get("season_year") else get_season_start_year())
    )
    season_label = format_season_label(int(season_year))

    # 1. Premier League Standings (preserve last-good live snapshot on outage; never invent fake table)
    pl_stale = False
    pl_stale_since = None
    pl_standings = _parse_fd_standings(fd_raw.get("pl_standings"), is_cl=False) if fd_live else []
    pl_source = "Football-Data.org v4"
    if not pl_standings and fpl_live:
        pl_standings = _build_pl_standings_from_fpl(fpl_raw)
        pl_source = "Official FPL API"
    if not pl_standings:
        if existing_pl.get("live") and existing_pl.get("standings"):
            pl_standings = existing_pl["standings"]
            pl_source = existing_pl.get("source", "Last verified feed")
            pl_stale = True
            pl_stale_since = existing_pl.get("stale_since") or existing_pl.get("updated_at")
            print(f"[03_build_standings_and_matches] PL feed unavailable — preserving last-good snapshot (stale since {pl_stale_since})")
        else:
            pl_standings = get_fallback_pl_standings()
            pl_source = "Offline seed (no live data yet)"
            pl_stale = True

    # 2. Champions League Standings (preserve last-good live snapshot on outage; never overwrite with seed)
    cl_stale = False
    cl_stale_since = None
    cl_standings = _parse_fd_standings(fd_raw.get("cl_standings"), is_cl=True) if fd_live else []
    cl_source = "Football-Data.org v4"
    if not cl_standings:
        if existing_cl.get("live") and existing_cl.get("standings"):
            cl_standings = existing_cl["standings"]
            cl_source = existing_cl.get("source", "Football-Data.org v4")
            cl_stale = True
            cl_stale_since = existing_cl.get("stale_since") or existing_cl.get("updated_at")
            print(f"[03_build_standings_and_matches] CL feed unavailable — preserving last-good snapshot (stale since {cl_stale_since})")
        else:
            cl_standings = get_fallback_cl_standings()
            cl_source = "Offline seed (add FOOTBALL_DATA_API_KEY for live UCL)"
            cl_stale = True

    # 3. Matches (combine live PL from FPL with full-squad xG + live CL from Football-Data.org)
    pl_matches = _extract_matches_from_fpl(fpl_raw) if fpl_live else []
    if not pl_matches and fd_live:
        pl_matches = _extract_matches_from_fd(fd_raw, {"PL"})
    if not pl_matches and existing_matches.get("matches"):
        pl_matches = [m for m in existing_matches["matches"] if m.get("competition_code") == "PL"]

    cl_matches = _extract_matches_from_fd(fd_raw, {"CL"}) if fd_live else []
    if not cl_matches and existing_matches.get("matches"):
        cl_matches = [m for m in existing_matches["matches"] if m.get("competition_code") == "CL"]

    if not pl_matches:
        fallback_all = get_fallback_matches(season_year)
        pl_matches = [m for m in fallback_all if m["competition_code"] == "PL"]
        if not cl_matches:
            cl_matches = [m for m in fallback_all if m["competition_code"] == "CL"]

    # Attach real archived Opta xG/xGA & fixture_id to PL matches (works even during an FPL outage!)
    match_xg_archive = _load_match_xg_archive(season_label, fpl_raw)
    pl_matches = _attach_archived_xg(pl_matches, match_xg_archive, existing_matches)

    # Also preserve table_position from previous matches.json if FPL was unavailable
    if not fpl_live and existing_matches.get("matches"):
        prev_pos = {
            (m.get("date"), normalize_team_name(m.get("opponent", ""))): m.get("table_position")
            for m in existing_matches["matches"]
            if m.get("competition_code") == "PL" and m.get("table_position") is not None
        }
        for m in pl_matches:
            if m.get("table_position") is None:
                m["table_position"] = prev_pos.get((m.get("date"), normalize_team_name(m.get("opponent", ""))))

    # Backfill missing Form strings (Football-Data.org sometimes omits 'form' on standings)
    if fpl_live:
        fpl_standings_for_form = _build_pl_standings_from_fpl(fpl_raw)
        pl_form_map = {r["team"]: r["form"] for r in fpl_standings_for_form if r.get("form")}
    else:
        pl_form_map = {}
    _backfill_standings_form(pl_standings, pl_form_map, pl_matches)

    cl_form_map = _compute_form_from_fd_matches(fd_raw.get("cl_finished_matches") or [])
    _backfill_standings_form(cl_standings, cl_form_map, cl_matches)

    carabao_matches = espn_raw.get("carabao_cup") or []
    fa_cup_matches = espn_raw.get("fa_cup") or []
    if not espn_live and existing_matches.get("matches"):
        carabao_matches = [m for m in existing_matches["matches"] if m.get("competition_code") == "EFL"]
        fa_cup_matches = [m for m in existing_matches["matches"] if m.get("competition_code") == "FAC"]
    cup_matches = carabao_matches + fa_cup_matches

    all_matches = sorted(
        pl_matches + cl_matches + cup_matches,
        key=lambda m: (m["date"] or "9999-99-99", m["id"]),
    )
    all_matches = _annotate_pl_cumulative(all_matches)

    finished_all = [m for m in all_matches if m["status"] == "FINISHED"]
    upcoming_all = [m for m in all_matches if m["status"] != "FINISHED"]

    domestic_cups_payload = {
        "season": season_label,
        "updated_at": utc_now_iso(),
        "source": "ESPN Soccer API" if espn_live else "Last verified ESPN snapshot",
        "live": espn_live,
        "stale": not espn_live,
        "carabao_cup": _summarize_cup(
            "Carabao Cup (EFL Cup)",
            "EFL",
            carabao_matches,
            "Enters Third Round (September)",
        ),
        "fa_cup": _summarize_cup(
            "FA Cup",
            "FAC",
            fa_cup_matches,
            "Enters Third Round (January)",
        ),
    }

    write_json(
        PUBLIC_DATA_DIR / "pl_standings.json",
        {
            "season": season_label,
            "updated_at": pl_stale_since if pl_stale and pl_stale_since else utc_now_iso(),
            "source": pl_source,
            "live": (fd_live or fpl_live) or bool(existing_pl.get("live")),
            "stale": pl_stale,
            "stale_since": pl_stale_since,
            "standings": pl_standings,
        },
    )
    write_json(
        PUBLIC_DATA_DIR / "cl_standings.json",
        {
            "season": season_label,
            "updated_at": cl_stale_since if cl_stale and cl_stale_since else utc_now_iso(),
            "source": cl_source,
            "live": fd_live or bool(existing_cl.get("live")),
            "stale": cl_stale,
            "stale_since": cl_stale_since,
            "standings": cl_standings,
        },
    )
    write_json(PUBLIC_DATA_DIR / "domestic_cups.json", domestic_cups_payload)
    write_json(
        PUBLIC_DATA_DIR / "matches.json",
        {
            "season": season_label,
            "updated_at": utc_now_iso(),
            "pl_source": pl_source,
            "cl_source": cl_source,
            "cups_source": domestic_cups_payload["source"],
            "matches": all_matches,
        },
    )
    write_json(
        PUBLIC_DATA_DIR / "schedule.json",
        {
            "season": season_label,
            "updated_at": utc_now_iso(),
            "last_10": list(reversed(finished_all[-10:])),
            "next_10": upcoming_all[:10],
        },
    )
    _write_json_if_changed(PUBLIC_DATA_DIR / "attendance.json", _build_attendance(pl_standings))

    print(
        f"[03_build_standings_and_matches] PL ({pl_source}): {len(pl_standings)} clubs | "
        f"CL ({cl_source}): {len(cl_standings)} clubs | "
        f"Cups (Carabao={len(carabao_matches)}, FA={len(fa_cup_matches)}) | "
        f"{len(finished_all)} played, {len(upcoming_all)} upcoming"
    )
    return {"pl_count": len(pl_standings), "cl_count": len(cl_standings), "matches": len(all_matches)}


if __name__ == "__main__":
    run()
