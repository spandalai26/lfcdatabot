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


def _name_keys(text: str) -> set[str]:
    """Return canonical full-first-name keys so FPL & ESPN spelling variants dedup without initial collisions.

    Intentionally excludes first-initial + surname (e.g. 'j gomez') so 'Jordan Gomez' never collides with 'Joe Gomez'.
    """
    nk = _norm_key(text)
    if not nk:
        return set()
    parts = nk.split()
    keys = {nk}
    if len(parts) >= 2:
        keys.add(f"{parts[0]} {parts[-1]}")
    if len(parts) >= 3:
        keys.add(f"{parts[0]} {parts[1]}")
    return keys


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
    known_in_keys: set[str],
) -> list[dict[str, Any]]:
    """Detect mid-season squad additions (`direction == 'in'`) by diffing live FPL/ESPN rosters against baseline.

    - Matches on `fpl_id` FIRST before falling back to full-first-name keys (never first-initial + surname).
    - Checks ONLY against prior `in` moves (so a player who left on loan can still be detected on return).
    - Returning loanees tracked in the baseline are labeled "Loan Return".
    - Other unconfirmed additions (potential signings or promoted academy players) are labeled "Added to squad".
    """
    slug = season_label.replace("-", "_")
    baseline_path = ARCHIVE_DIR / f"lfc_squad_baseline_{slug}.json"
    arrivals_path = ARCHIVE_DIR / f"lfc_auto_arrivals_{slug}.json"

    fpl_live = bool(fpl_raw.get("live")) and not bool(fpl_raw.get("fetch_failed"))
    espn_live = bool(espn_raw.get("live"))

    existing_arrivals_doc = read_json(arrivals_path, {}) or {}
    arrivals: list[dict[str, Any]] = list(existing_arrivals_doc.get("arrivals") or [])

    if not fpl_live and not espn_live:
        return arrivals

    # Build current active & loaned-out registries from live FPL & ESPN feeds
    cur_fpl_ids: set[int] = set()
    cur_fpl_by_id: dict[int, dict[str, Any]] = {}
    loaned_fpl_ids: set[int] = set()
    loaned_fpl_names: set[str] = set()
    for p in fpl_raw.get("lfc_players") or []:
        news_l = (p.get("news") or "").lower()
        pid = int(p.get("id") or 0)
        full_name = f"{p.get('first_name', '')} {p.get('second_name', '')}".strip()
        if p.get("status") == "u" and any(k in news_l for k in ("permanently", "on loan", "left the club")):
            if "on loan" in news_l:
                if pid:
                    loaned_fpl_ids.add(pid)
                nk = _norm_key(full_name)
                if nk:
                    loaned_fpl_names.add(nk)
            continue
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
        write_json(
            baseline_path,
            {
                "season": season_label,
                "snapshot_date": utc_now_iso()[:10],
                "note": "Baseline Liverpool FC squad snapshot (including loaned-out players) for automatic squad-addition detection.",
                "fpl_ids": sorted(cur_fpl_ids),
                "fpl_names": sorted({_norm_key(f"{p.get('first_name','')} {p.get('second_name','')}") for p in cur_fpl_by_id.values()}),
                "espn_names": sorted(cur_espn_norms),
                "loaned_out_fpl_ids": sorted(loaned_fpl_ids),
                "loaned_out_names": sorted(loaned_fpl_names),
            },
        )
        print(
            f"[06_fetch_news_and_moves] Saved squad baseline ({len(cur_fpl_ids)} FPL IDs, "
            f"{len(cur_espn_norms)} ESPN players, {len(loaned_fpl_ids)} loaned out)"
        )
        return arrivals

    # Upgrade an older baseline that predates loaned_out tracking
    if "loaned_out_fpl_ids" not in baseline and fpl_live:
        baseline["loaned_out_fpl_ids"] = sorted(loaned_fpl_ids)
        baseline["loaned_out_names"] = sorted(loaned_fpl_names)
        write_json(baseline_path, baseline)

    base_fpl_ids = set(baseline.get("fpl_ids") or [])
    base_active_keys: set[str] = set()
    for nm in (baseline.get("fpl_names") or []) + (baseline.get("espn_names") or []):
        base_active_keys |= _name_keys(nm)

    loaned_base_ids = set(baseline.get("loaned_out_fpl_ids") or [])
    loaned_base_keys: set[str] = set()
    for nm in baseline.get("loaned_out_names") or []:
        loaned_base_keys |= _name_keys(nm)

    seen_in_ids: set[int] = {int(a["fpl_id"]) for a in arrivals if a.get("fpl_id") is not None}
    seen_in_keys: set[str] = set(known_in_keys)
    for a in arrivals:
        seen_in_keys |= _name_keys(a.get("player", ""))

    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    window_label = f"Winter {now.year}" if now.month in (1, 2) else f"In-Season {season_label}"
    added_any = False

    # 1. New active FPL players — match by exact FPL player ID first!
    if fpl_live:
        for pid in sorted(cur_fpl_ids - base_fpl_ids):
            if pid in seen_in_ids:
                continue
            p = cur_fpl_by_id[pid]
            full_name = f"{p.get('first_name', '')} {p.get('second_name', '')}".strip()
            p_keys = _name_keys(full_name)
            if not p_keys or (p_keys & base_active_keys) or (p_keys & seen_in_keys):
                continue
            pos = POS_MAP.get(int(p.get("element_type", 3)), "MID")
            is_loan_return = (pid in loaned_base_ids) or bool(p_keys & loaned_base_keys)
            arrivals.append(
                {
                    "date": today,
                    "window": window_label,
                    "type": "Loan Return" if is_loan_return else "Added to squad",
                    "player": full_name,
                    "fpl_id": pid,
                    "club": "",
                    "detail": (
                        f"Returned to Liverpool FC Premier League squad ({pos}) from loan — auto-detected via FPL."
                        if is_loan_return
                        else f"Added to Liverpool FC squad ({pos}) — unconfirmed (signing, loan return, or academy promotion)."
                    ),
                    "direction": "in",
                    "auto_detected": True,
                }
            )
            seen_in_ids.add(pid)
            seen_in_keys |= p_keys
            added_any = True

    # 2. New ESPN roster players (deduped against active baseline keys AND seen_in_keys from FPL pass)
    if espn_live:
        for nk in sorted(cur_espn_norms):
            r = cur_espn_by_norm[nk]
            r_keys = _name_keys(r.get("name", ""))
            if not r_keys or (r_keys & base_active_keys) or (r_keys & seen_in_keys):
                continue
            shirt = r.get("shirt_number")
            shirt_txt = f" (#{shirt})" if shirt is not None else ""
            is_loan_return = bool(r_keys & loaned_base_keys)
            arrivals.append(
                {
                    "date": today,
                    "window": window_label,
                    "type": "Loan Return" if is_loan_return else "Added to squad",
                    "player": r["name"],
                    "club": "",
                    "detail": (
                        f"Returned to Liverpool FC roster{shirt_txt} from loan — auto-detected via ESPN."
                        if is_loan_return
                        else f"Added to Liverpool FC roster{shirt_txt} — unconfirmed (signing, loan return, or academy promotion)."
                    ),
                    "direction": "in",
                    "auto_detected": True,
                }
            )
            seen_in_keys |= r_keys
            added_any = True

    if added_any:
        write_json(arrivals_path, {"season": season_label, "updated_at": utc_now_iso(), "arrivals": arrivals})
        print(f"[06_fetch_news_and_moves] Auto-detected new squad addition(s); total auto additions = {len(arrivals)}")

    return arrivals


