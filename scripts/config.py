"""Shared configuration and HTTP helpers for LFC Data Bot pipeline."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv_fallback(env_path: Path) -> None:
    """Minimal .env parser so .env always loads even if python-dotenv is not installed."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


try:
    from dotenv import load_dotenv

    load_dotenv(ROOT_DIR / ".env")
except ImportError:
    _load_dotenv_fallback(ROOT_DIR / ".env")

try:
    import requests  # type: ignore
except ImportError:
    requests = None

DATA_DIR = ROOT_DIR / "data"
ARCHIVE_DIR = DATA_DIR / "archive"
RAW_DIR = DATA_DIR / "raw"
PUBLIC_DATA_DIR = ROOT_DIR / "public" / "data"

for _dir in (DATA_DIR, ARCHIVE_DIR, RAW_DIR, PUBLIC_DATA_DIR):
    _dir.mkdir(parents=True, exist_ok=True)

# Official API identifiers for Liverpool Football Club
FOOTBALL_DATA_BASE = "https://api.football-data.org/v4"
LFC_FOOTBALL_DATA_ID = 64
FPL_BASE = "https://fantasy.premierleague.com/api"
LFC_FPL_NAME = "Liverpool"
LFC_FPL_CODE = 14  # Stable Opta/FPL club code for Liverpool FC

USER_AGENT = "LFCDataBot/1.0 (+https://github.com/lfc-data-bot; editorial stats dashboard)"

# RSS news feeds (keyless)
RSS_FEEDS = [
    ("BBC Sport", "https://feeds.bbci.co.uk/sport/football/teams/liverpool/rss.xml"),
    ("The Guardian", "https://www.theguardian.com/football/liverpool/rss"),
    ("ESPN FC", "https://www.espn.com/espn/rss/soccer/news"),
]

# Club name normalization so FPL and Football-Data.org always align cleanly
TEAM_SHORT_NAMES: dict[str, str] = {
    "Liverpool FC": "Liverpool",
    "Arsenal FC": "Arsenal",
    "Manchester City FC": "Man City",
    "Chelsea FC": "Chelsea",
    "Aston Villa FC": "Aston Villa",
    "Newcastle United FC": "Newcastle",
    "Tottenham Hotspur FC": "Spurs",
    "Brighton & Hove Albion FC": "Brighton",
    "Nottingham Forest FC": "Nott'm Forest",
    "AFC Bournemouth": "Bournemouth",
    "Fulham FC": "Fulham",
    "Brentford FC": "Brentford",
    "Manchester United FC": "Man Utd",
    "West Ham United FC": "West Ham",
    "Crystal Palace FC": "Crystal Palace",
    "Everton FC": "Everton",
    "Wolverhampton Wanderers FC": "Wolves",
    "Leicester City FC": "Leicester",
    "Ipswich Town FC": "Ipswich",
    "Southampton FC": "Southampton",
    "Leeds United FC": "Leeds",
    "Burnley FC": "Burnley",
    "Sunderland AFC": "Sunderland",
}

# Premier League stadiums & capacities for Fan Support section
PL_STADIUMS: dict[str, tuple[str, int, int]] = {
    # Club: (Stadium, Avg Home Attendance benchmark, Capacity)
    "Man Utd": ("Old Trafford", 73747, 74310),
    "West Ham": ("London Stadium", 62462, 62500),
    "Spurs": ("Tottenham Hotspur Stadium", 61127, 62850),
    "Liverpool": ("Anfield", 60324, 61276),
    "Arsenal": ("Emirates Stadium", 60251, 60704),
    "Man City": ("Etihad Stadium", 52756, 53400),
    "Newcastle": ("St James' Park", 52187, 52305),
    "Sunderland": ("Stadium of Light", 46420, 49000),
    "Everton": ("Hill Dickinson Stadium", 51850, 52888),
    "Aston Villa": ("Villa Park", 42082, 42657),
    "Chelsea": ("Stamford Bridge", 39672, 40341),
    "Leeds": ("Elland Road", 36840, 37645),
    "Brighton": ("Amex Stadium", 31482, 31876),
    "Wolves": ("Molineux", 30784, 31750),
    "Nott'm Forest": ("City Ground", 30018, 30404),
    "Leicester": ("King Power Stadium", 31448, 32261),
    "Southampton": ("St Mary's Stadium", 30861, 32384),
    "Ipswich": ("Portman Road", 29742, 30017),
    "Fulham": ("Craven Cottage", 26825, 29600),
    "Crystal Palace": ("Selhurst Park", 25120, 25486),
    "Coventry City": ("Coventry Building Society Arena", 30150, 32609),
    "Hull City": ("MKM Stadium", 23480, 25586),
    "Burnley": ("Turf Moor", 21180, 21944),
    "Brentford": ("Gtech Community Stadium", 17082, 17250),
    "Bournemouth": ("Vitality Stadium", 11184, 11307),
}


