"""05_generate_projection.py — Monte Carlo Premier League & Champions League season projections.

Simulates the actual remaining Premier League fixture list and Champions League League Phase
fixtures (3,000 seeded trials) using:
  - Opta team xG / xGA (70% weight) blended with actual GF / GA (30% weight)
  - Continuous Empirical-Bayes shrinkage across the entire season (never stops regressing at MD14)
  - Conservative FPL squad-strength priors + home-field advantage
  - Simultaneous home/away Poisson simulation over real unplayed fixtures (zero-sum points)
"""

from __future__ import annotations

import math
import random
from collections import Counter
from typing import Any

from config import ARCHIVE_DIR, PUBLIC_DATA_DIR, RAW_DIR, normalize_team_name, read_json, utc_now_iso, write_json

MODEL_VERSION = "v1.0-xg-eb14"
TRIALS = 3000
SEED = 20261892  # Deterministic seed (LFC founded 1892)
PL_PRIOR_GAMES = 14.0  # Continuous Bayesian prior weight (pseudo-matches)
CL_PRIOR_GAMES = 6.0
HOME_ADVANTAGE = 1.10
AWAY_FACTOR = 0.90
LAMBDA_MIN = 0.15
LAMBDA_MAX = 4.50


def _clamp_lambda(lam: float) -> float:
    return max(LAMBDA_MIN, min(LAMBDA_MAX, lam))


def match_lambdas(
    ratings: dict[str, tuple[float, float, float, float]],
    avg_gpg: float,
    home: str,
    away: str,
) -> tuple[float, float]:
    """Single source of truth for expected goals (lambda_home, lambda_away) shared by simulation & E1/E2."""
    h_att, h_def, _, _ = ratings[home]
    _, _, a_att, a_def = ratings[away]
    lam_h = _clamp_lambda(avg_gpg * h_att * a_def * HOME_ADVANTAGE)
    lam_a = _clamp_lambda(avg_gpg * a_att * h_def * AWAY_FACTOR)
    return lam_h, lam_a


def exact_poisson_probs(lam_h: float, lam_a: float, max_goals: int = 14) -> tuple[float, float, float]:
    """Compute exact analytical Poisson (home_win_pct, draw_pct, away_win_pct) summing to exactly 100.0."""
    pmf_h = [math.exp(-lam_h) * (lam_h**k) / math.factorial(k) for k in range(max_goals + 1)]
    pmf_a = [math.exp(-lam_a) * (lam_a**k) / math.factorial(k) for k in range(max_goals + 1)]

    p_h = p_d = p_a = 0.0
    for gh, ph in enumerate(pmf_h):
        for ga, pa in enumerate(pmf_a):
            prob = ph * pa
            if gh > ga:
                p_h += prob
            elif gh == ga:
                p_d += prob
            else:
                p_a += prob

    total = p_h + p_d + p_a or 1.0
    raw_pcts = [p_h / total * 100.0, p_d / total * 100.0, p_a / total * 100.0]

    # Largest-remainder rounding to 1 decimal place guarantees sum == 100.0 exactly
    tenths = [int(math.floor(v * 10.0)) for v in raw_pcts]
    remainder = 1000 - sum(tenths)
    fracs = sorted(range(3), key=lambda i: (raw_pcts[i] * 10.0 - tenths[i]), reverse=True)
    for i in range(remainder):
        tenths[fracs[i]] += 1
    return tenths[0] / 10.0, tenths[1] / 10.0, tenths[2] / 10.0


def _poisson(lam: float, rng: random.Random) -> int:
    """Knuth Poisson draw for simulated match goals."""
    lam = _clamp_lambda(lam)
    limit = math.exp(-lam)
    k = 0
    p = 1.0
    while p > limit:
        k += 1
        p *= rng.random()
    return k - 1


