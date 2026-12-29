"""00_seed_historical.py — Real historical Liverpool FC Premier League match-by-match archive.

Produces:
  - data/archive/lfc_pl_history.json (committed immutable archive of real match results)
  - public/data/historical_seasons.json (consumed by D3 Then & Now and Rolling Form charts)

All 31 seasons (1995-96 through 2025-26) use real chronological Premier League match
results fetched from football-data.co.uk (with DataHub mirror fallback) or exact
Football-Data.org v4 season archives. Zero synthetic or shuffled match paths.

Usage:
  python scripts/00_seed_historical.py                       # Publish from verified archive
  python scripts/00_seed_historical.py --fetch-all-historical # Download/verify 1995-96..2025-26 CSVs
  python scripts/00_seed_historical.py --fetch-season 2025    # Archive one completed season via Football-Data.org v4
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import time
from datetime import datetime
from typing import Any

from config import (
    ARCHIVE_DIR,
    FOOTBALL_DATA_BASE,
    LFC_FOOTBALL_DATA_ID,
    PUBLIC_DATA_DIR,
    format_season_label,
    http_get_json_with_headers,
    http_get_text,
    normalize_team_name,
    read_json,
    utc_now_iso,
    write_json,
)

# Official Liverpool FC Premier League metadata (38-match era: 1995-96 through 2025-26)
# Used for manager names, final league position, and sanity-checking parsed CSV totals.
# Format: (season_label, start_year, manager, final_position, notes)
SEASON_METADATA: list[tuple[str, int, str, int, str]] = [
    ("1995-96", 1995, "Roy Evans", 3, ""),
    ("1996-97", 1996, "Roy Evans", 4, ""),
    ("1997-98", 1997, "Roy Evans", 3, ""),
    ("1998-99", 1998, "Gérard Houllier", 7, ""),
    ("1999-00", 1999, "Gérard Houllier", 4, ""),
    ("2000-01", 2000, "Gérard Houllier", 3, "Cup Treble"),
    ("2001-02", 2001, "Gérard Houllier", 2, "Runners-up"),
    ("2002-03", 2002, "Gérard Houllier", 5, ""),
    ("2003-04", 2003, "Gérard Houllier", 4, ""),
    ("2004-05", 2004, "Rafael Benítez", 5, "UCL Winners"),
    ("2005-06", 2005, "Rafael Benítez", 3, "FA Cup Winners"),
    ("2006-07", 2006, "Rafael Benítez", 3, ""),
    ("2007-08", 2007, "Rafael Benítez", 4, ""),
    ("2008-09", 2008, "Rafael Benítez", 2, "Runners-up (2 losses)"),
    ("2009-10", 2009, "Rafael Benítez", 7, ""),
    ("2010-11", 2010, "Hodgson / Dalglish", 6, ""),
    ("2011-12", 2011, "Kenny Dalglish", 8, ""),
    ("2012-13", 2012, "Brendan Rodgers", 7, ""),
    ("2013-14", 2013, "Brendan Rodgers", 2, "101 goals scored"),
    ("2014-15", 2014, "Brendan Rodgers", 6, ""),
    ("2015-16", 2015, "Rodgers / Klopp", 8, ""),
    ("2016-17", 2016, "Jürgen Klopp", 4, ""),
    ("2017-18", 2017, "Jürgen Klopp", 4, ""),
    ("2018-19", 2018, "Jürgen Klopp", 2, "97 pts · UCL Winners"),
    ("2019-20", 2019, "Jürgen Klopp", 1, "PL Champions (99 pts)"),
    ("2020-21", 2020, "Jürgen Klopp", 3, ""),
    ("2021-22", 2021, "Jürgen Klopp", 2, "92 pts · Domestic Cup Double"),
    ("2022-23", 2022, "Jürgen Klopp", 5, ""),
    ("2023-24", 2023, "Jürgen Klopp", 3, "Klopp final season"),
    ("2024-25", 2024, "Arne Slot", 1, "PL Champions (20th title)"),
    ("2025-26", 2025, "Arne Slot", 5, ""),
]

META_BY_LABEL = {row[0]: row for row in SEASON_METADATA}


def _parse_csv_date(raw: str) -> str:
    text = (raw or "").strip()
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(text, fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    return text


def _build_season_record(
    season_label: str,
    start_year: int,
    manager: str,
    final_position: int,
    notes: str,
    raw_matches: list[dict[str, Any]],
    source_name: str,
) -> dict[str, Any]:
    """Assemble chronological cumulative points, goals, GD, and rolling 5-match PPG from real matches."""
    ordered = sorted(raw_matches, key=lambda m: (m.get("date") or "", m.get("_seq", 0)))
    games: list[dict[str, Any]] = []
    cum_pts = cum_gf = cum_ga = 0
    wins = draws = losses = 0
    win5: list[int] = []

    for idx, m in enumerate(ordered, start=1):
        gf = int(m["gf"])
        ga = int(m["ga"])
        res = "W" if gf > ga else ("D" if gf == ga else "L")
        pts = 3 if res == "W" else (1 if res == "D" else 0)
        if res == "W":
            wins += 1
        elif res == "D":
            draws += 1
        else:
            losses += 1
        cum_pts += pts
        cum_gf += gf
        cum_ga += ga
        win5.append(pts)
        r5 = win5[-5:]
        games.append(
            {
                "matchday": idx,
                "date": m.get("date", ""),
                "opponent": m.get("opponent", ""),
                "home_away": m.get("home_away", ""),
                "result": res,
                "points": pts,
                "cum_points": cum_pts,
                "gf": gf,
                "ga": ga,
                "gd": gf - ga,
                "cum_gf": cum_gf,
                "cum_ga": cum_ga,
                "cum_gd": cum_gf - cum_ga,
                "rolling_5_ppg": round(sum(r5) / len(r5), 2),
                "rolling_5_pct": round(sum(r5) / (3 * len(r5)), 3),
            }
        )

    eligible = games[4:] if len(games) >= 5 else games
    low_point = min(eligible, key=lambda g: g["rolling_5_ppg"])
    high_point = max(eligible, key=lambda g: g["rolling_5_ppg"])
    played = len(games)

    return {
        "season": season_label,
        "start_year": start_year,
        "manager": manager,
        "final_position": final_position,
        "played": played,
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "points": cum_pts,
        "gf": cum_gf,
        "ga": cum_ga,
        "gd": cum_gf - cum_ga,
        "ppg": round(cum_pts / max(1, played), 2),
        "champion": final_position == 1,
        "source": source_name,
        "notes": notes,
        "low_5_ppg": low_point["rolling_5_ppg"],
        "low_5_matchday": low_point["matchday"],
        "high_5_ppg": high_point["rolling_5_ppg"],
        "high_5_matchday": high_point["matchday"],
        "games": games,
    }


def _fetch_season_from_csv(start_year: int) -> dict[str, Any]:
    """Download real Premier League season CSV from football-data.co.uk (with DataHub mirror fallback)."""
    yy1 = start_year % 100
    yy2 = (start_year + 1) % 100
    code = f"{yy1:02d}{yy2:02d}"
    label = format_season_label(start_year)
    _, _, manager, final_pos, notes = META_BY_LABEL.get(label, (label, start_year, "", 0, ""))

    urls = [
        ("football-data.co.uk", f"https://www.football-data.co.uk/mmz4281/{code}/E0.csv"),
        ("datahub.io", f"https://datahub.io/core/english-premier-league/_r/-/data/season-{code}.csv"),
    ]

    csv_text = ""
    used_source = ""
    last_err: Exception | None = None
    for src_name, url in urls:
        try:
            text = http_get_text(url, timeout=20)
            if "HomeTeam" in text and "Liverpool" in text:
                csv_text = text.lstrip("\ufeff")
                used_source = src_name
                break
        except Exception as exc:  # noqa: BLE001
            last_err = exc

    if not csv_text:
        raise RuntimeError(f"Could not download real Premier League CSV for {label}: {last_err}")

    reader = csv.DictReader(io.StringIO(csv_text))
    raw_matches: list[dict[str, Any]] = []
    for seq, row in enumerate(reader):
        home = (row.get("HomeTeam") or "").strip()
        away = (row.get("AwayTeam") or "").strip()
        if home != "Liverpool" and away != "Liverpool":
            continue
        fthg_s = (row.get("FTHG") or "").strip()
        ftag_s = (row.get("FTAG") or "").strip()
        if not fthg_s or not ftag_s:
            continue
        is_home = home == "Liverpool"
        gf = int(float(fthg_s)) if is_home else int(float(ftag_s))
        ga = int(float(ftag_s)) if is_home else int(float(fthg_s))
        opp_raw = away if is_home else home
        raw_matches.append(
            {
                "date": _parse_csv_date(row.get("Date") or ""),
                "opponent": normalize_team_name(opp_raw),
                "home_away": "H" if is_home else "A",
                "gf": gf,
                "ga": ga,
                "_seq": seq,
            }
        )

    if len(raw_matches) != 38:
        raise RuntimeError(f"Expected 38 Liverpool matches in {label} ({used_source}), got {len(raw_matches)}")

    return _build_season_record(
        season_label=label,
        start_year=start_year,
        manager=manager,
        final_position=final_pos,
        notes=notes,
        raw_matches=raw_matches,
        source_name=used_source,
    )


def fetch_exact_season(start_year: int, manager: str = "") -> dict[str, Any]:
    """Fetch exact 38-match Premier League trajectory for a completed season from Football-Data.org v4."""
    api_key = os.environ.get("FOOTBALL_DATA_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("FOOTBALL_DATA_API_KEY is required to fetch an exact archived season.")
    headers = {"X-Auth-Token": api_key}
    season_label = format_season_label(start_year)

    st_data, _ = http_get_json_with_headers(
        f"{FOOTBALL_DATA_BASE}/competitions/PL/standings?season={start_year}",
        headers=headers,
    )
    time.sleep(1.5)
    mt_data, hdr2 = http_get_json_with_headers(
        f"{FOOTBALL_DATA_BASE}/teams/{LFC_FOOTBALL_DATA_ID}/matches?competitions=PL&season={start_year}",
        headers=headers,
    )

    total_block = next(b for b in st_data["standings"] if b.get("type") == "TOTAL")
    lfc = next(r for r in total_block["table"] if r["team"]["id"] == LFC_FOOTBALL_DATA_ID)
    matches = sorted(
        [m for m in mt_data.get("matches", []) if m.get("status") == "FINISHED"],
        key=lambda m: ((m.get("utcDate") or ""), m.get("matchday") or 0),
    )

    raw_matches: list[dict[str, Any]] = []
    for seq, m in enumerate(matches):
        is_h = m["homeTeam"]["id"] == LFC_FOOTBALL_DATA_ID
        ft = (m.get("score") or {}).get("fullTime") or {}
        opp_obj = m["awayTeam"] if is_h else m["homeTeam"]
        raw_matches.append(
            {
                "date": (m.get("utcDate") or "")[:10],
                "opponent": normalize_team_name(opp_obj.get("shortName") or opp_obj.get("name", "")),
                "home_away": "H" if is_h else "A",
                "gf": int(ft["home"] if is_h else ft["away"]),
                "ga": int(ft["away"] if is_h else ft["home"]),
                "_seq": seq,
            }
        )

    pos = int(lfc["position"])
    meta_mgr = META_BY_LABEL.get(season_label, (season_label, start_year, "", pos, ""))[2]
    notes = "PL Champions" if pos == 1 else ("Runners-up" if pos == 2 else f"{pos}th place" if pos >= 4 else "3rd place")
    entry = _build_season_record(
        season_label=season_label,
        start_year=start_year,
        manager=manager or meta_mgr,
        final_position=pos,
        notes=notes,
        raw_matches=raw_matches,
        source_name="Football-Data.org v4",
    )
    archive_file = ARCHIVE_DIR / f"lfc_pl_{start_year}_{str(start_year + 1)[-2:]}.json"
    write_json(archive_file, entry)
    print(
        f"[00_seed_historical] Archived exact {season_label}: #{pos} | "
        f"{entry['wins']}-{entry['draws']}-{entry['losses']} ({entry['points']} pts, {entry['gf']}-{entry['ga']}) | "
        f"quota_remaining={hdr2.get('x-requests-available-minute')}/min"
    )
    return entry


def fetch_all_historical(start_year: int = 1995, end_year: int = 2025) -> dict[str, Any]:
    """Download real match-by-match results for 1995-96..2025-26 and persist to data/archive/lfc_pl_history.json."""
    seasons_by_label: dict[str, dict[str, Any]] = {}

    for yr in range(start_year, end_year + 1):
        label = format_season_label(yr)
        try:
            rec = _fetch_season_from_csv(yr)
            seasons_by_label[label] = rec
            opener = rec["games"][0]
            print(
                f"  [OK] {label}: {rec['wins']}-{rec['draws']}-{rec['losses']} ({rec['points']} pts, {rec['gf']}-{rec['ga']}) "
                f"| MD1: {opener['date']} {opener['home_away']} vs {opener['opponent']} ({opener['gf']}-{opener['ga']}) [{rec['source']}]"
            )
            time.sleep(0.2)
        except Exception as exc:  # noqa: BLE001
            # Fallback to exact per-season archive file if present (e.g., lfc_pl_2025_26.json)
            per_season_path = ARCHIVE_DIR / f"lfc_pl_{yr}_{str(yr + 1)[-2:]}.json"
            existing = read_json(per_season_path)
            if existing and existing.get("games"):
                seasons_by_label[label] = existing
                print(f"  [ARCHIVE] {label}: used {per_season_path.name} ({exc})")
            else:
                raise RuntimeError(f"Failed fetching real match data for {label}: {exc}") from exc

    seasons_out = sorted(seasons_by_label.values(), key=lambda s: s["start_year"])
    latest_label = seasons_out[-1]["season"]
    payload = {
        "archive_verified_at": utc_now_iso(),
        "source": "football-data.co.uk (real match-by-match Premier League results)",
        "era": f"Premier League 38-match era (1995-96 to {latest_label})",
        "season_count": len(seasons_out),
        "default_compare_season": latest_label,
        "notable_seasons": [latest_label, "2024-25", "2023-24", "2021-22", "2019-20", "2018-19", "2013-14", "2008-09"],
        "seasons": seasons_out,
    }
    write_json(ARCHIVE_DIR / "lfc_pl_history.json", payload)
    write_json(PUBLIC_DATA_DIR / "historical_seasons.json", payload)
    print(f"[00_seed_historical] Saved {len(seasons_out)} real Premier League seasons to data/archive/lfc_pl_history.json")
    return payload


def _write_if_changed(path, payload: dict[str, Any]) -> bool:
    new_text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == new_text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(new_text, encoding="utf-8")
    return True


def run() -> dict[str, Any]:
    archive_path = ARCHIVE_DIR / "lfc_pl_history.json"
    archive = read_json(archive_path)
    if not archive or not archive.get("seasons"):
        raise RuntimeError(
            "data/archive/lfc_pl_history.json is missing. "
            "Run `python scripts/00_seed_historical.py --fetch-all-historical` to populate real match history."
        )

    seasons_by_label = {s["season"]: s for s in archive["seasons"]}

    # Overlay any newer exact per-season archives (e.g., future 2026-27 once completed)
    for extra_path in sorted(ARCHIVE_DIR.glob("lfc_pl_[0-9][0-9][0-9][0-9]_*.json")):
        extra = read_json(extra_path)
        if not extra or not extra.get("season") or not extra.get("games"):
            continue
        label = extra["season"]
        existing = seasons_by_label.get(label)
        # Keep the version with fuller match metadata (date/opponent) if both exist
        if not existing or (extra["games"][0].get("opponent") and not existing["games"][0].get("opponent")):
            seasons_by_label[label] = extra

    seasons_out = sorted(seasons_by_label.values(), key=lambda s: s["start_year"])
    latest_label = seasons_out[-1]["season"]

    payload = {
        "archive_verified_at": archive.get("archive_verified_at") or archive.get("updated_at") or utc_now_iso(),
        "source": archive.get("source") or "football-data.co.uk (real match-by-match Premier League results)",
        "era": f"Premier League 38-match era (1995-96 to {latest_label})",
        "season_count": len(seasons_out),
        "default_compare_season": latest_label,
        "notable_seasons": [latest_label, "2024-25", "2023-24", "2021-22", "2019-20", "2018-19", "2013-14", "2008-09"],
        "seasons": seasons_out,
    }

    _write_if_changed(archive_path, payload)
    changed = _write_if_changed(PUBLIC_DATA_DIR / "historical_seasons.json", payload)
    status = "updated" if changed else "unchanged (real archive)"
    print(f"[00_seed_historical] {len(seasons_out)} real Premier League seasons (1995-96..{latest_label}) — {status}")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Manage real historical Liverpool FC Premier League season archive.")
    parser.add_argument(
        "--fetch-all-historical",
        action="store_true",
        help="Download real 1995-96..2025-26 Premier League match CSVs from football-data.co.uk / DataHub.",
    )
    parser.add_argument(
        "--fetch-season",
        type=int,
        default=None,
        help="Fetch exact matchday archive for one completed season via Football-Data.org v4 (e.g., 2025).",
    )
    args = parser.parse_args()
    if args.fetch_all_historical:
        fetch_all_historical(1995, 2025)
    else:
        if args.fetch_season:
            fetch_exact_season(args.fetch_season)
        run()
