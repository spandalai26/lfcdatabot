"""Detect Liverpool FC season phase (mirrors stiles/dodgers season_phase.py)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def detect_season_phase(matches: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Classify the current football calendar into preseason, regular_season, run_in, or offseason."""
    now = datetime.now(timezone.utc)
    month = now.month

    pl_played = 0
    cl_active = False
    if matches:
        pl_played = sum(
            1
            for m in matches
            if m.get("competition_code") == "PL" and m.get("status") == "FINISHED"
        )
        cl_active = any(m.get("competition_code") == "CL" for m in matches)

    if pl_played >= 38 or month in (6, 7):
        phase = "offseason" if month in (6, 7) else "season_complete"
        label = "Offseason" if phase == "offseason" else "Season complete"
    elif month == 8 and pl_played == 0:
        phase = "preseason"
        label = "Preseason"
    elif pl_played >= 30:
        phase = "run_in"
        label = "Title run-in"
    else:
        phase = "regular_season"
        label = "Regular season"

    return {
        "phase": phase,
        "label": label,
        "pl_matches_played": pl_played,
        "cl_active": cl_active,
        "detected_at": now.replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    }


if __name__ == "__main__":
    import json

    print(json.dumps(detect_season_phase(), indent=2))