def _build_pl_ratings(
    standings: list[dict[str, Any]],
    fpl_raw: dict[str, Any],
) -> tuple[dict[str, tuple[float, float, float, float]], float, bool]:
    """Return per-team (att_h, def_h, att_a, def_a), league avg goals/team/match, and uses_xg flag."""
    team_xg = fpl_raw.get("team_xg") or {}
    has_xg = bool(team_xg) and sum(1 for r in standings if r["team"] in team_xg and team_xg[r["team"]].get("xg", 0) > 0) >= 15

    total_played = sum(r["played"] for r in standings) or 1
    avg_gf = sum(r["gf"] for r in standings) / total_played
    avg_gpg = max(1.15, min(1.65, avg_gf))

    if has_xg:
        total_xg = sum(float(team_xg.get(r["team"], {}).get("xg", 0.0)) for r in standings)
        total_xga = sum(float(team_xg.get(r["team"], {}).get("xga", 0.0)) for r in standings)
        avg_xg_pg = max(1.05, min(1.75, total_xg / total_played)) if total_xg > 0 else avg_gpg
        avg_xga_pg = max(1.05, min(1.75, total_xga / total_played)) if total_xga > 0 else avg_gpg
    else:
        avg_xg_pg = avg_gpg
        avg_xga_pg = avg_gpg

    # Compute mean FPL attack/defense strength ratings so we can center priors around 1.0
    fpl_att_h_vals = [float(team_xg[r["team"]].get("strength_att_home", 1100)) for r in standings if r["team"] in team_xg]
    fpl_att_a_vals = [float(team_xg[r["team"]].get("strength_att_away", 1100)) for r in standings if r["team"] in team_xg]
    fpl_def_h_vals = [float(team_xg[r["team"]].get("strength_def_home", 1100)) for r in standings if r["team"] in team_xg]
    fpl_def_a_vals = [float(team_xg[r["team"]].get("strength_def_away", 1100)) for r in standings if r["team"] in team_xg]

    mean_att_h = sum(fpl_att_h_vals) / len(fpl_att_h_vals) if fpl_att_h_vals else 1100.0
    mean_att_a = sum(fpl_att_a_vals) / len(fpl_att_a_vals) if fpl_att_a_vals else 1100.0
    mean_def_h = sum(fpl_def_h_vals) / len(fpl_def_h_vals) if fpl_def_h_vals else 1100.0
    mean_def_a = sum(fpl_def_a_vals) / len(fpl_def_a_vals) if fpl_def_a_vals else 1100.0

    ratings: dict[str, tuple[float, float, float, float]] = {}
    for r in standings:
        team = r["team"]
        p = max(0, int(r["played"]))
        tx = team_xg.get(team) or {}

        # Conservative prior centered at 1.0 (FPL strength shrunk 50% toward league average)
        if tx:
            prior_att_h = 0.5 + 0.5 * (float(tx.get("strength_att_home", mean_att_h)) / mean_att_h)
            prior_att_a = 0.5 + 0.5 * (float(tx.get("strength_att_away", mean_att_a)) / mean_att_a)
            # In FPL, HIGHER strength_defence means STRONGER defense -> LOWER goals conceded multiplier
            prior_def_h = 0.5 + 0.5 * (mean_def_h / max(500.0, float(tx.get("strength_def_home", mean_def_h))))
            prior_def_a = 0.5 + 0.5 * (mean_def_a / max(500.0, float(tx.get("strength_def_away", mean_def_a))))
        else:
            prior_att_h = prior_att_a = prior_def_h = prior_def_a = 1.0

        if p > 0:
            raw_att = (r["gf"] / p) / avg_gpg
            raw_def = (r["ga"] / p) / avg_gpg
            if has_xg and tx.get("xg", 0) > 0 and tx.get("xga", 0) > 0:
                xg_p = max(1, int(tx.get("played") or p))
                xg_att = (float(tx["xg"]) / xg_p) / avg_xg_pg
                xg_def = (float(tx["xga"]) / xg_p) / avg_xga_pg
                obs_att = 0.70 * xg_att + 0.30 * raw_att
                obs_def = 0.70 * xg_def + 0.30 * raw_def
            else:
                obs_att = raw_att
                obs_def = raw_def
        else:
            obs_att = 1.0
            obs_def = 1.0

        # Continuous Empirical-Bayes shrinkage across the entire 38-match season
        att_h = (p * obs_att + PL_PRIOR_GAMES * prior_att_h) / (p + PL_PRIOR_GAMES)
        att_a = (p * obs_att + PL_PRIOR_GAMES * prior_att_a) / (p + PL_PRIOR_GAMES)
        def_h = (p * obs_def + PL_PRIOR_GAMES * prior_def_h) / (p + PL_PRIOR_GAMES)
        def_a = (p * obs_def + PL_PRIOR_GAMES * prior_def_a) / (p + PL_PRIOR_GAMES)

        ratings[team] = (
            max(0.60, min(1.55, att_h)),
            max(0.62, min(1.55, def_h)),
            max(0.60, min(1.55, att_a)),
            max(0.62, min(1.55, def_a)),
        )

    return ratings, avg_gpg, has_xg


