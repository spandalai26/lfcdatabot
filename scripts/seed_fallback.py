"""seed_fallback.py — Coherent fallback Liverpool FC data when offline or before FOOTBALL_DATA_API_KEY is added.

Live data from FPL API and Football-Data.org v4 always overrides these values when available.
"""

from __future__ import annotations

from typing import Any


def get_fallback_pl_standings() -> list[dict[str, Any]]:
    rows = [
        (1, "Liverpool", 12, 9, 2, 1, 27, 9, "WWDWW"),
        (2, "Arsenal", 12, 8, 3, 1, 24, 10, "WDWWW"),
        (3, "Man City", 12, 8, 2, 2, 26, 13, "WWLWW"),
        (4, "Chelsea", 12, 7, 3, 2, 23, 13, "WWDWD"),
        (5, "Aston Villa", 12, 6, 4, 2, 20, 14, "DWWLD"),
        (6, "Newcastle", 12, 6, 3, 3, 19, 13, "WLWWD"),
        (7, "Brighton", 12, 5, 5, 2, 19, 15, "DDWWD"),
        (8, "Nott'm Forest", 12, 6, 2, 4, 16, 13, "WLLWW"),
        (9, "Spurs", 12, 5, 3, 4, 22, 16, "LWWLD"),
        (10, "Bournemouth", 12, 5, 3, 4, 17, 16, "WLWDD"),
        (11, "Fulham", 12, 5, 3, 4, 16, 15, "DWLWD"),
        (12, "Brentford", 12, 5, 2, 5, 20, 19, "WLWLW"),
        (13, "Man Utd", 12, 4, 4, 4, 14, 15, "DLDWW"),
        (14, "Crystal Palace", 12, 3, 5, 4, 13, 15, "DDWLL"),
        (15, "West Ham", 12, 3, 4, 5, 14, 20, "LDWLD"),
        (16, "Everton", 12, 3, 4, 5, 12, 17, "DWLDL"),
        (17, "Leeds", 12, 3, 3, 6, 13, 21, "LLDWL"),
        (18, "Wolves", 12, 2, 3, 7, 12, 23, "LLDLW"),
        (19, "Burnley", 12, 2, 2, 8, 10, 22, "LLLWD"),
        (20, "Sunderland", 12, 1, 3, 8, 9, 23, "LDLLL"),
    ]
    out = []
    for pos, team, p, w, d, l, gf, ga, form in rows:
        pts = w * 3 + d
        out.append(
            {
                "position": pos,
                "team": team,
                "is_lfc": team == "Liverpool",
                "played": p,
                "won": w,
                "drawn": d,
                "lost": l,
                "gf": gf,
                "ga": ga,
                "gd": gf - ga,
                "points": pts,
                "ppg": round(pts / p, 2),
                "form": form,
                "zone": (
                    "ucl" if pos <= 4 else ("uel" if pos == 5 else ("relegation" if pos >= 18 else "mid"))
                ),
            }
        )
    return out


def get_fallback_cl_standings() -> list[dict[str, Any]]:
    rows = [
        (1, "Liverpool", 5, 4, 1, 0, 12, 3, "WWWDW"),
        (2, "Inter Milan", 5, 4, 1, 0, 9, 2, "DWWWW"),
        (3, "Barcelona", 5, 4, 0, 1, 15, 6, "LWWWW"),
        (4, "Arsenal", 5, 3, 2, 0, 10, 3, "DWDWW"),
        (5, "Bayern Munich", 5, 3, 1, 1, 13, 7, "WLDWW"),
        (6, "Real Madrid", 5, 3, 1, 1, 11, 6, "WLWDW"),
        (7, "Atletico Madrid", 5, 3, 1, 1, 9, 5, "WLWDW"),
        (8, "Bayer Leverkusen", 5, 3, 1, 1, 10, 6, "WWDLW"),
        (9, "PSG", 5, 3, 0, 2, 9, 6, "WLLWW"),
        (10, "Borussia Dortmund", 5, 3, 0, 2, 11, 8, "WWLWL"),
        (11, "AC Milan", 5, 2, 2, 1, 8, 6, "LDWDW"),
        (12, "Man City", 5, 2, 2, 1, 10, 8, "DWWLD"),
    ]
    out = []
    for pos, team, p, w, d, l, gf, ga, form in rows:
        pts = w * 3 + d
        out.append(
            {
                "position": pos,
                "team": team,
                "is_lfc": team == "Liverpool",
                "played": p,
                "won": w,
                "drawn": d,
                "lost": l,
                "gf": gf,
                "ga": ga,
                "gd": gf - ga,
                "points": pts,
                "form": form,
                "zone": "top8" if pos <= 8 else ("playoff" if pos <= 24 else "eliminated"),
            }
        )
    return out


