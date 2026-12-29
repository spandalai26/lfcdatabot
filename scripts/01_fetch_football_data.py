"""01_fetch_football_data.py — Fetch Premier League & Champions League data from Football-Data.org v4.

Implements Football-Data.org v4 throttling compliance per:
https://docs.football-data.org/general/v4/lookup_tables.html
  - Reads X-Requests-Available-Minute (free tier: 10 requests/min)
  - Reads X-RequestCounter-Reset (seconds until minute counter resets)
  - Dynamically pauses before exhausting the per-minute quota
  - Auto-detects the active season from /competitions/PL/standings unless LFC_SEASON_YEAR is set
"""

from __future__ import annotations

import os
import time
from typing import Any

from config import (
    FOOTBALL_DATA_BASE,
    LFC_FOOTBALL_DATA_ID,
    RAW_DIR,
    format_season_label,
    get_season_start_year,
    http_get_json_with_headers,
    read_json,
    utc_now_iso,
    write_json,
)


def _respect_fd_throttle(resp_headers: dict[str, str], more_requests_coming: bool) -> dict[str, Any]:
    """Inspect Football-Data.org rate-limit headers and pause if quota is nearly exhausted."""
    avail_raw = resp_headers.get("x-requests-available-minute") or resp_headers.get("x-requestsavailable")
    reset_raw = resp_headers.get("x-requestcounter-reset")
    avail = int(avail_raw) if (avail_raw and avail_raw.lstrip("-").isdigit()) else None
    reset = int(reset_raw) if (reset_raw and reset_raw.lstrip("-").isdigit()) else None

    if more_requests_coming:
        if avail is not None and avail <= 1:
            wait_s = max(5, min(68, (reset or 60) + 2))
            print(
                f"[01_fetch_football_data] Quota low (X-Requests-Available-Minute={avail}); "
                f"sleeping {wait_s}s until X-RequestCounter-Reset"
            )
            time.sleep(wait_s)
        else:
            # Gentle pacing between the 4 calls in a single run (well under 10 req/min)
            time.sleep(1.5)

    return {"requests_available_minute": avail, "request_counter_reset": reset}


def _extract_season_year(standings_payload: dict[str, Any] | None) -> int | None:
    if not standings_payload:
        return None
    season = standings_payload.get("season") or {}
    start_date = season.get("startDate") or ""
    if len(start_date) >= 4 and start_date[:4].isdigit():
        return int(start_date[:4])
    return None