def _compute_remaining_schedule_metrics(
    fpl_raw: dict[str, Any],
    standings: list[dict[str, Any]],
) -> tuple[dict[str, float | None], dict[str, float | None]]:
    """Compute per-club average remaining FPL FDR (1-5) and remaining opponents' average PPG."""
    valid_teams = {r["team"] for r in standings}
    if not fpl_raw.get("live"):
        return {}, {}
    ppg_by_team = {
        r["team"]: (int(r["points"]) / int(r["played"])) if int(r.get("played") or 0) > 0 else 0.0
        for r in standings
    }
    teams_by_id = {int(t["id"]): normalize_team_name(t["name"]) for t in fpl_raw.get("teams", [])}
    fdr_sums: dict[str, float] = {t: 0.0 for t in valid_teams}
    fdr_counts: dict[str, int] = {t: 0 for t in valid_teams}
    ppg_sums: dict[str, float] = {t: 0.0 for t in valid_teams}
    ppg_counts: dict[str, int] = {t: 0 for t in valid_teams}
    for fx in fpl_raw.get("fixtures") or []:
        if fx.get("finished") or fx.get("finished_provisional"):
            continue
        h = teams_by_id.get(int(fx.get("team_h") or 0), "")
        a = teams_by_id.get(int(fx.get("team_a") or 0), "")
        if h in valid_teams and a in valid_teams and h != a:
            ppg_sums[h] += ppg_by_team[a]
            ppg_counts[h] += 1
            ppg_sums[a] += ppg_by_team[h]
            ppg_counts[a] += 1
            dh = fx.get("team_h_difficulty")
            da = fx.get("team_a_difficulty")
            if dh is not None:
                fdr_sums[h] += float(dh)
                fdr_counts[h] += 1
            if da is not None:
                fdr_sums[a] += float(da)
                fdr_counts[a] += 1
    fdr_map = {t: (round(fdr_sums[t] / fdr_counts[t], 2) if fdr_counts[t] else None) for t in valid_teams}
    opp_ppg_map = {t: (round(ppg_sums[t] / ppg_counts[t], 2) if ppg_counts[t] else None) for t in valid_teams}
    return fdr_map, opp_ppg_map


def _extract_remaining_pl_fixtures_detailed(
    fpl_raw: dict[str, Any],
    valid_teams: set[str],
) -> list[tuple[int, str, str, str, int | None]]:
    """Extract remaining unplayed (fixture_id, kickoff_time, home_team, away_team, gameweek) PL fixtures.

    Excludes both `finished` and `finished_provisional` matches so recently completed
    games are not re-simulated while FPL finalizes bonus/Opta stats.
    Preserves FPL fixture order so RNG draws stay deterministic across runs.
    """
    if not fpl_raw.get("live"):
        return []
    teams_by_id = {int(t["id"]): normalize_team_name(t["name"]) for t in fpl_raw.get("teams", [])}
    rem: list[tuple[int, str, str, str, int | None]] = []
    for fx in fpl_raw.get("fixtures") or []:
        if fx.get("finished") or fx.get("finished_provisional"):
            continue
        h = teams_by_id.get(int(fx.get("team_h") or 0), "")
        a = teams_by_id.get(int(fx.get("team_a") or 0), "")
        if h in valid_teams and a in valid_teams and h != a:
            fid = int(fx.get("id") or 0)
            kickoff = str(fx.get("kickoff_time") or "")
            gw = int(fx["event"]) if fx.get("event") is not None else None
            rem.append((fid, kickoff, h, a, gw))
    return rem


def _extract_remaining_pl_fixtures(
    fpl_raw: dict[str, Any],
    valid_teams: set[str],
) -> list[tuple[str, str]]:
    """Extract all remaining unplayed (home_team, away_team) Premier League fixtures."""
    return [(h, a) for _, _, h, a, _ in _extract_remaining_pl_fixtures_detailed(fpl_raw, valid_teams)]