def get_season_start_year() -> int:
    """Return current European football season start year (Aug-Jul cycle)."""
    override = os.environ.get("LFC_SEASON_YEAR", "").strip()
    if override.isdigit():
        return int(override)
    now = datetime.now(timezone.utc)
    return now.year if now.month >= 8 else now.year - 1


def format_season_label(start_year: int) -> str:
    return f"{start_year}-{str(start_year + 1)[-2:]}"


def normalize_team_name(name: str) -> str:
    if not name:
        return ""
    if name in TEAM_SHORT_NAMES:
        return TEAM_SHORT_NAMES[name]
    cleaned = name.replace(" FC", "").replace(" AFC", "").strip()
    aliases = {
        "Manchester City": "Man City",
        "Manchester United": "Man Utd",
        "Man United": "Man Utd",
        "Tottenham Hotspur": "Spurs",
        "Tottenham": "Spurs",
        "Nottingham Forest": "Nott'm Forest",
        "Nottingham": "Nott'm Forest",
        "Wolverhampton Wanderers": "Wolves",
        "Wolverhampton": "Wolves",
        "Brighton & Hove Albion": "Brighton",
        "Brighton and Hove Albion": "Brighton",
        "Brighton Hove": "Brighton",
        "Newcastle United": "Newcastle",
        "West Ham United": "West Ham",
        "Leicester City": "Leicester",
        "Ipswich Town": "Ipswich",
        "Leeds United": "Leeds",
        "Atleti": "Atlético Madrid",
    }
    return aliases.get(cleaned, cleaned)


def http_get_json_with_headers(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: int = 20,
    retries: int = 2,
) -> tuple[Any, dict[str, str]]:
    """Fetch JSON over HTTP and return (payload, lowercased_response_headers).

    Honors Football-Data.org v4 rate-limit headers (X-RequestCounter-Reset) on HTTP 429.
    """
    req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)

    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            if requests is not None:
                resp = requests.get(url, headers=req_headers, timeout=timeout)
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                if resp.status_code == 429 and attempt < retries:
                    reset_s = int(resp_headers.get("x-requestcounter-reset", "62") or "62")
                    wait_s = max(5, min(70, reset_s + 2))
                    print(f"[http] 429 throttled on {url}; sleeping {wait_s}s per X-RequestCounter-Reset")
                    time.sleep(wait_s)
                    continue
                resp.raise_for_status()
                return resp.json(), resp_headers

            req = urllib.request.Request(url, headers=req_headers)
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                    return json.loads(resp.read().decode("utf-8")), resp_headers
            except urllib.error.HTTPError as http_err:
                err_headers = {k.lower(): v for k, v in (http_err.headers.items() if http_err.headers else [])}
                if http_err.code == 429 and attempt < retries:
                    reset_s = int(err_headers.get("x-requestcounter-reset", "62") or "62")
                    wait_s = max(5, min(70, reset_s + 2))
                    print(f"[http] 429 throttled on {url}; sleeping {wait_s}s per X-RequestCounter-Reset")
                    time.sleep(wait_s)
                    continue
                raise
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GET {url} failed: {last_err}") from last_err


def http_get_json(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: int = 20,
    retries: int = 2,
) -> Any:
    """Fetch JSON over HTTP using requests if available, else urllib."""
    data, _ = http_get_json_with_headers(url, headers=headers, timeout=timeout, retries=retries)
    return data


def http_get_text(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: int = 15,
) -> str:
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    if requests is not None:
        resp = requests.get(url, headers=req_headers, timeout=timeout)
        resp.raise_for_status()
        return resp.text
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