def run(offline: bool = False) -> dict[str, Any]:
    out_path = RAW_DIR / "football_data_raw.json"
    api_key = os.environ.get("FOOTBALL_DATA_API_KEY", "").strip()
    season_override = os.environ.get("LFC_SEASON_YEAR", "").strip()
    fallback_year = get_season_start_year()

    if offline or not api_key:
        reason = "offline mode requested" if offline else "FOOTBALL_DATA_API_KEY not set"
        existing = read_json(out_path)
        if existing and existing.get("live"):
            print(f"[01_fetch_football_data] Keeping cached live Football-Data payload ({reason})")
            return existing
        stub = {
            "live": False,
            "reason": reason,
            "season_year": fallback_year,
            "season": format_season_label(fallback_year),
            "fetched_at": utc_now_iso(),
            "team": None,
            "pl_standings": None,
            "cl_standings": None,
            "matches": [],
        }
        write_json(out_path, stub)
        print(f"[01_fetch_football_data] Skipped live call ({reason}); downstream will use FPL + fallback")
        return stub

    headers = {"X-Auth-Token": api_key}
    target_year = int(season_override) if season_override.isdigit() else fallback_year
    season_qs = f"?season={target_year}"

    payload: dict[str, Any] = {
        "live": True,
        "season_year": target_year,
        "season": format_season_label(target_year),
        "fetched_at": utc_now_iso(),
        "throttle": {},
        "cl_all_matches": [],
        "cl_finished_matches": [],
        "errors": [],
    }

    # Fetch PL standings first so we learn the active live season from Football-Data.org itself
    ordered_calls: list[tuple[str, str]] = [
        ("pl_standings", f"{FOOTBALL_DATA_BASE}/competitions/PL/standings{season_qs}"),
        ("cl_standings", f"{FOOTBALL_DATA_BASE}/competitions/CL/standings{season_qs}"),
        ("team", f"{FOOTBALL_DATA_BASE}/teams/{LFC_FOOTBALL_DATA_ID}"),
    ]

    for idx, (key, url) in enumerate(ordered_calls):
        try:
            data, resp_headers = http_get_json_with_headers(url, headers=headers)
            payload[key] = data
            payload["throttle"] = _respect_fd_throttle(resp_headers, more_requests_coming=True)
            if key == "pl_standings":
                detected_year = _extract_season_year(data)
                if detected_year:
                    payload["season_year"] = detected_year
                    payload["season"] = format_season_label(detected_year)
        except Exception as exc:  # noqa: BLE001
            # If ?season=YYYY is not available yet on Football-Data.org, retry active season without ?season=
            if season_qs and url.endswith(season_qs):
                base_url = url[: -len(season_qs)]
                try:
                    print(f"[01_fetch_football_data] {key} with {season_qs} failed ({exc}); retrying active season")
                    data, resp_headers = http_get_json_with_headers(base_url, headers=headers)
                    payload[key] = data
                    payload["throttle"] = _respect_fd_throttle(resp_headers, more_requests_coming=True)
                    if key == "pl_standings":
                        detected_year = _extract_season_year(data)
                        if detected_year:
                            payload["season_year"] = detected_year
                            payload["season"] = format_season_label(detected_year)
                    continue
                except Exception as exc2:  # noqa: BLE001
                    exc = exc2
            payload[key] = None
            payload["errors"].append(f"{key}: {exc}")
            print(f"[01_fetch_football_data] Warning on {key}: {exc}")

    # Fetch Liverpool matches for the detected (or requested) season
    matches_url = f"{FOOTBALL_DATA_BASE}/teams/{LFC_FOOTBALL_DATA_ID}/matches?season={payload['season_year']}"

    try:
        m_data, resp_headers = http_get_json_with_headers(matches_url, headers=headers)
        payload["matches"] = m_data.get("matches", [])
        payload["throttle"] = _respect_fd_throttle(resp_headers, more_requests_coming=True)
    except Exception as exc:  # noqa: BLE001
        payload["matches"] = []
        payload["errors"].append(f"matches: {exc}")
        print(f"[01_fetch_football_data] Warning on matches: {exc}")

    # Fetch full CL season matches (1 call — 5 total/run, half the 10 req/min limit)
    # Powers both exact CL Form backfill and real-fixture CL Top-8 Monte Carlo simulation
    try:
        cl_m_url = f"{FOOTBALL_DATA_BASE}/competitions/CL/matches?season={payload['season_year']}"
        cl_m_data, resp_headers = http_get_json_with_headers(cl_m_url, headers=headers)
        all_cl = cl_m_data.get("matches", [])
        payload["cl_all_matches"] = all_cl
        payload["cl_finished_matches"] = [m for m in all_cl if m.get("status") == "FINISHED"]
        payload["throttle"] = _respect_fd_throttle(resp_headers, more_requests_coming=False)
        print(
            f"[01_fetch_football_data] Fetched {len(all_cl)} CL matches "
            f"({len(payload['cl_finished_matches'])} finished) for form & Monte Carlo"
        )
    except Exception as exc:  # noqa: BLE001
        payload["errors"].append(f"cl_all_matches: {exc}")
        print(f"[01_fetch_football_data] Warning on cl_all_matches: {exc}")

    if payload.get("pl_standings") is None and not payload.get("matches"):
        existing = read_json(out_path)
        if existing and existing.get("live"):
            existing["fetch_failed"] = True
            existing["fetch_errors"] = payload.get("errors", [])
            write_json(out_path, existing)
            print("[01_fetch_football_data] Live fetch failed; preserving last-good cached Football-Data payload")
            return existing
        payload["live"] = False
    else:
        payload["fetch_failed"] = False

    write_json(out_path, payload)
    avail = payload["throttle"].get("requests_available_minute")
    reset = payload["throttle"].get("request_counter_reset")
    print(
        f"[01_fetch_football_data] Live fetch complete: season={payload['season']}, "
        f"{len(payload.get('matches') or [])} matches, "
        f"quota_remaining={avail}/min (reset in {reset}s)"
    )
    return payload


if __name__ == "__main__":
    run()