def _verify_schedule_integrity(
    standings: list[dict[str, Any]],
    rem_fixtures: list[tuple[str, str]],
    target_total: int,
) -> list[str]:
    """Verify played + remaining == target_total for EVERY club to prevent double-counting."""
    rem_counts: Counter[str] = Counter()
    for h, a in rem_fixtures:
        rem_counts[h] += 1
        rem_counts[a] += 1
    mismatches = []
    for r in standings:
        team = r["team"]
        played = int(r["played"])
        rem = rem_counts[team]
        if played + rem != target_total:
            mismatches.append(f"{team}: {played}+{rem}!={target_total}")
    return mismatches


def _simulate_cl_league_phase(
    cl_standings: list[dict[str, Any]],
    fd_raw: dict[str, Any],
    rng: random.Random,
) -> dict[str, Any]:
    """Run a 3,000-trial Monte Carlo over the actual remaining CL League Phase fixtures."""
    if not cl_standings:
        return {"cl_simulated": False, "cl_top8_pct": None, "cl_top24_pct": None, "remaining_cl_matches": 0}

    lfc_cl = next((r for r in cl_standings if r.get("is_lfc")), None)
    if not lfc_cl:
        return {"cl_simulated": False, "cl_top8_pct": None, "cl_top24_pct": None, "remaining_cl_matches": 0}

    all_cl_matches = fd_raw.get("cl_all_matches") or []
    league_stage = [m for m in all_cl_matches if m.get("stage") == "LEAGUE_STAGE"]
    if not league_stage:
        return {"cl_simulated": False, "cl_top8_pct": None, "cl_top24_pct": None, "remaining_cl_matches": 0}

    rem_fixtures: list[tuple[str, str]] = []
    valid_cl_teams = {r["team"] for r in cl_standings}
    for m in league_stage:
        if m.get("status") == "FINISHED":
            continue
        h_obj = m.get("homeTeam") or {}
        a_obj = m.get("awayTeam") or {}
        h = normalize_team_name(h_obj.get("shortName") or h_obj.get("name", ""))
        a = normalize_team_name(a_obj.get("shortName") or a_obj.get("name", ""))
        if h in valid_cl_teams and a in valid_cl_teams and h != a:
            rem_fixtures.append((h, a))

    lfc_rem = sum(1 for h, a in rem_fixtures if h == lfc_cl["team"] or a == lfc_cl["team"])

    # If League Phase is already finished, return exact deterministic status
    if not rem_fixtures:
        return {
            "cl_simulated": True,
            "cl_top8_pct": 100.0 if lfc_cl["position"] <= 8 else 0.0,
            "cl_top24_pct": 100.0 if lfc_cl["position"] <= 24 else 0.0,
            "remaining_cl_matches": 0,
        }

    total_p = sum(r["played"] for r in cl_standings) or 1
    avg_gpg = max(1.15, min(1.80, sum(r["gf"] for r in cl_standings) / total_p))
    cl_ratings: dict[str, tuple[float, float]] = {}
    for r in cl_standings:
        p = max(0, int(r["played"]))
        obs_att = (r["gf"] / p) / avg_gpg if p > 0 else 1.0
        obs_def = (r["ga"] / p) / avg_gpg if p > 0 else 1.0
        att = (p * obs_att + CL_PRIOR_GAMES * 1.0) / (p + CL_PRIOR_GAMES)
        defn = (p * obs_def + CL_PRIOR_GAMES * 1.0) / (p + CL_PRIOR_GAMES)
        cl_ratings[r["team"]] = (max(0.60, min(1.60, att)), max(0.60, min(1.60, defn)))

    teams = [r["team"] for r in cl_standings]
    base_pts = {r["team"]: r["points"] for r in cl_standings}
    base_gd = {r["team"]: r["gd"] for r in cl_standings}
    base_gf = {r["team"]: r["gf"] for r in cl_standings}

    top8_hits = 0
    top24_hits = 0
    for _ in range(TRIALS):
        sim_pts = dict(base_pts)
        sim_gd = dict(base_gd)
        sim_gf = dict(base_gf)
        for h, a in rem_fixtures:
            h_att, h_def = cl_ratings[h]
            a_att, a_def = cl_ratings[a]
            hg = _poisson(avg_gpg * h_att * a_def * 1.12, rng)
            ag = _poisson(avg_gpg * a_att * h_def * 0.89, rng)
            sim_gf[h] += hg
            sim_gf[a] += ag
            sim_gd[h] += hg - ag
            sim_gd[a] += ag - hg
            if hg > ag:
                sim_pts[h] += 3
            elif ag > hg:
                sim_pts[a] += 3
            else:
                sim_pts[h] += 1
                sim_pts[a] += 1

        ranked = sorted(teams, key=lambda t: (-sim_pts[t], -sim_gd[t], -sim_gf[t], t))
        lfc_rank = ranked.index(lfc_cl["team"]) + 1
        if lfc_rank <= 8:
            top8_hits += 1
        if lfc_rank <= 24:
            top24_hits += 1

    return {
        "cl_simulated": True,
        "cl_top8_pct": round((top8_hits / TRIALS) * 100, 1),
        "cl_top24_pct": round((top24_hits / TRIALS) * 100, 1),
        "remaining_cl_matches": lfc_rem,
    }