def get_fallback_matches(season_year: int) -> list[dict[str, Any]]:
    y0 = season_year
    y1 = season_year + 1
    pl_played = [
        (1, f"{y0}-08-16", "Bournemouth", "H", 3, 1, 2.42, 0.78, 2),
        (2, f"{y0}-08-24", "Newcastle", "A", 2, 1, 1.85, 1.12, 1),
        (3, f"{y0}-08-31", "Arsenal", "H", 1, 1, 1.64, 1.29, 2),
        (4, f"{y0}-09-14", "Burnley", "A", 3, 0, 2.71, 0.44, 1),
        (5, f"{y0}-09-20", "Everton", "H", 2, 0, 2.18, 0.62, 1),
        (6, f"{y0}-09-27", "Crystal Palace", "A", 1, 2, 1.72, 1.38, 2),
        (7, f"{y0}-10-04", "Chelsea", "H", 2, 1, 2.09, 1.15, 1),
        (8, f"{y0}-10-19", "Man Utd", "H", 3, 0, 2.86, 0.71, 1),
        (9, f"{y0}-10-25", "Brentford", "A", 2, 1, 1.93, 1.04, 1),
        (10, f"{y0}-11-01", "Aston Villa", "H", 2, 0, 2.25, 0.69, 1),
        (11, f"{y0}-11-09", "Man City", "A", 2, 2, 1.78, 1.66, 1),
        (12, f"{y0}-11-22", "Nott'm Forest", "H", 4, 0, 3.04, 0.51, 1),
    ]
    pl_upcoming = [
        (13, f"{y0}-11-30", "West Ham", "A", 2),
        (14, f"{y0}-12-03", "Sunderland", "H", 2),
        (15, f"{y0}-12-07", "Leeds", "A", 2),
        (16, f"{y0}-12-13", "Brighton", "H", 3),
        (17, f"{y0}-12-20", "Spurs", "A", 4),
        (18, f"{y0}-12-27", "Wolves", "H", 2),
        (19, f"{y1}-01-01", "Fulham", "H", 2),
        (20, f"{y1}-01-04", "Arsenal", "A", 5),
        (21, f"{y1}-01-17", "Burnley", "H", 2),
        (22, f"{y1}-01-24", "Bournemouth", "A", 3),
    ]
    cl_played = [
        (1, f"{y0}-09-17", "AC Milan", "A", 3, 1, 2.34, 0.92),
        (2, f"{y0}-10-01", "Atletico Madrid", "H", 2, 0, 2.02, 0.65),
        (3, f"{y0}-10-22", "RB Leipzig", "A", 2, 1, 1.88, 1.01),
        (4, f"{y0}-11-05", "Bayer Leverkusen", "H", 1, 1, 1.95, 0.98),
        (5, f"{y0}-11-26", "Real Madrid", "H", 4, 0, 2.91, 0.64),
    ]
    cl_upcoming = [
        (6, f"{y0}-12-10", "Inter Milan", "A", 4),
        (7, f"{y1}-01-21", "Marseille", "A", 3),
        (8, f"{y1}-01-28", "PSV Eindhoven", "H", 2),
    ]

    matches: list[dict[str, Any]] = []
    for md, dt, opp, venue, gf, ga, xg, xga, table_pos in pl_played:
        res = "W" if gf > ga else ("D" if gf == ga else "L")
        matches.append(
            {
                "id": f"PL-{md}",
                "competition": "Premier League",
                "competition_code": "PL",
                "matchday": md,
                "date": dt,
                "utc_date": f"{dt}T15:00:00Z",
                "opponent": opp,
                "venue": "Home" if venue == "H" else "Away",
                "home_away": venue,
                "status": "FINISHED",
                "gf": gf,
                "ga": ga,
                "gd": gf - ga,
                "result": res,
                "points": 3 if res == "W" else (1 if res == "D" else 0),
                "xg": xg,
                "xga": xga,
                "table_position": table_pos,
                "difficulty": 3,
            }
        )
    for md, dt, opp, venue, fdr in pl_upcoming:
        matches.append(
            {
                "id": f"PL-{md}",
                "competition": "Premier League",
                "competition_code": "PL",
                "matchday": md,
                "date": dt,
                "utc_date": f"{dt}T15:00:00Z",
                "opponent": opp,
                "venue": "Home" if venue == "H" else "Away",
                "home_away": venue,
                "status": "SCHEDULED",
                "gf": None,
                "ga": None,
                "gd": None,
                "result": None,
                "points": None,
                "xg": None,
                "xga": None,
                "table_position": None,
                "difficulty": fdr,
            }
        )
    for md, dt, opp, venue, gf, ga, xg, xga in cl_played:
        res = "W" if gf > ga else ("D" if gf == ga else "L")
        matches.append(
            {
                "id": f"CL-{md}",
                "competition": "Champions League",
                "competition_code": "CL",
                "matchday": md,
                "date": dt,
                "utc_date": f"{dt}T20:00:00Z",
                "opponent": opp,
                "venue": "Home" if venue == "H" else "Away",
                "home_away": venue,
                "status": "FINISHED",
                "gf": gf,
                "ga": ga,
                "gd": gf - ga,
                "result": res,
                "points": 3 if res == "W" else (1 if res == "D" else 0),
                "xg": xg,
                "xga": xga,
                "table_position": 1,
                "difficulty": 4,
            }
        )
    for md, dt, opp, venue, fdr in cl_upcoming:
        matches.append(
            {
                "id": f"CL-{md}",
                "competition": "Champions League",
                "competition_code": "CL",
                "matchday": md,
                "date": dt,
                "utc_date": f"{dt}T20:00:00Z",
                "opponent": opp,
                "venue": "Home" if venue == "H" else "Away",
                "home_away": venue,
                "status": "SCHEDULED",
                "gf": None,
                "ga": None,
                "gd": None,
                "result": None,
                "points": None,
                "xg": None,
                "xga": None,
                "table_position": None,
                "difficulty": fdr,
            }
        )
    matches.sort(key=lambda m: (m["date"], m["id"]))
    return matches