def _load_season_transfers(
    season_label: str,
    fpl_raw: dict[str, Any],
    espn_raw: dict[str, Any],
) -> list[dict[str, Any]]:
    """Load verified season transfers + auto-detected additions (`in`) + live FPL departures (`out`) separately."""
    slug = season_label.replace("-", "_")
    archive_path = ARCHIVE_DIR / f"lfc_transfers_{slug}.json"
    archive = read_json(archive_path, {}) or {}
    transfers: list[dict[str, Any]] = list(archive.get("transfers") or [])

    # Track IN and OUT moves independently so a summer signing who leaves on loan in January
    # (or a summer loan-out who returns in January) is never suppressed by their earlier move!
    known_in_keys: set[str] = set()
    known_out_keys: set[str] = set()
    for t in transfers:
        keys = _name_keys(t.get("player", ""))
        if t.get("direction") == "out":
            known_out_keys |= keys
        else:
            known_in_keys |= keys

    # 1. Merge auto-detected mid-season arrivals / loan returns (`in` only)
    auto_arrivals = _detect_auto_arrivals(season_label, fpl_raw, espn_raw, known_in_keys)
    for arr in auto_arrivals:
        ak = _name_keys(arr.get("player", ""))
        if ak and not (ak & known_in_keys):
            transfers.append(arr)
            known_in_keys |= ak

    # 2. Automatically ingest live departures / loans reported by FPL (`out` only, ID-deduped)
    seen_out_ids: set[int] = set()
    for p in fpl_raw.get("lfc_players") or []:
        news = (p.get("news") or "").strip()
        news_l = news.lower()
        if not news or not any(k in news_l for k in ("permanently", "on loan", "left the club", "has joined")):
            continue
        pid = int(p.get("id") or 0)
        if pid and pid in seen_out_ids:
            continue
        full_name = f"{p.get('first_name', '')} {p.get('second_name', '')}".strip()
        pk = _name_keys(full_name)
        if not pk or (pk & known_out_keys):
            continue
        news_added = (p.get("news_added") or utc_now_iso())[:10]
        is_loan = "loan" in news_l
        transfers.append(
            {
                "date": news_added,
                "window": "Live FPL",
                "type": "Loan Out" if is_loan else "Departure",
                "player": full_name,
                "fpl_id": pid or None,
                "club": "",
                "detail": news,
                "direction": "out",
            }
        )
        if pid:
            seen_out_ids.add(pid)
        known_out_keys |= pk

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