def run() -> dict[str, Any]:
    pl_data = read_json(PUBLIC_DATA_DIR / "pl_standings.json", {}) or {}
    cl_data = read_json(PUBLIC_DATA_DIR / "cl_standings.json", {}) or {}
    fpl_raw = read_json(RAW_DIR / "fpl_raw.json", {}) or {}
    fd_raw = read_json(RAW_DIR / "football_data_raw.json", {}) or {}

    standings = pl_data.get("standings") or []
    cl_standings = cl_data.get("standings") or []
    if not standings:
        return {}

    teams = [r["team"] for r in standings]
    valid_teams = set(teams)
    lfc_row = next((r for r in standings if r.get("is_lfc")), standings[0])
    remaining = max(0, 38 - lfc_row["played"])

    existing_proj = read_json(PUBLIC_DATA_DIR / "projection.json", {}) or {}
    fpl_available = bool(fpl_raw.get("live")) and not bool(fpl_raw.get("fetch_failed"))

    # If FPL is down (no live fixtures or live team xG) and we have a verified prior projection,
    # NEVER downgrade to a goals-only / random-opponent model or mark it fresh!
    if (not fpl_available or pl_data.get("stale")) and remaining > 0 and existing_proj.get("contenders"):
        reason = (
            "FPL fixture/xG feed unavailable — preserving last verified projection"
            if not fpl_available
            else "Premier League standings stale — preserving last verified projection"
        )
        existing_proj["stale"] = True
        existing_proj["stale_since"] = existing_proj.get("stale_since") or existing_proj.get("updated_at")
        existing_proj["stale_reason"] = reason
        write_json(PUBLIC_DATA_DIR / "projection.json", existing_proj)
        print(f"[05_generate_projection] SKIPPED update — {reason} (stale since {existing_proj['stale_since']})")
        return existing_proj

    ratings, avg_gpg, uses_xg = _build_pl_ratings(standings, fpl_raw)
    rem_pl_detailed = _extract_remaining_pl_fixtures_detailed(fpl_raw, valid_teams) if fpl_available else []
    rem_pl_fixtures = [(h, a) for _, _, h, a, _ in rem_pl_detailed]
    uses_real_fixtures = bool(rem_pl_fixtures) and remaining > 0

    # Also refuse to downgrade to random-opponent or non-xG fallback when a verified real-fixture projection exists
    if remaining > 0 and (not uses_real_fixtures or not uses_xg) and existing_proj.get("model_meta", {}).get("uses_real_fixtures"):
        reason = "Incomplete FPL fixtures or Opta xG — preserving last verified projection"
        existing_proj["stale"] = True
        existing_proj["stale_since"] = existing_proj.get("stale_since") or existing_proj.get("updated_at")
        existing_proj["stale_reason"] = reason
        write_json(PUBLIC_DATA_DIR / "projection.json", existing_proj)
        print(f"[05_generate_projection] SKIPPED update — {reason}")
        return existing_proj

    schedule_verified = False

    # Hard invariant: played + remaining MUST equal 38 for every club.
    # If Football-Data.org and FPL are transiently out of sync mid-matchday, skip updating
    # and preserve the last-good projection rather than double-counting any finished match.
    if uses_real_fixtures:
        mismatches = _verify_schedule_integrity(standings, rem_pl_fixtures, target_total=38)
        if mismatches:
            reason = f"Source sync mismatch ({', '.join(mismatches[:4])})"
            print(f"[05_generate_projection] SKIPPED update — {reason}")
            if existing_proj.get("contenders"):
                existing_proj["stale"] = True
                existing_proj["stale_since"] = existing_proj.get("stale_since") or existing_proj.get("updated_at")
                existing_proj["stale_reason"] = reason
                write_json(PUBLIC_DATA_DIR / "projection.json", existing_proj)
                return existing_proj
            return {}
        schedule_verified = True
    elif remaining == 0:
        schedule_verified = True

    lfc_team_name = lfc_row["team"]
    next_lfc_pl_fx: tuple[int, str, str, str, int | None] | None = None
    if uses_real_fixtures:
        lfc_rem_fx = [fx for fx in rem_pl_detailed if fx[2] == lfc_team_name or fx[3] == lfc_team_name]
        if lfc_rem_fx:
            next_lfc_pl_fx = min(lfc_rem_fx, key=lambda fx: (fx[1] or "9999-99-99", fx[0]))

    rng = random.Random(SEED)
    lfc_final_pts: list[int] = []
    lfc_final_gd: list[int] = []
    title_wins = 0
    top4_finishes = 0
    top5_finishes = 0
    rival_title_counts: Counter[str] = Counter()
    club_top4_counts: Counter[str] = Counter()
    club_top5_counts: Counter[str] = Counter()
    club_pts_sums: Counter[str] = Counter()
    club_gd_sums: Counter[str] = Counter()
    stakes_trials: dict[str, int] = {"W": 0, "D": 0, "L": 0}
    stakes_top4: dict[str, int] = {"W": 0, "D": 0, "L": 0}

    base_pts = {r["team"]: r["points"] for r in standings}
    base_gd = {r["team"]: r["gd"] for r in standings}
    base_gf = {r["team"]: r["gf"] for r in standings}
    base_rem = {r["team"]: max(0, 38 - r["played"]) for r in standings}

    for _ in range(TRIALS):
        sim_pts = dict(base_pts)
        sim_gd = dict(base_gd)
        sim_gf = dict(base_gf)
        next_lfc_outcome: str | None = None

        if uses_real_fixtures:
            for fid, _, h, a, _ in rem_pl_detailed:
                lam_h, lam_a = match_lambdas(ratings, avg_gpg, h, a)
                hg = _poisson(lam_h, rng)
                ag = _poisson(lam_a, rng)
                if next_lfc_pl_fx is not None and fid == next_lfc_pl_fx[0]:
                    if h == lfc_team_name:
                        next_lfc_outcome = "W" if hg > ag else ("D" if hg == ag else "L")
                    else:
                        next_lfc_outcome = "W" if ag > hg else ("D" if hg == ag else "L")
                sim_gf[h] += hg
                sim_gf[a] += ag
                sim_gd[h] += hg - ag
                sim_gd[a] += ag - hg
                if hg > ag:
                    sim_pts[h] += 3
                elif ag > hg:
                    sim_pts[a] += 3
                else:
                    sim_pts[h] += 1
                    sim_pts[a] += 1
        else:
            # Offline fallback when fixture list isn't loaded
            for team in teams:
                rem = base_rem[team]
                att_h, def_h, att_a, def_a = ratings[team]
                for g in range(rem):
                    opp = teams[rng.randrange(len(teams))]
                    if opp == team:
                        opp = teams[(teams.index(team) + 1) % len(teams)]
                    o_ah, o_dh, o_aa, o_da = ratings[opp]
                    is_home = (g % 2) == 0
                    lam_for = avg_gpg * (att_h * o_da * 1.10 if is_home else att_a * o_dh * 0.90)
                    lam_ag = avg_gpg * (o_aa * def_h * 0.90 if is_home else o_ah * def_a * 1.10)
                    gf = _poisson(lam_for, rng)
                    ga = _poisson(lam_ag, rng)
                    sim_gf[team] += gf
                    sim_gd[team] += gf - ga
                    if gf > ga:
                        sim_pts[team] += 3
                    elif gf == ga:
                        sim_pts[team] += 1

        ranked = sorted(teams, key=lambda t: (-sim_pts[t], -sim_gd[t], -sim_gf[t], t))
        champ = ranked[0]
        rival_title_counts[champ] += 1
        for t in ranked[:4]:
            club_top4_counts[t] += 1
        for t in ranked[:5]:
            club_top5_counts[t] += 1
        for t in teams:
            club_pts_sums[t] += sim_pts[t]
            club_gd_sums[t] += sim_gd[t]
        lfc_rank = ranked.index(lfc_team_name) + 1
        if lfc_rank == 1:
            title_wins += 1
        if lfc_rank <= 4:
            top4_finishes += 1
        if lfc_rank <= 5:
            top5_finishes += 1
        if next_lfc_outcome is not None:
            stakes_trials[next_lfc_outcome] += 1
            if lfc_rank <= 4:
                stakes_top4[next_lfc_outcome] += 1
        lfc_final_pts.append(sim_pts[lfc_team_name])
        lfc_final_gd.append(sim_gd[lfc_team_name])

    lfc_final_pts.sort()
    avg_pts = round(sum(lfc_final_pts) / TRIALS, 1)
    avg_gd = round(sum(lfc_final_gd) / TRIALS, 1)
    p10 = lfc_final_pts[int(TRIALS * 0.10)]
    p50 = lfc_final_pts[int(TRIALS * 0.50)]
    p90 = lfc_final_pts[int(TRIALS * 0.90)]

    # Build clean 2-point histogram bins for D3 visualization
    lo = (lfc_final_pts[int(TRIALS * 0.02)] // 2) * 2
    hi = ((lfc_final_pts[int(TRIALS * 0.98)] // 2) + 1) * 2
    hist = []
    for b in range(lo, hi + 1, 2):
        cnt = sum(1 for v in lfc_final_pts if b <= v < b + 2)
        hist.append({"bin_start": b, "bin_end": b + 1, "label": f"{b}-{b+1}", "pct": round((cnt / TRIALS) * 100, 1)})

    contenders = [
        {"team": team, "is_lfc": team == "Liverpool", "title_pct": round((cnt / TRIALS) * 100, 1)}
        for team, cnt in rival_title_counts.most_common(6)
    ]

    # E4: Publish Top-4 odds, projected points & remaining schedule strength for ALL 20 PL clubs
    rem_fdr_map, rem_opp_ppg_map = _compute_remaining_schedule_metrics(fpl_raw, standings) if fpl_available else ({}, {})
    club_projections = []
    for r in standings:
        t = r["team"]
        club_projections.append(
            {
                "team": t,
                "is_lfc": bool(r.get("is_lfc")),
                "position": int(r["position"]),
                "played": int(r["played"]),
                "points": int(r["points"]),
                "gd": int(r["gd"]),
                "remaining_matches": max(0, 38 - int(r["played"])),
                "projected_points": round(club_pts_sums[t] / TRIALS, 1),
                "projected_gd": round(club_gd_sums[t] / TRIALS, 1),
                "title_pct": round((rival_title_counts[t] / TRIALS) * 100, 1),
                "top4_pct": round((club_top4_counts[t] / TRIALS) * 100, 1),
                "top5_pct": round((club_top5_counts[t] / TRIALS) * 100, 1),
                "remaining_fdr": rem_fdr_map.get(t),
                "remaining_opp_ppg": rem_opp_ppg_map.get(t),
            }
        )
    club_projections.sort(key=lambda c: (-c["top4_pct"], -c["projected_points"], c["position"]))
    top4_sum_all = round(sum(c["top4_pct"] for c in club_projections), 1)
    assert abs(top4_sum_all - 400.0) <= 1.0, f"20-club top4_pct sum drifted from 400%: {top4_sum_all}"

    # E2: "What is at stake" — group the existing 3,000 trials by Liverpool's next PL match result
    headline_top4_pct = round((top4_finishes / TRIALS) * 100, 1)
    next_pl_match_stakes: dict[str, Any] | None = None
    if next_lfc_pl_fx is not None and sum(stakes_trials.values()) == TRIALS:
        nfid, nkick, nh, na, ngw = next_lfc_pl_fx
        lfc_is_home = nh == lfc_team_name
        lam_h, lam_a = match_lambdas(ratings, avg_gpg, nh, na)
        p_h, p_d, p_a = exact_poisson_probs(lam_h, lam_a)
        p_win = p_h if lfc_is_home else p_a
        p_draw = p_d
        p_loss = p_a if lfc_is_home else p_h

        top4_w = round((stakes_top4["W"] / stakes_trials["W"]) * 100, 1) if stakes_trials["W"] else None
        top4_d = round((stakes_top4["D"] / stakes_trials["D"]) * 100, 1) if stakes_trials["D"] else None
        top4_l = round((stakes_top4["L"] / stakes_trials["L"]) * 100, 1) if stakes_trials["L"] else None

        weighted_emp = round(((stakes_top4["W"] + stakes_top4["D"] + stakes_top4["L"]) / TRIALS) * 100, 1)
        weighted_ana = (
            round((p_win * top4_w + p_draw * top4_d + p_loss * top4_l) / 100.0, 1)
            if (top4_w is not None and top4_d is not None and top4_l is not None)
            else None
        )
        next_pl_match_stakes = {
            "fixture_id": nfid,
            "gameweek": ngw,
            "kickoff_time": nkick,
            "home_team": nh,
            "away_team": na,
            "lfc_venue": "H" if lfc_is_home else "A",
            "headline_top4_pct": headline_top4_pct,
            "top4_if_win": top4_w,
            "top4_if_draw": top4_d,
            "top4_if_loss": top4_l,
            "win_swing": round(top4_w - headline_top4_pct, 1) if top4_w is not None else None,
            "draw_swing": round(top4_d - headline_top4_pct, 1) if top4_d is not None else None,
            "loss_swing": round(top4_l - headline_top4_pct, 1) if top4_l is not None else None,
            "trials_win": stakes_trials["W"],
            "trials_draw": stakes_trials["D"],
            "trials_loss": stakes_trials["L"],
            "sim_win_pct": round((stakes_trials["W"] / TRIALS) * 100, 1),
            "sim_draw_pct": round((stakes_trials["D"] / TRIALS) * 100, 1),
            "sim_loss_pct": round((stakes_trials["L"] / TRIALS) * 100, 1),
            "weighted_top4_empirical_pct": weighted_emp,
            "weighted_top4_analytical_pct": weighted_ana,
        }

    # Genuine 3,000-trial Monte Carlo over remaining Champions League League Phase fixtures
    cl_sim = _simulate_cl_league_phase(cl_standings, fd_raw, random.Random(SEED + 7))

    payload = {
        "updated_at": utc_now_iso(),
        "season": pl_data.get("season", ""),
        "model_version": MODEL_VERSION,
        "stale": False,
        "stale_since": None,
        "stale_reason": None,
        "trials": TRIALS,
        "remaining_pl_matches": remaining,
        "projected_points": avg_pts,
        "projected_gd": avg_gd,
        "p10_points": p10,
        "median_points": p50,
        "p90_points": p90,
        "title_pct": round((title_wins / TRIALS) * 100, 1),
        "top4_pct": headline_top4_pct,
        "top5_ucl_pct": round((top5_finishes / TRIALS) * 100, 1),
        "cl_simulated": cl_sim["cl_simulated"],
        "cl_top8_pct": cl_sim["cl_top8_pct"],
        "cl_top24_pct": cl_sim["cl_top24_pct"],
        "remaining_cl_matches": cl_sim["remaining_cl_matches"],
        "model_meta": {
            "uses_xg": uses_xg,
            "uses_real_fixtures": uses_real_fixtures,
            "schedule_integrity_verified": schedule_verified,
            "prior_games": int(PL_PRIOR_GAMES),
            "xg_weight": 0.70 if uses_xg else 0.0,
            "cl_simulated": cl_sim["cl_simulated"],
        },
        "next_pl_match_stakes": next_pl_match_stakes,
        "club_projections": club_projections,
        "contenders": contenders,
        "points_histogram": hist,
    }

    write_json(PUBLIC_DATA_DIR / "projection.json", payload)
    print(
        f"[05_generate_projection] Projected {avg_pts} pts (P10={p10}, P90={p90}) | "
        f"Title: {payload['title_pct']}% | Top 4: {payload['top4_pct']}% | "
        f"xG={uses_xg}, real_fixtures={uses_real_fixtures}, CL_sim={cl_sim['cl_simulated']} (Top8={cl_sim['cl_top8_pct']}%)"
    )
    print(f"  Top contenders: {[(c['team'], c['title_pct']) for c in contenders[:4]]}")
    return payload


if __name__ == "__main__":
    run()
