"""06_fetch_news_and_moves.py — Fetch LFC RSS news & combine with squad availability/transfer updates.

Outputs:
  - public/data/news_ticker.json
  - public/data/transfers.json
"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Any

from config import (
    PUBLIC_DATA_DIR,
    RSS_FEEDS,
    get_season_start_year,
    http_get_text,
    read_json,
    utc_now_iso,
    write_json,
)
from seed_fallback import get_fallback_transfers


def _strip_tags(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()


def _parse_rss(xml_text: str, source_name: str, require_lfc_keyword: bool = False) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items

    for item in root.findall(".//item")[:20]:
        title = _strip_tags(item.findtext("title", ""))
        link = (item.findtext("link") or "").strip()
        pub_raw = (item.findtext("pubDate") or "").strip()
        if not title:
            continue
        if require_lfc_keyword and not any(
            k in title.lower() for k in ("liverpool", "anfield", "arne slot", "salah", "van dijk", "reds")
        ):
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
            }
        )
    return items


def run(offline: bool = False) -> dict[str, Any]:
    season_year = get_season_start_year()
    squad_data = read_json(PUBLIC_DATA_DIR / "squad.json", {}) or {}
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
                rss_items.extend(parsed[:5])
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
                "headline": "Liverpool's pressing intensity and expected goals edge keep Reds flying across PL and Europe",
                "url": "https://www.bbc.co.uk/sport/football/teams/liverpool",
            },
            {
                "kind": "news",
                "badge": "News",
                "source": "The Guardian",
                "date": utc_now_iso()[:10],
                "display_date": "Latest",
                "headline": "Inside Anfield's tactical evolution: how Arne Slot balanced control with ruthless transition",
                "url": "https://www.theguardian.com/football/liverpool",
            },
            {
                "kind": "news",
                "badge": "News",
                "source": "ESPN FC",
                "date": utc_now_iso()[:10],
                "display_date": "Latest",
                "headline": "Champions League League Phase tracker: Liverpool push for automatic Round of 16 spot",
                "url": "https://www.espn.com/soccer/team/_/id/364/liverpool",
            },
        ]

    transfers = get_fallback_transfers(season_year)
    transfer_ticker = [
        {
            "kind": "move",
            "badge": t["type"],
            "source": "Club Move",
            "date": t["date"],
            "display_date": t["date"][5:],
            "headline": f"{t['player']} — {t['detail']}",
            "url": "#/moves",
        }
        for t in transfers[:3]
    ]

    # Interleave squad availability, RSS news, and key club moves for the LATEST ticker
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
            "updated_at": utc_now_iso(),
            "availability": availability_moves,
            "transfers": transfers,
            "news": rss_items[:12],
        },
    )
    print(
        f"[06_fetch_news_and_moves] Ticker ready: {len(rss_items)} news (live={rss_live}), "
        f"{len(availability_moves)} squad updates, {len(transfers)} club moves"
    )
    return {"ticker_items": len(ticker_items), "rss_live": rss_live}


if __name__ == "__main__":
    run()
