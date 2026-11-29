"""02b_fetch_espn_cups_and_roster.py — Fetch official LFC shirt numbers + Carabao Cup & FA Cup fixtures from ESPN.

Uses ESPN's public keyless Soccer API (Liverpool FC team ID: 364):
  - Roster & jersey numbers: /eng.1/teams/364/roster
  - Carabao Cup (EFL League Cup): /eng.league_cup/teams/364/schedule
  - FA Cup: /eng.fa/teams/364/schedule
"""

from __future__ import annotations

import time
from typing import Any

from config import (
    RAW_DIR,
    format_season_label,
    get_season_start_year,
    http_get_json,
    normalize_team_name,
    read_json,
    utc_now_iso,
    write_json,
)

ESPN_SOCCER_BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
LFC_ESPN_ID = "364"


def _parse_espn_roster(roster_payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not roster_payload:
        return []
    athletes = roster_payload.get("athletes") or []
    out: list[dict[str, Any]] = []
    # ESPN sometimes returns flat list of athletes, or grouped by position [{items: [...]}]
    for entry in athletes:
        items = entry.get("items") if isinstance(entry, dict) and "items" in entry else [entry]
        for a in items:
            if not isinstance(a, dict):
                continue
            jersey_raw = a.get("jersey")
            jersey = int(jersey_raw) if (jersey_raw is not None and str(jersey_raw).isdigit()) else None
            full_name = (a.get("fullName") or a.get("displayName") or "").strip()
            short_name = (a.get("shortName") or a.get("lastName") or full_name).strip()
            pos_obj = a.get("position") or {}
            if full_name:
                out.append(
                    {
                        "name": full_name,
                        "short_name": short_name,
                        "first_name": (a.get("firstName") or "").strip(),
                        "last_name": (a.get("lastName") or "").strip(),
                        "shirt_number": jersey,
                        "position": pos_obj.get("abbreviation") or pos_obj.get("name") or "",
                        "nationality": (a.get("citizenship") or "").strip(),
                    }
                )
    return out


def _parse_score_val(score_obj: Any) -> int | None:
    if score_obj is None:
        return None
    if isinstance(score_obj, (int, float)):
        return int(score_obj)
    if isinstance(score_obj, dict):
        val = score_obj.get("value")
        if val is not None:
            return int(val)
        disp = score_obj.get("displayValue")
        if disp is not None and str(disp).isdigit():
            return int(disp)
    if isinstance(score_obj, str) and score_obj.isdigit():
        return int(score_obj)
    return None


def _parse_espn_schedule(
    sched_payload: dict[str, Any] | None,
    comp_code: str,
    comp_name: str,
) -> list[dict[str, Any]]:
    if not sched_payload:
        return []
    events = sched_payload.get("events") or []
    matches: list[dict[str, Any]] = []

    for idx, ev in enumerate(events, start=1):
        comps = ev.get("competitions") or []
        if not comps:
            continue
        comp = comps[0]
        competitors = comp.get("competitors") or []
        if len(competitors) < 2:
            continue

        lfc_side = None
        opp_side = None
        for c in competitors:
            team = c.get("team") or {}
            tid = str(team.get("id") or "")
            tname = (team.get("displayName") or team.get("name") or "").lower()
            if tid == LFC_ESPN_ID or "liverpool" in tname:
                lfc_side = c
            else:
                opp_side = c

        if not lfc_side or not opp_side:
            continue

        is_home = lfc_side.get("homeAway") == "home"
        opp_team = opp_side.get("team") or {}
        opp_name = normalize_team_name(
            opp_team.get("shortDisplayName") or opp_team.get("displayName") or opp_team.get("name") or "TBD"
        )

        status_type = (comp.get("status") or {}).get("type") or {}
        completed = bool(status_type.get("completed"))
        status_detail = status_type.get("shortDetail") or status_type.get("description") or ""
        utc_date = ev.get("date") or ""
        date_str = utc_date[:10]

        gf = _parse_score_val(lfc_side.get("score")) if completed else None
        ga = _parse_score_val(opp_side.get("score")) if completed else None
        gd = (gf - ga) if (gf is not None and ga is not None) else None

        # Check shootout / extra time note for knockout ties
        note = ""
        for n in comp.get("notes") or []:
            if isinstance(n, dict) and n.get("headline"):
                note = n["headline"]
                break
        if not note and status_detail and ("PEN" in status_detail.upper() or "AET" in status_detail.upper()):
            note = status_detail

        # Determine W/D/L (using winner flag for penalty shootouts if regulation ended level)
        res = None
        if completed and gd is not None:
            if gd > 0:
                res = "W"
            elif gd < 0:
                res = "L"
            else:
                if lfc_side.get("winner") is True:
                    res = "W"
                elif opp_side.get("winner") is True:
                    res = "L"
                else:
                    res = "D"

        round_name = (
            (ev.get("seasonType") or {}).get("name")
            or (comp.get("notes") or [{}])[0].get("headline", "")
            or f"Round {idx}"
        )
        # Clean generic seasonType names
        if round_name.lower() in ("regular season", "english carabao cup", "english fa cup", "fa cup"):
            round_name = status_detail if ("round" in status_detail.lower() or "final" in status_detail.lower()) else f"Match {idx}"

        matches.append(
            {
                "id": f"{comp_code}-{ev.get('id') or idx}",
                "competition": comp_name,
                "competition_code": comp_code,
                "round": round_name,
                "matchday": idx,
                "date": date_str,
                "utc_date": utc_date,
                "opponent": opp_name,
                "venue": "Home" if is_home else "Away",
                "home_away": "H" if is_home else "A",
                "status": "FINISHED" if completed else "SCHEDULED",
                "status_detail": status_detail,
                "note": note,
                "gf": gf,
                "ga": ga,
                "gd": gd,
                "result": res,
                "points": None,
                "xg": None,
                "xga": None,
                "table_position": None,
                "difficulty": 3,
            }
        )

    matches.sort(key=lambda m: (m["date"] or "9999-99-99", m["id"]))
    return matches


def run(offline: bool = False) -> dict[str, Any]:
    out_path = RAW_DIR / "espn_raw.json"
    fd_raw = read_json(RAW_DIR / "football_data_raw.json", {}) or {}
    season_year = int(fd_raw.get("season_year") or get_season_start_year())

    if offline:
        existing = read_json(out_path)
        if existing and existing.get("live"):
            print("[02b_fetch_espn_cups_and_roster] Keeping cached live ESPN payload (offline mode)")
            return existing
        stub = {
            "live": False,
            "reason": "offline mode requested",
            "season": format_season_label(season_year),
            "fetched_at": utc_now_iso(),
            "roster": [],
            "carabao_cup": [],
            "fa_cup": [],
        }
        write_json(out_path, stub)
        print("[02b_fetch_espn_cups_and_roster] Offline mode — skipping ESPN fetch")
        return stub

    payload: dict[str, Any] = {
        "live": False,
        "season_year": season_year,
        "season": format_season_label(season_year),
        "fetched_at": utc_now_iso(),
        "roster": [],
        "carabao_cup": [],
        "fa_cup": [],
        "errors": [],
    }

    # 1. Roster with official shirt numbers
    try:
        roster_data = http_get_json(f"{ESPN_SOCCER_BASE}/eng.1/teams/{LFC_ESPN_ID}/roster", timeout=15)
        payload["roster"] = _parse_espn_roster(roster_data)
        if payload["roster"]:
            payload["live"] = True
        time.sleep(0.4)
    except Exception as exc:  # noqa: BLE001
        payload["errors"].append(f"roster: {exc}")
        print(f"[02b_fetch_espn_cups_and_roster] Roster warning: {exc}")

    # 2. Carabao Cup (EFL League Cup) & FA Cup schedules (results + upcoming fixtures)
    cup_specs = [
        ("carabao_cup", "eng.league_cup", "EFL", "Carabao Cup"),
        ("fa_cup", "eng.fa", "FAC", "FA Cup"),
    ]
    for key, slug, comp_code, comp_name in cup_specs:
        by_id: dict[str, dict[str, Any]] = {}
        for url in (
            f"{ESPN_SOCCER_BASE}/{slug}/teams/{LFC_ESPN_ID}/schedule?season={season_year}",
            f"{ESPN_SOCCER_BASE}/{slug}/teams/{LFC_ESPN_ID}/schedule?fixture=true",
        ):
            try:
                data = http_get_json(url, timeout=15, retries=1)
                if data is not None:
                    payload["live"] = True
                    for match in _parse_espn_schedule(data, comp_code, comp_name):
                        # Keep only matches belonging to the active season window (Aug season_year -> Jul season_year+1)
                        dt = match.get("date") or ""
                        if dt and not (f"{season_year}-07-01" <= dt <= f"{season_year + 1}-07-01"):
                            continue
                        existing = by_id.get(match["id"])
                        if not existing or (match["status"] == "FINISHED" and existing["status"] != "FINISHED"):
                            by_id[match["id"]] = match
            except Exception as exc:  # noqa: BLE001
                payload["errors"].append(f"{key} ({url}): {exc}")
        merged = sorted(by_id.values(), key=lambda m: (m["date"] or "9999-99-99", m["id"]))
        payload[key] = merged
        time.sleep(0.4)

    write_json(out_path, payload)
    numbered = sum(1 for r in payload["roster"] if r.get("shirt_number") is not None)
    print(
        f"[02b_fetch_espn_cups_and_roster] Live ESPN fetch complete: "
        f"{numbered}/{len(payload['roster'])} shirt numbers | "
        f"Carabao Cup: {len(payload['carabao_cup'])} matches | "
        f"FA Cup: {len(payload['fa_cup'])} matches"
    )
    return payload


if __name__ == "__main__":
    run()
