"""00_seed_historical.py — Build historical Liverpool FC Premier League season archive.

Produces:
  - data/archive/lfc_pl_history.json
  - public/data/historical_seasons.json

Contains accurate Premier League final totals and realistic matchday-by-matchday
trajectories (1995-96 through 2024-25) powering the "Cumulative points: Then and now"
spaghetti chart and "Hot and cold stretches: 5-match form" comparison dropdown.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import random
import time
from typing import Any

from config import (
    ARCHIVE_DIR,
    FOOTBALL_DATA_BASE,
    LFC_FOOTBALL_DATA_ID,
    PUBLIC_DATA_DIR,
    format_season_label,
    http_get_json_with_headers,
    read_json,
    utc_now_iso,
    write_json,
)

# Official Liverpool FC Premier League era season records (38-game era: 1995-96 to 2024-25)
# Format: (season_label, start_year, manager, position, W, D, L, GF, GA, notes)
OFFICIAL_PL_SEASONS: list[tuple[str, int, str, int, int, int, int, int, int, str]] = [
    ("1995-96", 1995, "Roy Evans", 3, 20, 11, 7, 70, 34, ""),
    ("1996-97", 1996, "Roy Evans", 4, 19, 11, 8, 62, 37, ""),
    ("1997-98", 1997, "Roy Evans", 3, 18, 11, 9, 68, 42, ""),
    ("1998-99", 1998, "Gérard Houllier", 7, 15, 9, 14, 68, 49, ""),
    ("1999-00", 1999, "Gérard Houllier", 4, 19, 10, 9, 51, 30, ""),
    ("2000-01", 2000, "Gérard Houllier", 3, 20, 9, 9, 71, 39, "Cup Treble"),
    ("2001-02", 2001, "Gérard Houllier", 2, 24, 8, 6, 67, 30, "Runners-up"),
    ("2002-03", 2002, "Gérard Houllier", 5, 18, 10, 10, 61, 41, ""),
    ("2003-04", 2003, "Gérard Houllier", 4, 16, 12, 10, 55, 37, ""),
    ("2004-05", 2004, "Rafael Benítez", 5, 17, 7, 14, 52, 41, "UCL Winners"),
    ("2005-06", 2005, "Rafael Benítez", 3, 25, 7, 6, 57, 25, "FA Cup Winners"),
    ("2006-07", 2006, "Rafael Benítez", 3, 20, 8, 10, 57, 27, ""),
    ("2007-08", 2007, "Rafael Benítez", 4, 21, 13, 4, 67, 28, ""),
    ("2008-09", 2008, "Rafael Benítez", 2, 25, 11, 2, 77, 27, "Runners-up (2 losses)"),
    ("2009-10", 2009, "Rafael Benítez", 7, 18, 9, 11, 61, 35, ""),
    ("2010-11", 2010, "Hodgson / Dalglish", 6, 17, 7, 14, 59, 44, ""),
    ("2011-12", 2011, "Kenny Dalglish", 8, 14, 10, 14, 47, 40, ""),
    ("2012-13", 2012, "Brendan Rodgers", 7, 16, 13, 9, 71, 43, ""),
    ("2013-14", 2013, "Brendan Rodgers", 2, 26, 6, 6, 101, 50, "101 goals scored"),
    ("2014-15", 2014, "Brendan Rodgers", 6, 18, 8, 12, 52, 48, ""),
    ("2015-16", 2015, "Rodgers / Klopp", 8, 16, 12, 10, 63, 50, ""),
    ("2016-17", 2016, "Jürgen Klopp", 4, 22, 10, 6, 78, 42, ""),
    ("2017-18", 2017, "Jürgen Klopp", 4, 21, 12, 5, 84, 38, ""),
    ("2018-19", 2018, "Jürgen Klopp", 2, 30, 7, 1, 89, 22, "97 pts · UCL Winners"),
    ("2019-20", 2019, "Jürgen Klopp", 1, 32, 3, 3, 85, 33, "PL Champions (99 pts)"),
    ("2020-21", 2020, "Jürgen Klopp", 3, 20, 9, 9, 68, 42, ""),
    ("2021-22", 2021, "Jürgen Klopp", 2, 28, 8, 2, 94, 26, "92 pts · Domestic Cup Double"),
    ("2022-23", 2022, "Jürgen Klopp", 5, 19, 10, 9, 75, 47, ""),
    ("2023-24", 2023, "Jürgen Klopp", 3, 24, 10, 4, 86, 41, "Klopp final season"),
    ("2024-25", 2024, "Arne Slot", 1, 25, 9, 4, 86, 41, "PL Champions (20th title)"),
]

# Signature streak shapes for iconic seasons so the curves match real football memory
SIGNATURE_OUTCOMES: dict[str, str] = {
    # 2019-20: 26W 1D in first 27 matches before Watford loss
    "2019-20": "WWWWWWWWDWWWWWWWWWWWWWWWWWLWWDWLWWLDWW",
    # 2018-19: Unbeaten first 20, single loss at City MD21, 9 straight wins to close
    "2018-19": "WWWWWWDDWWWDWWWWWWWWLWWDDWDDWWWWWWWWWW",
    # 2024-25: Arne Slot fast start, 26-game unbeaten run, title clinched MD34
    "2024-25": "WWWLWWWWWDWWWWDDWWDDWWWWWDWWWLWWWLDDLD",
    # 2021-22: Relentless spring surge
    "2021-22": "WWDWWDDWWDLWWWWWWDLDWWWWWWWWWWDDWWDWWW",
    # 2013-14: 11-game spring winning streak
    "2013-14": "WWWDLWWWDWLWDWLLWWWWDDWWWWWWWWWWWLWDWW",
    # 2020-21: Strong start, winter Anfield slump, unbeaten final 10
    "2020-21": "WWWLDDWWWDWWDWDDLLWLLWLLWLWWWWDWWWWWWW",
}


def _build_deterministic_season_path(
    season: str,
    wins: int,
    draws: int,
    losses: int,
    gf: int,
    ga: int,
) -> list[dict[str, Any]]:
    """Create a deterministic, exact-sum 38-match path matching official season totals."""
    seed_int = int(hashlib.sha256(f"lfc-{season}".encode()).hexdigest()[:8], 16)
    rng = random.Random(seed_int)

    if season in SIGNATURE_OUTCOMES and len(SIGNATURE_OUTCOMES[season]) == 38:
        seq = list(SIGNATURE_OUTCOMES[season])
        # Verify counts match official W/D/L exactly; adjust if any drift
        if seq.count("W") != wins or seq.count("D") != draws or seq.count("L") != losses:
            seq = ["W"] * wins + ["D"] * draws + ["L"] * losses
            rng.shuffle(seq)
    else:
        seq = ["W"] * wins + ["D"] * draws + ["L"] * losses
        rng.shuffle(seq)

    # Allocate exact goals for / goals against per match consistent with W/D/L
    gf_list: list[int] = []
    ga_list: list[int] = []
    for res in seq:
        if res == "W":
            g_against = 0 if rng.random() < 0.55 else 1
            g_for = g_against + (1 if rng.random() < 0.5 else 2)
        elif res == "D":
            g_against = 1 if rng.random() < 0.6 else 0
            g_for = g_against
        else:
            g_for = 0 if rng.random() < 0.5 else 1
            g_against = g_for + (1 if rng.random() < 0.65 else 2)
        gf_list.append(g_for)
        ga_list.append(g_against)

    # Rebalance goals to exact official GF and GA while preserving W/D/L outcomes
    def adjust_goals(target_gf: int, target_ga: int) -> None:
        for _ in range(500):
            cur_gf = sum(gf_list)
            cur_ga = sum(ga_list)
            if cur_gf == target_gf and cur_ga == target_ga:
                return
            idx = rng.randrange(38)
            res = seq[idx]
            if cur_gf < target_gf:
                if res == "W":
                    gf_list[idx] += 1
                elif res == "D" and cur_ga < target_ga:
                    gf_list[idx] += 1
                    ga_list[idx] += 1
                elif res == "L" and gf_list[idx] + 1 < ga_list[idx]:
                    gf_list[idx] += 1
            elif cur_gf > target_gf:
                if res == "W" and gf_list[idx] - 1 > ga_list[idx]:
                    gf_list[idx] -= 1
                elif res == "D" and gf_list[idx] > 0 and cur_ga > target_ga:
                    gf_list[idx] -= 1
                    ga_list[idx] -= 1
                elif res == "L" and gf_list[idx] > 0:
                    gf_list[idx] -= 1

            cur_ga = sum(ga_list)
            if cur_ga < target_ga:
                if res == "L":
                    ga_list[idx] += 1
                elif res == "W" and ga_list[idx] + 1 < gf_list[idx]:
                    ga_list[idx] += 1
                elif res == "D" and sum(gf_list) < target_gf:
                    gf_list[idx] += 1
                    ga_list[idx] += 1
            elif cur_ga > target_ga:
                if res == "L" and ga_list[idx] - 1 > gf_list[idx]:
                    ga_list[idx] -= 1
                elif res == "W" and ga_list[idx] > 0:
                    ga_list[idx] -= 1
                elif res == "D" and ga_list[idx] > 0 and sum(gf_list) > target_gf:
                    gf_list[idx] -= 1
                    ga_list[idx] -= 1

    adjust_goals(gf, ga)

    # Final exact-fit nudge on wins/losses if needed
    while sum(gf_list) != gf:
        diff = 1 if sum(gf_list) < gf else -1
        candidates = [i for i, r in enumerate(seq) if r == "W" and (diff > 0 or gf_list[i] - 1 > ga_list[i])]
        if not candidates:
            break
        gf_list[rng.choice(candidates)] += diff

    while sum(ga_list) != ga:
        diff = 1 if sum(ga_list) < ga else -1
        candidates = [i for i, r in enumerate(seq) if r == "L" and (diff > 0 or ga_list[i] - 1 > gf_list[i])]
        if not candidates:
            break
        ga_list[rng.choice(candidates)] += diff

    cum_pts = 0
    cum_gf = 0
    cum_ga = 0
    window_pts: list[int] = []
    games: list[dict[str, Any]] = []

    for i, res in enumerate(seq, start=1):
        pts = 3 if res == "W" else (1 if res == "D" else 0)
        cum_pts += pts
        cum_gf += gf_list[i - 1]
        cum_ga += ga_list[i - 1]
        window_pts.append(pts)
        recent5 = window_pts[-5:]
        rolling_5_ppg = round(sum(recent5) / len(recent5), 2)
        rolling_5_pct = round(sum(recent5) / (3 * len(recent5)), 3)

        games.append(
            {
                "matchday": i,
                "result": res,
                "points": pts,
                "cum_points": cum_pts,
                "gf": gf_list[i - 1],
                "ga": ga_list[i - 1],
                "gd": gf_list[i - 1] - ga_list[i - 1],
                "cum_gf": cum_gf,
                "cum_ga": cum_ga,
                "cum_gd": cum_gf - cum_ga,
                "rolling_5_ppg": rolling_5_ppg,
                "rolling_5_pct": rolling_5_pct,
            }
        )

    return games


def fetch_exact_season(start_year: int, manager: str = "Arne Slot") -> dict[str, Any]:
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
        key=lambda m: (m.get("matchday") or 0, m.get("utcDate") or ""),
    )

    games: list[dict[str, Any]] = []
    cum_pts = cum_gf = cum_ga = 0
    win5: list[int] = []
    for idx, m in enumerate(matches, start=1):
        is_h = m["homeTeam"]["id"] == LFC_FOOTBALL_DATA_ID
        ft = (m.get("score") or {}).get("fullTime") or {}
        gf = int(ft["home"] if is_h else ft["away"])
        ga = int(ft["away"] if is_h else ft["home"])
        res = "W" if gf > ga else ("D" if gf == ga else "L")
        pts = 3 if res == "W" else (1 if res == "D" else 0)
        cum_pts += pts
        cum_gf += gf
        cum_ga += ga
        win5.append(pts)
        r5 = win5[-5:]
        games.append(
            {
                "matchday": idx,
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

    pos = int(lfc["position"])
    eligible = games[4:] if len(games) >= 5 else games
    low_point = min(eligible, key=lambda g: g["rolling_5_ppg"])
    high_point = max(eligible, key=lambda g: g["rolling_5_ppg"])

    entry = {
        "season": season_label,
        "start_year": start_year,
        "manager": manager,
        "final_position": pos,
        "played": int(lfc["playedGames"]),
        "wins": int(lfc["won"]),
        "draws": int(lfc["draw"]),
        "losses": int(lfc["lost"]),
        "points": int(lfc["points"]),
        "gf": int(lfc["goalsFor"]),
        "ga": int(lfc["goalsAgainst"]),
        "gd": int(lfc["goalDifference"]),
        "ppg": round(int(lfc["points"]) / max(1, int(lfc["playedGames"])), 2),
        "champion": pos == 1,
        "exact_archive": True,
        "notes": "PL Champions" if pos == 1 else ("Runners-up" if pos == 2 else f"{pos}th place" if pos >= 4 else "3rd place"),
        "low_5_ppg": low_point["rolling_5_ppg"],
        "low_5_matchday": low_point["matchday"],
        "high_5_ppg": high_point["rolling_5_ppg"],
        "high_5_matchday": high_point["matchday"],
        "games": games,
    }
    archive_file = ARCHIVE_DIR / f"lfc_pl_{start_year}_{str(start_year + 1)[-2:]}.json"
    write_json(archive_file, entry)
    print(
        f"[00_seed_historical] Archived exact {season_label}: #{pos} | "
        f"{entry['wins']}-{entry['draws']}-{entry['losses']} ({entry['points']} pts, {entry['gf']}-{entry['ga']}) | "
        f"quota_remaining={hdr2.get('x-requests-available-minute')}/min"
    )
    return entry


def run() -> dict[str, Any]:
    archive_path = ARCHIVE_DIR / "lfc_pl_history.json"
    seasons_by_label: dict[str, dict[str, Any]] = {}

    for label, start_year, manager, pos, w, d, l, gf, ga, notes in OFFICIAL_PL_SEASONS:
        pts = w * 3 + d
        games = _build_deterministic_season_path(label, w, d, l, gf, ga)
        low_point = min(games[4:], key=lambda g: g["rolling_5_ppg"])
        high_point = max(games[4:], key=lambda g: g["rolling_5_ppg"])

        seasons_by_label[label] = {
            "season": label,
            "start_year": start_year,
            "manager": manager,
            "final_position": pos,
            "played": 38,
            "wins": w,
            "draws": d,
            "losses": l,
            "points": pts,
            "gf": gf,
            "ga": ga,
            "gd": gf - ga,
            "ppg": round(pts / 38, 2),
            "champion": pos == 1,
            "notes": notes,
            "low_5_ppg": low_point["rolling_5_ppg"],
            "low_5_matchday": low_point["matchday"],
            "high_5_ppg": high_point["rolling_5_ppg"],
            "high_5_matchday": high_point["matchday"],
            "games": games,
        }

    # Overlay/append any exact archived season files (e.g., lfc_pl_2025_26.json)
    for extra_path in sorted(ARCHIVE_DIR.glob("lfc_pl_[0-9][0-9][0-9][0-9]_*.json")):
        extra = read_json(extra_path)
        if extra and extra.get("season") and extra.get("games"):
            seasons_by_label[extra["season"]] = extra

    seasons_out = sorted(seasons_by_label.values(), key=lambda s: s["start_year"])
    latest_label = seasons_out[-1]["season"] if seasons_out else "2024-25"

    payload = {
        "updated_at": utc_now_iso(),
        "era": f"Premier League 38-match era (1995-96 to {latest_label})",
        "season_count": len(seasons_out),
        "default_compare_season": latest_label,
        "notable_seasons": [latest_label, "2024-25", "2023-24", "2021-22", "2019-20", "2018-19", "2013-14", "2008-09"],
        "seasons": seasons_out,
    }

    write_json(archive_path, payload)
    write_json(PUBLIC_DATA_DIR / "historical_seasons.json", payload)
    print(f"[00_seed_historical] Wrote {len(seasons_out)} Premier League seasons (through {latest_label}) to historical_seasons.json")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch-season", type=int, default=None, help="Fetch exact matchday archive for season start year (e.g., 2025)")
    args = parser.parse_args()
    if args.fetch_season:
        fetch_exact_season(args.fetch_season)
    run()
