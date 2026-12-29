"""06_fetch_news_and_moves.py — Fetch live LFC RSS news, squad availability, and verified + auto-detected transfers.

Key integrity rules:
  1. NEVER invent fake RSS headlines if feeds fail — preserve last-good real headlines and set `rss_stale: true`.
  2. Automatically detect BOTH mid-season departures (via FPL transfer news) AND mid-season arrivals
     (by diffing live FPL/ESPN squad rosters against `data/archive/lfc_squad_baseline_<season>.json`).

Outputs:
  - public/data/news_ticker.json
  - public/data/transfers.json
"""

from __future__ import annotations

import html
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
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

TRANSFER_PATTERN = re.compile(
    r"\b("
    r"transfers?|signings?|signed|signs|sign\s+for|loans?|loaned|"
    r"contracts?|contract\s+extension|free\s+agent|release\s+clause|"
    r"transfer\s+window|january\s+window|summer\s+window|deadline\s+day|"
    r"bids?\s+for|offers?\s+for|linked\s+with|exits?|departures?|"
    r"joined|joins|permanent\s+deal|transfer\s+target"
    r")\b",
    re.IGNORECASE,
)

POS_MAP = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}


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
                "is_transfer": bool(TRANSFER_PATTERN.search(title)),
            }
        )
    return items


def _detect_auto_arrivals(
    season_label: str,
    fpl_raw: dict[str, Any],
    espn_raw: dict[str, Any],
    known_transfer_norms: set[str],
) -> list[dict[str, Any]]:
    """Detect mid-season (e.g. January window) squad arrivals by diffing live FPL/ESPN rosters against baseline."""
    slug = season_label.replace("-", "_")
    baseline_path = ARCHIVE_DIR / f"lfc_squad_baseline_{slug}.json"
    arrivals_path = ARCHIVE_DIR / f"lfc_auto_arrivals_{slug}.json"

    fpl_live = bool(fpl_raw.get("live")) and not bool(fpl_raw.get("fetch_failed"))
    espn_live = bool(espn_raw.get("live"))

    existing_arrivals_doc = read_json(arrivals_path, {}) or {}
    arrivals: list[dict[str, Any]] = list(existing_arrivals_doc.get("arrivals") or [])

    if not fpl_live and not espn_live:
        return arrivals

    # Build current active player registries from live FPL & ESPN feeds
    cur_fpl_ids: set[int] = set()
    cur_fpl_by_id: dict[int, dict[str, Any]] = {}
    for p in fpl_raw.get("lfc_players") or []:
        news_l = (p.get("news") or "").lower()
        if p.get("status") == "u" and any(k in news_l for k in ("permanently", "on loan", "left the club")):
            continue
        pid = int(p.get("id") or 0)
        if pid:
            cur_fpl_ids.add(pid)
            cur_fpl_by_id[pid] = p

    cur_espn_norms: set[str] = set()
    cur_espn_by_norm: dict[str, dict[str, Any]] = {}
    for r in espn_raw.get("roster") or []:
        nk = _norm_key(r.get("name") or "")
        if nk:
            cur_espn_norms.add(nk)
            cur_espn_by_norm[nk] = r

    baseline = read_json(baseline_path)
    if not baseline:
        # First-time snapshot (pre-window baseline) — record all currently rostered players
        write_json(
            baseline_path,
            {
                "season": season_label,
                "snapshot_date": utc_now_iso()[:10],
                "note": "Baseline Liverpool FC squad snapshot used to automatically detect mid-season arrivals.",
                "fpl_ids": sorted(cur_fpl_ids),
                "fpl_names": sorted({_norm_key(f"{p.get('first_name','')} {p.get('second_name','')}") for p in cur_fpl_by_id.values()}),
                "espn_names": sorted(cur_espn_norms),
            },
        )
        print(
            f"[06_fetch_news_and_moves] Saved squad baseline ({len(cur_fpl_ids)} FPL IDs, "
            f"{len(cur_espn_norms)} ESPN players) for automatic arrival detection"
        )
        return arrivals

    base_fpl_ids = set(baseline.get("fpl_ids") or [])
    base_names = set(baseline.get("fpl_names") or []) | set(baseline.get("espn_names") or [])
    already_logged = {_norm_key(a.get("player", "")) for a in arrivals} | known_transfer_norms

    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    window_label = f"Winter {now.year}" if now.month in (1, 2) else f"In-Season {season_label}"
    added_any = False

    # 1. New FPL arrivals
    for pid in sorted(cur_fpl_ids - base_fpl_ids):
        p = cur_fpl_by_id[pid]
        full_name = f"{p.get('first_name', '')} {p.get('second_name', '')}".strip()
        nk = _norm_key(full_name)
        if not nk or nk in base_names or nk in already_logged:
            continue
        pos = POS_MAP.get(int(p.get("element_type", 3)), "MID")
        arrivals.append(
            {
                "date": today,
                "window": window_label,
                "type": "Signing / Added",
                "player": full_name,
                "club": "",
                "detail": f"Added to Liverpool FC Premier League squad ({pos}) — auto-detected via Official FPL feed.",
                "direction": "in",
                "auto_detected": True,
            }
        )
        already_logged.add(nk)
        added_any = True

    # 2. New ESPN roster arrivals (catches players registered before FPL adds them)
    for nk in sorted(cur_espn_norms - base_names):
        if nk in already_logged:
            continue
        r = cur_espn_by_norm[nk]
        shirt = r.get("shirt_number")
        shirt_txt = f" (#{shirt})" if shirt is not None else ""
        arrivals.append(
            {
                "date": today,
                "window": window_label,
                "type": "Signing / Added",
                "player": r["name"],
                "club": "",
                "detail": f"Added to Liverpool FC first-team roster{shirt_txt} — auto-detected via ESPN roster feed.",
                "direction": "in",
                "auto_detected": True,
            }
        )
        already_logged.add(nk)
        added_any = True

    if added_any:
        write_json(arrivals_path, {"season": season_label, "updated_at": utc_now_iso(), "arrivals": arrivals})
        print(f"[06_fetch_news_and_moves] Auto-detected new squad arrival(s); total auto arrivals = {len(arrivals)}")

    return arrivals


