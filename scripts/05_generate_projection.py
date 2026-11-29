"""05_generate_projection.py — Monte Carlo Premier League & Champions League season projection.

Inspired by stiles/dodgers `18_generate_projection.py` & `31_fetch_kalshi_markets.py`:
Simulates the remainder of the 38-match Premier League season (3,000 trials) using
current table attack/defense ratings and home-field advantage to estimate:
  - Projected final points & goal difference
  - 10th / 50th / 90th percentile outcomes + histogram
  - Title %, Top 4 %, Top 5 (UCL) % probabilities
  - Champions League Top-8 automatic R16 qualification probability
"""

from __future__ import annotations

import math
import random
from collections import Counter
from typing import Any

from config import PUBLIC_DATA_DIR, read_json, utc_now_iso, write_json


def _poisson(lam: float, rng: random.Random) -> int:
    """Knuth Poisson draw for simulated match goals."""
    lam = max(0.15, min(4.5, lam))
    limit = math.exp(-lam)
    k = 0
    p = 1.0
    while p > limit:
        k += 1
        p *= rng.random()
    return k - 1


def run() -> dict[str, Any]:
    pl_data = read_json(PUBLIC_DATA_DIR / "pl_standings.json", {}) or {}
    cl_data = read_json(PUBLIC_DATA_DIR / "cl_standings.json", {}) or {}
    standings = pl_data.get("standings") or []
    cl_standings = cl_data.get("standings") or []

    if not standings:
        return {}

    # Compute attack/defense strength relative to league average
    total_played = sum(r["played"] for r in standings) or 1
    avg_gpg = sum(r["gf"] for r in standings) / total_played
    avg_gpg = max(1.1, min(1.8, avg_gpg))

    strengths: dict[str, tuple[float, float]] = {}
    for r in standings:
        p = max(1, r["played"])
        # Shrink lightly toward league average early in the season
        weight = min(1.0, p / 14.0)
        att = weight * (r["gf"] / p / avg_gpg) + (1 - weight) * 1.0
        defn = weight * (r["ga"] / p / avg_gpg) + (1 - weight) * 1.0
        strengths[r["team"]] = (max(0.55, min(1.75, att)), max(0.55, min(1.75, defn)))

    lfc_row = next((r for r in standings if r.get("is_lfc")), standings[0])
    remaining = max(0, 38 - lfc_row["played"])

    rng = random.Random(20261892)  # Deterministic seed (LFC founded 1892)
    trials = 3000
    lfc_final_pts: list[int] = []
    lfc_final_gd: list[int] = []
    title_wins = 0
    top4_finishes = 0
    top5_finishes = 0
    rival_title_counts: Counter[str] = Counter()

    teams = [r["team"] for r in standings]
    base_pts = {r["team"]: r["points"] for r in standings}
    base_gd = {r["team"]: r["gd"] for r in standings}
    base_rem = {r["team"]: max(0, 38 - r["played"]) for r in standings}

    for _ in range(trials):
        sim_pts = dict(base_pts)
        sim_gd = dict(base_gd)
        for team in teams:
            rem = base_rem[team]
            att, defn = strengths[team]
            # Simulate remaining matches against randomized league opponents
            for g in range(rem):
                opp = teams[rng.randrange(len(teams))]
                if opp == team:
                    opp = teams[(teams.index(team) + 1) % len(teams)]
                o_att, o_def = strengths[opp]
                is_home = (g % 2) == 0
                home_boost = 1.12 if is_home else 0.91
                opp_boost = 0.91 if is_home else 1.12
                gf = _poisson(avg_gpg * att * o_def * home_boost, rng)
                ga = _poisson(avg_gpg * o_att * defn * opp_boost, rng)
                sim_gd[team] += gf - ga
                if gf > ga:
                    sim_pts[team] += 3
                elif gf == ga:
                    sim_pts[team] += 1

        ranked = sorted(teams, key=lambda t: (-sim_pts[t], -sim_gd[t], t))
        champ = ranked[0]
        rival_title_counts[champ] += 1
        lfc_rank = ranked.index(lfc_row["team"]) + 1
        if lfc_rank == 1:
            title_wins += 1
        if lfc_rank <= 4:
            top4_finishes += 1
        if lfc_rank <= 5:
            top5_finishes += 1
        lfc_final_pts.append(sim_pts[lfc_row["team"]])
        lfc_final_gd.append(sim_gd[lfc_row["team"]])

    lfc_final_pts.sort()
    avg_pts = round(sum(lfc_final_pts) / trials, 1)
    avg_gd = round(sum(lfc_final_gd) / trials, 1)
    p10 = lfc_final_pts[int(trials * 0.10)]
    p50 = lfc_final_pts[int(trials * 0.50)]
    p90 = lfc_final_pts[int(trials * 0.90)]

    # Build clean 2-point histogram bins for D3 visualization
    lo = (lfc_final_pts[int(trials * 0.02)] // 2) * 2
    hi = ((lfc_final_pts[int(trials * 0.98)] // 2) + 1) * 2
    hist = []
    for b in range(lo, hi + 1, 2):
        cnt = sum(1 for v in lfc_final_pts if b <= v < b + 2)
        hist.append({"bin_start": b, "bin_end": b + 1, "label": f"{b}-{b+1}", "pct": round((cnt / trials) * 100, 1)})

    # Top title contenders odds
    contenders = [
        {"team": team, "is_lfc": team == "Liverpool", "title_pct": round((cnt / trials) * 100, 1)}
        for team, cnt in rival_title_counts.most_common(6)
    ]

    # Simple Champions League League Phase top-8 / knockout estimate
    lfc_cl = next((r for r in cl_standings if r.get("is_lfc")), None)
    cl_top8_pct = 82.0
    if lfc_cl:
        cl_rem = max(0, 8 - lfc_cl["played"])
        cl_proj = lfc_cl["points"] + cl_rem * 1.95
        # 16 points is typically the Champions League Top-8 cutoff
        cl_top8_pct = round(max(5.0, min(99.0, 50.0 + (cl_proj - 15.5) * 12.5)), 1)

    payload = {
        "updated_at": utc_now_iso(),
        "season": pl_data.get("season", ""),
        "trials": trials,
        "remaining_pl_matches": remaining,
        "projected_points": avg_pts,
        "projected_gd": avg_gd,
        "p10_points": p10,
        "median_points": p50,
        "p90_points": p90,
        "title_pct": round((title_wins / trials) * 100, 1),
        "top4_pct": round((top4_finishes / trials) * 100, 1),
        "top5_ucl_pct": round((top5_finishes / trials) * 100, 1),
        "cl_top8_pct": cl_top8_pct,
        "contenders": contenders,
        "points_histogram": hist,
    }

    write_json(PUBLIC_DATA_DIR / "projection.json", payload)
    print(
        f"[05_generate_projection] Projected {avg_pts} pts (P10={p10}, P90={p90}) | "
        f"Title: {payload['title_pct']}% | Top 4: {payload['top4_pct']}%"
    )
    return payload


if __name__ == "__main__":
    run()