def get_fallback_players() -> list[dict[str, Any]]:
    # (name, web_name, pos, shirt, nationality, mins, g, a, xg, xa, cs, xgc, saves, bonus, bps, yc, rc, status, news, xgi_series)
    raw = [
        ("Mohamed Salah", "M. Salah", "MID", 11, "Egypt", 1068, 9, 6, 7.82, 4.91, 6, 8.9, 0, 18, 368, 1, 0, "a", "", [0.95, 0.72, 0.58, 1.18, 0.84, 0.41, 1.05, 1.32, 0.88, 0.91, 1.14, 1.48]),
        ("Florian Wirtz", "Wirtz", "MID", 7, "Germany", 984, 5, 7, 4.41, 5.84, 6, 8.2, 0, 14, 312, 1, 0, "a", "", [0.64, 0.82, 0.45, 0.91, 0.76, 0.38, 0.89, 1.08, 0.74, 0.83, 0.69, 1.26]),
        ("Alexander Isak", "Isak", "FWD", 9, "Sweden", 912, 7, 2, 6.95, 1.84, 5, 7.4, 0, 12, 286, 1, 0, "a", "", [0.88, 0.61, 0.49, 0.94, 0.72, 0.33, 0.85, 1.12, 0.68, 0.79, 0.74, 1.19]),
        ("Cody Gakpo", "Gakpo", "FWD", 18, "Netherlands", 865, 4, 3, 3.92, 2.65, 5, 7.1, 0, 9, 241, 1, 0, "a", "", [0.52, 0.48, 0.35, 0.68, 0.59, 0.29, 0.62, 0.74, 0.51, 0.66, 0.44, 0.87]),
        ("Hugo Ekitike", "Ekitike", "FWD", 22, "France", 610, 3, 2, 3.18, 1.42, 4, 4.9, 0, 6, 184, 0, 0, "a", "", [0.31, 0.44, 0.28, 0.55, 0.48, 0.22, 0.54, 0.67, 0.46, 0.52, 0.39, 0.78]),
        ("Dominik Szoboszlai", "Szoboszlai", "MID", 8, "Hungary", 996, 3, 4, 2.74, 3.51, 6, 8.3, 0, 8, 258, 2, 0, "a", "", [0.46, 0.54, 0.38, 0.62, 0.51, 0.31, 0.49, 0.68, 0.42, 0.58, 0.47, 0.73]),
        ("Alexis Mac Allister", "Mac Allister", "MID", 10, "Argentina", 942, 2, 3, 1.85, 2.96, 6, 7.9, 0, 7, 249, 3, 0, "a", "", [0.34, 0.41, 0.29, 0.48, 0.39, 0.25, 0.44, 0.53, 0.38, 0.46, 0.35, 0.59]),
        ("Ryan Gravenberch", "Gravenberch", "MID", 38, "Netherlands", 1045, 1, 2, 0.94, 1.88, 6, 8.7, 0, 10, 274, 2, 0, "a", "", [0.22, 0.28, 0.19, 0.31, 0.25, 0.16, 0.27, 0.34, 0.24, 0.29, 0.21, 0.36]),
        ("Curtis Jones", "Jones", "MID", 17, "England", 538, 1, 2, 1.12, 1.36, 3, 4.5, 0, 4, 152, 1, 0, "a", "", [0.18, 0.25, 0.14, 0.33, 0.29, 0.19, 0.26, 0.31, 0.22, 0.28, 0.24, 0.39]),
        ("Virgil van Dijk", "van Dijk", "DEF", 4, "Netherlands", 1080, 2, 1, 1.62, 0.54, 6, 9.0, 0, 13, 304, 1, 0, "a", "", [0.19, 0.15, 0.22, 0.28, 0.18, 0.12, 0.24, 0.31, 0.17, 0.25, 0.19, 0.27]),
        ("Ibrahima Konaté", "Konaté", "DEF", 5, "France", 990, 1, 1, 1.14, 0.41, 6, 8.1, 0, 8, 256, 2, 0, "a", "", [0.14, 0.11, 0.16, 0.19, 0.13, 0.09, 0.18, 0.21, 0.12, 0.17, 0.14, 0.22]),
        ("Jeremie Frimpong", "Frimpong", "DEF", 30, "Netherlands", 928, 1, 4, 1.28, 3.12, 5, 7.8, 0, 10, 268, 2, 0, "a", "", [0.35, 0.42, 0.28, 0.49, 0.36, 0.22, 0.41, 0.52, 0.33, 0.45, 0.38, 0.58]),
        ("Milos Kerkez", "Kerkez", "DEF", 6, "Hungary", 894, 0, 3, 0.72, 2.48, 5, 7.5, 0, 7, 234, 2, 0, "a", "", [0.24, 0.29, 0.21, 0.34, 0.27, 0.18, 0.31, 0.37, 0.25, 0.33, 0.26, 0.41]),
        ("Andy Robertson", "Robertson", "DEF", 26, "Scotland", 420, 0, 1, 0.31, 1.24, 2, 3.4, 0, 3, 128, 1, 0, "a", "", []),
        ("Conor Bradley", "Bradley", "DEF", 12, "N. Ireland", 374, 0, 1, 0.28, 0.96, 2, 3.1, 0, 2, 114, 1, 0, "d", "Hamstring tightness — 75% chance of playing", []),
        ("Joe Gomez", "Gomez", "DEF", 2, "England", 268, 0, 0, 0.15, 0.28, 2, 2.2, 0, 1, 86, 0, 0, "a", "", []),
        ("Alisson Becker", "Alisson", "GKP", 1, "Brazil", 900, 0, 0, 0.0, 0.05, 5, 7.4, 31, 9, 224, 0, 0, "a", "", []),
        ("Giorgi Mamardashvili", "Mamardashvili", "GKP", 25, "Georgia", 180, 0, 0, 0.0, 0.0, 1, 1.6, 8, 2, 54, 0, 0, "a", "", []),
        ("Federico Chiesa", "Chiesa", "FWD", 14, "Italy", 245, 1, 1, 1.04, 0.78, 1, 2.1, 0, 2, 79, 0, 0, "d", "Minor muscle knock — assessed in training", []),
        ("Wataru Endo", "Endo", "MID", 3, "Japan", 215, 0, 0, 0.14, 0.22, 2, 1.8, 0, 1, 68, 1, 0, "a", "", []),
    ]
    out = []
    for i, row in enumerate(raw, start=1):
        (
            name,
            web_name,
            pos,
            shirt,
            nat,
            mins,
            g,
            a,
            xg,
            xa,
            cs,
            xgc,
            saves,
            bonus,
            bps,
            yc,
            rc,
            status,
            news,
            series,
        ) = row
        xgi = round(xg + xa, 2)
        per90 = lambda v: round((v / mins) * 90, 2) if mins > 0 else 0.0
        out.append(
            {
                "id": i,
                "name": name,
                "web_name": web_name,
                "position": pos,
                "shirt_number": shirt,
                "nationality": nat,
                "minutes": mins,
                "goals": g,
                "assists": a,
                "goal_involvements": g + a,
                "xg": xg,
                "xa": xa,
                "xgi": xgi,
                "xg_diff": round(g - xg, 2),
                "g_per_90": per90(g),
                "a_per_90": per90(a),
                "xg_per_90": per90(xg),
                "xa_per_90": per90(xa),
                "xgi_per_90": per90(xgi),
                "clean_sheets": cs,
                "xgc": xgc,
                "xgc_per_90": per90(xgc),
                "saves": saves,
                "bonus": bonus,
                "bps": bps,
                "yellow_cards": yc,
                "red_cards": rc,
                "status": status,
                "status_label": (
                    "Available" if status == "a" else ("Doubtful" if status == "d" else "Injured")
                ),
                "news": news,
                "xgi_series": series,
            }
        )
    return out