def _load_season_transfers(
    season_label: str,
    fpl_raw: dict[str, Any],
    espn_raw: dict[str, Any],
) -> list[dict[str, Any]]:
    """Load verified season transfers + auto-detected arrivals + live FPL departures/loans."""
    slug = season_label.replace("-", "_")
    archive_path = ARCHIVE_DIR / f"lfc_transfers_{slug}.json"
    archive = read_json(archive_path, {}) or {}
    transfers: list[dict[str, Any]] = list(archive.get("transfers") or [])

    known_players = {_norm_key(t.get("player", "")) for t in transfers}
    known_lasts = {_norm_key(t.get("player", "")).split()[-1] for t in transfers if t.get("player")}

    # Merge auto-detected mid-season arrivals (January window & beyond)
    auto_arrivals = _detect_auto_arrivals(season_label, fpl_raw, espn_raw, known_players)
    for arr in auto_arrivals:
        nk = _norm_key(arr.get("player", ""))
        if nk and nk not in known_players:
            transfers.append(arr)
            known_players.add(nk)

    # Automatically ingest live departures / loans reported by the Official FPL API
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
    espn_raw = read_json(RAW_DIR / "espn_raw.json", {}) or {}
    existing_transfers = read_json(PUBLIC_DATA_DIR / "transfers.json", {}) or {}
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

    # 2. Fetch live RSS headlines — NEVER fabricate fake headlines if RSS fails!
    rss_items: list[dict[str, Any]] = []
    rss_live = False
    rss_stale = False
    rss_stale_since = None
    rss_updated_at = utc_now_iso()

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
        prev_news = existing_transfers.get("news") or []
        if prev_news:
            rss_items = prev_news
            rss_stale = True
            rss_stale_since = existing_transfers.get("rss_stale_since") or existing_transfers.get("rss_updated_at") or existing_transfers.get("updated_at")
            rss_updated_at = rss_stale_since or rss_updated_at
            print(f"[06_fetch_news_and_moves] RSS unavailable — preserved {len(prev_news)} last-good headlines (stale since {rss_stale_since})")
        else:
            rss_stale = True
            rss_stale_since = None
            print("[06_fetch_news_and_moves] RSS unavailable and no cached headlines exist — publishing empty news list")

    transfers = _load_season_transfers(season_label, fpl_raw, espn_raw)
    transfer_news = [item for item in rss_items if TRANSFER_PATTERN.search(item.get("headline", ""))][:6]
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
            "rss_stale": rss_stale,
            "rss_stale_since": rss_stale_since,
            "count": len(ticker_items),
            "items": ticker_items,
        },
    )
    write_json(
        PUBLIC_DATA_DIR / "transfers.json",
        {
            "season": season_label,
            "updated_at": utc_now_iso(),
            "rss_updated_at": rss_updated_at,
            "rss_stale": rss_stale,
            "rss_stale_since": rss_stale_since,
            "availability": availability_moves,
            "transfers": transfers,
            "transfer_news": transfer_news,
            "news": rss_items[:12],
        },
    )
    print(
        f"[06_fetch_news_and_moves] Ticker ready ({season_label}): {len(rss_items)} news "
        f"(live={rss_live}, stale={rss_stale}), {len(availability_moves)} squad updates, {len(transfers)} club moves"
    )
    return {"ticker_items": len(ticker_items), "rss_live": rss_live, "rss_stale": rss_stale}


if __name__ == "__main__":
    run()
