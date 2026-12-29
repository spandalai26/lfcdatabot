"""04_build_player_stats.py — Build attacking/defending heatmap tables, rolling xGI sparklines, and squad roster.

Outputs:
  - public/data/player_attacking.json
  - public/data/player_defending.json
  - public/data/player_form_xgi.json
  - public/data/squad.json
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from config import (
    PUBLIC_DATA_DIR,
    RAW_DIR,
    format_season_label,
    get_season_start_year,
    read_json,
    utc_now_iso,
    write_json,
)
from seed_fallback import get_fallback_players

POS_MAP = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}
STATUS_LABEL = {
    "a": "Available",
    "d": "Doubtful",
    "i": "Injured",
    "s": "Suspended",
    "u": "Unavailable",
    "n": "Loaned / Unavailable",
}


def _norm_name(text: str) -> str:
    """Lowercase, accent-stripped ASCII name for reliable cross-API matching."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9 ]+", " ", ascii_only.lower()).strip()


def _build_shirt_lookup(espn_raw: dict[str, Any], fd_raw: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    by_key: dict[str, dict[str, Any]] = {}
    by_last: dict[str, list[dict[str, Any]]] = {}

    def register(name: str, shirt: int | None, nationality: str = "") -> None:
        norm = _norm_name(name)
        if not norm:
            return
        entry = {"shirt_number": shirt, "nationality": nationality, "norm": norm}
        parts = norm.split()
        # Full normalized name
        if norm not in by_key or (shirt is not None and by_key[norm].get("shirt_number") is None):
            by_key[norm] = entry
        # First + last token (handles middle names like "Alisson Ramses Becker" vs "Alisson Becker")
        if len(parts) >= 2:
            fl = f"{parts[0]} {parts[-1]}"
            if fl not in by_key or (shirt is not None and by_key[fl].get("shirt_number") is None):
                by_key[fl] = entry
            # First initial + last token
            fi = f"{parts[0][0]} {parts[-1]}"
            if fi not in by_key or (shirt is not None and by_key[fi].get("shirt_number") is None):
                by_key[fi] = entry
        if parts:
            by_last.setdefault(parts[-1], []).append(entry)

    # Football-Data.org squad first (for nationalities)
    team_obj = fd_raw.get("team") or {}
    for member in team_obj.get("squad") or []:
        register(member.get("name") or "", member.get("shirtNumber"), member.get("nationality") or "")

    # ESPN roster second (has official live jersey numbers)
    for member in espn_raw.get("roster") or []:
        register(member.get("name") or "", member.get("shirt_number"), member.get("nationality") or "")

    return by_key, by_last


def _lookup_meta(
    full_name: str,
    web_name: str,
    by_key: dict[str, dict[str, Any]],
    by_last: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    candidates = []
    n_full = _norm_name(full_name)
    n_web = _norm_name(web_name)
    if n_full:
        candidates.append(n_full)
        parts = n_full.split()
        if len(parts) >= 2:
            candidates.append(f"{parts[0]} {parts[-1]}")
            candidates.append(f"{parts[0][0]} {parts[-1]}")
            # Also handle "van Dijk" / "Mac Allister" where second_name has 2 words
            candidates.append(f"{parts[0]} {' '.join(parts[-2:])}")
    if n_web:
        candidates.append(n_web)

    for key in candidates:
        if key in by_key and by_key[key].get("shirt_number") is not None:
            return by_key[key]

    # Unique surname fallback (e.g. "Salah", "Gravenberch", "Szoboszlai", "Mamardashvili")
    for source_str in (n_web, n_full):
        parts = source_str.split()
        if not parts:
            continue
        last = parts[-1]
        matches = [m for m in by_last.get(last, []) if m.get("shirt_number") is not None]
        if len(matches) == 1:
            return matches[0]
        # Substring token fallback (e.g. "Alisson Ramses Becker" -> matches "alisson becker")
        for m in matches:
            m_first = m["norm"].split()[0]
            if m_first in parts:
                return m

    for key in candidates:
        if key in by_key:
            return by_key[key]
    return {}


def _extract_live_players(
    fpl_raw: dict[str, Any],
    fd_raw: dict[str, Any],
    espn_raw: dict[str, Any],
) -> list[dict[str, Any]]:
    by_key, by_last = _build_shirt_lookup(espn_raw, fd_raw)

    summaries = fpl_raw.get("element_summaries") or {}
    players: list[dict[str, Any]] = []

    for p in fpl_raw.get("lfc_players") or []:
        mins = int(p.get("minutes", 0) or 0)
        status = p.get("status", "a")
        news = (p.get("news") or "").strip()
        # Exclude permanently departed or season-long loaned players who never played for LFC this season
        if status == "u" and mins == 0 and any(k in news.lower() for k in ("permanently", "on loan", "left the club")):
            continue
        g = int(p.get("goals_scored", 0) or 0)
        a = int(p.get("assists", 0) or 0)
        xg = round(float(p.get("expected_goals", 0) or 0), 2)
        xa = round(float(p.get("expected_assists", 0) or 0), 2)
        xgi = round(float(p.get("expected_goal_involvements", xg + xa) or 0), 2)
        xgc = round(float(p.get("expected_goals_conceded", 0) or 0), 2)
        cs = int(p.get("clean_sheets", 0) or 0)
        saves = int(p.get("saves", 0) or 0)
        bonus = int(p.get("bonus", 0) or 0)
        bps = int(p.get("bps", 0) or 0)
        yc = int(p.get("yellow_cards", 0) or 0)
        rc = int(p.get("red_cards", 0) or 0)
        pos = POS_MAP.get(int(p.get("element_type", 3)), "MID")
        full_name = f"{p.get('first_name', '')} {p.get('second_name', '')}".strip()
        web_name = p.get("web_name") or full_name

        meta = _lookup_meta(full_name, web_name, by_key, by_last)
        shirt_num = p.get("squad_number") or meta.get("shirt_number")
        per90 = lambda v: round((v / mins) * 90, 2) if mins > 0 else 0.0

        # Build rolling xGI per-match series from element-summary history
        hist = (summaries.get(str(p.get("id"))) or {}).get("history") or []
        played_hist = [h for h in hist if int(h.get("minutes", 0)) > 0]
        raw_xgi = [round(float(h.get("expected_goal_involvements", 0) or 0), 2) for h in played_hist]
        # 3-match rolling average for smoother sparklines
        rolling_series = []
        for idx in range(len(raw_xgi)):
            window = raw_xgi[max(0, idx - 2) : idx + 1]
            rolling_series.append(round(sum(window) / len(window), 2))

        players.append(
            {
                "id": int(p.get("id", 0)),
                "name": full_name,
                "web_name": web_name,
                "position": pos,
                "shirt_number": shirt_num,
                "nationality": meta.get("nationality", ""),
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
                "status_label": STATUS_LABEL.get(status, "Available"),
                "news": news,
                "xgi_series": rolling_series,
            }
        )

    players.sort(key=lambda r: (-r["minutes"], -r["goal_involvements"], r["web_name"]))
    return players


def run() -> dict[str, Any]:
    fpl_raw = read_json(RAW_DIR / "fpl_raw.json", {}) or {}
    fd_raw = read_json(RAW_DIR / "football_data_raw.json", {}) or {}
    espn_raw = read_json(RAW_DIR / "espn_raw.json", {}) or {}

    live = bool(fpl_raw.get("live")) and not bool(fpl_raw.get("fetch_failed")) and bool(fpl_raw.get("lfc_players"))
    if not live:
        existing_squad = read_json(PUBLIC_DATA_DIR / "squad.json", {}) or {}
        if existing_squad.get("players") and "seed" not in str(existing_squad.get("source", "")).lower():
            stale_since = existing_squad.get("stale_since") or existing_squad.get("updated_at")
            for fname in ("player_attacking.json", "player_defending.json", "player_form_xgi.json", "squad.json"):
                fpath = PUBLIC_DATA_DIR / fname
                ex = read_json(fpath)
                if ex:
                    ex["stale"] = True
                    ex["stale_since"] = stale_since
                    write_json(fpath, ex)
            print(f"[04_build_player_stats] FPL unavailable — preserved last-good player stats (stale since {stale_since})")
            return {"squad": len(existing_squad["players"]), "stale": True}
    season_year = (
        fpl_raw.get("season_year")
        if live and fpl_raw.get("season_year")
        else (fd_raw.get("season_year") if fd_raw.get("live") and fd_raw.get("season_year") else get_season_start_year())
    )
    season_label = format_season_label(int(season_year))
    players = _extract_live_players(fpl_raw, fd_raw, espn_raw) if live else get_fallback_players()
    source = "Official FPL API (Opta xG/xA) + ESPN Roster" if live else "Curated seed (offline fallback)"

    # Attacking table: top 10 outfield players by xGI + G+A (min 90 mins if available)
    outfield = [p for p in players if p["position"] != "GKP" and p["minutes"] > 0]
    attackers = sorted(
        outfield,
        key=lambda p: (-p["goal_involvements"], -p["xgi"], -p["minutes"]),
    )[:10]

    # Defending & GK table: GKP + DEF + holding MIDs sorted by minutes / clean sheets / BPS
    defenders_pool = [p for p in players if p["position"] in ("GKP", "DEF") and p["minutes"] > 0]
    if len(defenders_pool) < 8:
        defenders_pool = [p for p in players if p["minutes"] > 0]
    defenders = sorted(defenders_pool, key=lambda p: (-p["minutes"], -p["clean_sheets"], -p["bps"]))[:10]

    # Rolling xGI small-multiples sparklines (top 12 regulars with match series)
    spark_candidates = [p for p in players if p.get("xgi_series") and len(p["xgi_series"]) >= 3]
    spark_candidates.sort(key=lambda p: (-p["xgi_per_90"], -p["minutes"]))
    pl_avg_xgi = 0.42  # Premier League starting attacker/midfielder xGI per appearance benchmark
    sparklines = []
    for p in spark_candidates[:12]:
        series = p["xgi_series"][-12:]
        latest = series[-1]
        prev = series[-2] if len(series) >= 2 else latest
        delta = round(latest - prev, 2)
        sparklines.append(
            {
                "web_name": p["web_name"],
                "name": p["name"],
                "position": p["position"],
                "minutes": p["minutes"],
                "latest_xgi": latest,
                "season_xgi_90": p["xgi_per_90"],
                "trend": "up" if delta >= 0 else "down",
                "delta": delta,
                "values": [{"match": i + 1, "xgi": v} for i, v in enumerate(series)],
            }
        )

    write_json(
        PUBLIC_DATA_DIR / "player_attacking.json",
        {
            "season": season_label,
            "updated_at": utc_now_iso(),
            "source": source,
            "players": attackers,
        },
    )
    write_json(
        PUBLIC_DATA_DIR / "player_defending.json",
        {
            "season": season_label,
            "updated_at": utc_now_iso(),
            "source": source,
            "players": defenders,
        },
    )
    write_json(
        PUBLIC_DATA_DIR / "player_form_xgi.json",
        {
            "season": season_label,
            "updated_at": utc_now_iso(),
            "source": source,
            "benchmark_xgi": pl_avg_xgi,
            "players": sparklines,
        },
    )
    write_json(
        PUBLIC_DATA_DIR / "squad.json",
        {
            "season": season_label,
            "updated_at": utc_now_iso(),
            "source": source,
            "count": len(players),
            "players": players,
        },
    )

    print(
        f"[04_build_player_stats] Processed {len(players)} squad players ({source}); "
        f"{len(sparklines)} rolling xGI sparklines"
    )
    return {"squad": len(players), "sparklines": len(sparklines)}


if __name__ == "__main__":
    run()