def get_fallback_transfers(season_year: int) -> list[dict[str, Any]]:
    y0 = season_year
    return [
        {
            "date": f"{y0}-08-29",
            "type": "Signing",
            "player": "Alexander Isak",
            "detail": "Joined Liverpool FC on permanent transfer — added elite central finishing and pressing pace.",
            "direction": "in",
        },
        {
            "date": f"{y0}-07-23",
            "type": "Signing",
            "player": "Hugo Ekitike",
            "detail": "Signed permanent deal to reinforce central attacking depth across PL & UCL.",
            "direction": "in",
        },
        {
            "date": f"{y0}-06-26",
            "type": "Signing",
            "player": "Milos Kerkez",
            "detail": "Arrived at Anfield to strengthen left-back progression and overlapping width.",
            "direction": "in",
        },
        {
            "date": f"{y0}-06-20",
            "type": "Signing",
            "player": "Florian Wirtz",
            "detail": "Marquee creative signing adding elite chance creation between the lines.",
            "direction": "in",
        },
        {
            "date": f"{y0}-06-01",
            "type": "Signing",
            "player": "Jeremie Frimpong",
            "detail": "Signed to inject high-speed ball carrying and final-third threat on the right flank.",
            "direction": "in",
        },
        {
            "date": f"{y0}-06-01",
            "type": "Signing",
            "player": "Giorgi Mamardashvili",
            "detail": "Completed pre-agreed move to join Liverpool's goalkeeping union.",
            "direction": "in",
        },
        {
            "date": f"{y0}-04-17",
            "type": "Contract",
            "player": "Virgil van Dijk",
            "detail": "Club captain signed contract extension committing leadership at Anfield.",
            "direction": "contract",
        },
        {
            "date": f"{y0}-04-11",
            "type": "Contract",
            "player": "Mohamed Salah",
            "detail": "Signed contract extension continuing his record-breaking Anfield career.",
            "direction": "contract",
        },
    ]
