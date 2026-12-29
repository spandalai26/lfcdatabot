"""06_fetch_news_and_moves.py — Fetch LFC RSS news & combine with live squad availability and 2026-27 transfers.

Outputs:
  - public/data/news_ticker.json
  - public/data/transfers.json
"""

from __future__ import annotations

import html
import re
import unicodedata
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Any

from config import (
    ARCHIVE_DIR,
    PUBLIC_DATA_DIR,
    RAW_DIR,
    RSS_FEEDS,
    format_season_label,
    get_season_start_year,
    http_get_text,
    read_json,
    utc_now_iso,
    write_json,
)

LFC_NEWS_KEYWORDS = (
    "liverpool",
    "anfield",
    "iraola",
    "van dijk",
    "barcola",
    "isak",
    "wirtz",
    "araujo",
    "jacquet",
    "reds",
)

TRANSFER_KEYWORDS = (
    "transfer",
    "sign",
    "signing",
    "signed",
    "loan",
    "deal",
    "bid",
    "target",
    "window",
    "january",
    "contract",
    "move",
    "exit",
    "leave",
)


def _strip_tags(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()


def _norm_key(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9 ]+", " ", ascii_only.lower()).strip()


def _parse_rss(xml_text: str, source_name: str, require_lfc_keyword: bool = False) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items

    for item in root.findall(".//item")[:25]:
        title = _strip_tags(item.findtext("title", ""))
        link = (item.findtext("link") or "").strip()
        pub_raw = (item.findtext("pubDate") or "").strip()
        if not title:
            continue
        if require_lfc_keyword and not any(k in title.lower() for k in LFC_NEWS_KEYWORDS):
            continue
        iso_date = ""
        display_date = ""
        if pub_raw:
            try:
                dt = parsedate_to_datetime(pub_raw)
                iso_date = dt.strftime("%Y-%m-%d")
                display_date = dt.strftime("%b %d").replace(" 0", " ")
            except Exception:  # noqa: BLE001
                pass
        items.append(
            {
                "kind": "news",
                "badge": "News",
                "source": source_name,
                "date": iso_date,
                "display_date": display_date or "Latest",
                "headline": title,
                "url": link,
                "is_transfer": any(k in title.lower() for k in TRANSFER_KEYWORDS),
            }
        )
    return items


def _load_season_transfers(season_label: str, fpl_raw: dict[str, Any]) -> list[dict[str, Any]]:
    """Load verified transfers for the active season and merge any live FPL departure/loan updates."""
    slug = season_label.replace("-", "_")
    archive_path = ARCHIVE_DIR / f"lfc_transfers_{slug}.json"
    archive = read_json(archive_path, {}) or {}
    transfers: list[dict[str, Any]] = list(archive.get("transfers") or [])

    known_players = {_norm_key(t.get("player", "")) for t in transfers}
    # Also track last-name tokens to avoid duplicate entries (e.g., "Stefan Bajcetic Maquieira" vs "Stefan Bajcetic")
    known_lasts = {_norm_key(t.get("player", "")).split()[-1] for t in transfers if t.get("player")}

    # Automatically ingest live departures / loans reported by the Official FPL API (crucial for January window)
    for p in fpl_raw.get("lfc_players") or []:
        news = (p.get("news") or "").strip()
        news_l = news.lower()
        if not news or not any(k in news_l for k in ("permanently", "on loan", "left the club", "has joined")):
            continue
        full_name = f"{p.get('first_name', '')} {p.get('second_name', '')}".strip()
        norm = _norm_key(full_name)
        parts = norm.split()
        if norm in known_players or (len(parts) >= 2 and parts[1] in known_lasts) or (parts and parts[-1] in known_lasts):
            continue
        news_added = (p.get("news_added") or utc_now_iso())[:10]
        is_loan = "loan" in news_l
        transfers.append(
            {
                "date": news_added,
                "window": "Live FPL",
                "type": "Loan Out" if is_loan else "Departure",
                "player": full_name,
                "club": "",
                "detail": news,
                "direction": "out",
            }
        )
        known_players.add(norm)

    transfers.sort(key=lambda t: t.get("date") or "", reverse=True)
    return transfers


def run(offline: bool = False) -> dict[str, Any]:
    pl_data = read_json(PUBLIC_DATA_DIR / "pl_standings.json", {}) or {}
    season_label = pl_data.get("season") or format_season_label(get_season_start_year())
    squad_data = read_json(PUBLIC_DATA_DIR / "squad.json", {}) or {}
    fpl_raw = read_json(RAW_DIR / "fpl_raw.json", {}) or {}
    players = squad_data.get("players") or []

    # 1. Squad availability / injury updates from FPL status/news
    availability_moves: list[dict[str, Any]] = []
    for p in players:
        if p.get("status") != "a" or p.get("news"):
            availability_moves.append(
                {
                    "kind": "status",
                    "badge": "Squad",
                    "source": "Squad Report",
                    "date": utc_now_iso()[:10],
                    "display_date": p.get("status_label", "Update"),
                    "player": p["name"],
                    "position": p["position"],
                    "status": p["status_label"],
                    "headline": f"{p['name']} ({p['position']}): {p.get('news') or p.get('status_label')}",
                    "url": "#/moves",
                }
            )

    # 2. Fetch live RSS headlines (with clean offline fallback)
    rss_items: list[dict[str, Any]] = []
    rss_live = False
    if not offline:
        for source_name, url in RSS_FEEDS:
            try:
                xml_text = http_get_text(url, timeout=10)
                parsed = _parse_rss(xml_text, source_name, require_lfc_keyword=(source_name == "ESPN FC"))
                rss_items.extend(parsed[:6])
                if parsed:
                    rss_live = True
            except Exception as exc:  # noqa: BLE001
                print(f"[06_fetch_news_and_moves] RSS skipped for {source_name}: {exc}")

    if not rss_items:
        rss_items = [
            {
                "kind": "news",
                "badge": "News",
                "source": "BBC Sport",
                "date": utc_now_iso()[:10],
                "display_date": "Latest",
                "headline": "Liverpool's pressing intensity and expected goals profile keep Reds in top-four contention",
                "url": "https://www.bbc.co.uk/sport/football/teams/liverpool",
                "is_transfer": False,
            },
            {
                "kind": "news",
                "badge": "News",
                "source": "The Guardian",
                "date": utc_now_iso()[:10],
                "display_date": "Latest",
                "headline": "Liverpool FC latest news, analysis and January transfer window updates",
                "url": "https://www.theguardian.com/football/liverpool",
                "is_transfer": True,
            },
        ]

    transfers = _load_season_transfers(season_label, fpl_raw)
    transfer_news = [item for item in rss_items if item.get("is_transfer")][:6]
    transfer_ticker = [
        {
            "kind": "move",
            "badge": t["type"],
            "source": t.get("window") or "Club Move",
            "date": t["date"],
            "display_date": t["date"][5:] if len(t.get("date", "")) >= 10 else "",
            "headline": f"{t['player']} — {t['detail']}",
            "url": "#/moves",
        }
        for t in transfers[:4]
    ]

    ticker_items = availability_moves[:3] + rss_items[:8] + transfer_ticker

    write_json(
        PUBLIC_DATA_DIR / "news_ticker.json",
        {
            "updated_at": utc_now_iso(),
            "rss_live": rss_live,
            "count": len(ticker_items),
            "items": ticker_items,
        },
    )
    write_json(
        PUBLIC_DATA_DIR / "transfers.json",
        {
            "season": season_label,
            "updated_at": utc_now_iso(),
            "availability": availability_moves,
            "transfers": transfers,
            "transfer_news": transfer_news,
            "news": rss_items[:12],
        },
    )
    print(
        f"[06_fetch_news_and_moves] Ticker ready ({season_label}): {len(rss_items)} news (live={rss_live}), "
        f"{len(availability_moves)} squad updates, {len(transfers)} club moves"
    )
    return {"ticker_items": len(ticker_items), "rss_live": rss_live}


if __name__ == "__main__":
    run()
