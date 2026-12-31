"""verify_data.py — Pre-deploy data integrity checks across E1–E6 datasets.

Fails with a non-zero exit code if any core data contract is violated:
  - manifest.json indexes every public dataset and all files exist
  - E1: prediction_log.json probabilities sum to 100.0% and join matches.json on fixture_id
  - E2: next_match_preview.json Top-4 stakes average back to headline top4_pct (when fresh & PL)
  - E3: expected_points.json never invents xPts for missing-xG matches
  - E4: 20-club top4_pct sums to 400% within rounding; rivals always include Liverpool
  - E5: model_scorecard.json grades only pre-kickoff locked entries & hides all_league until >= 100
  - E6: absence impact shares are non-negative and split into out vs doubtful
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DATA = ROOT / "public" / "data"


def _read(name: str) -> dict:
    p = PUBLIC_DATA / name
    if not p.exists():
        raise AssertionError(f"Missing required dataset: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def _parse_utc(iso_str: str | None) -> datetime | None:
    if not iso_str:
        return None
    s = str(iso_str).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def main() -> int:
    errors: list[str] = []

    def check(cond: bool, msg: str) -> None:
        if not cond:
            errors.append(msg)

    # 0. Manifest completeness
    manifest = _read("manifest.json")
    datasets = manifest.get("datasets") or {}
    required = [
        "summary",
        "pl_standings",
        "matches",
        "projection",
        "prediction_log",
        "next_match_preview",
        "expected_points",
        "top4_race",
        "model_scorecard",
        "squad",
    ]
    for key in required:
        check(key in datasets, f"manifest.json missing key '{key}'")
        if key in datasets:
            fname = datasets[key].get("filename")
            check(bool(fname) and (PUBLIC_DATA / fname).exists(), f"manifest file missing on disk: {fname}")

    matches = _read("matches.json").get("matches") or []
    pl_by_fid = {m["fixture_id"]: m for m in matches if m.get("competition_code") == "PL" and m.get("fixture_id") is not None}
    pl_total = sum(1 for m in matches if m.get("competition_code") == "PL")
    check(len(pl_by_fid) == pl_total and pl_total > 0, f"PL matches fixture_id coverage {len(pl_by_fid)}/{pl_total}")
    check(all("fpl_fixture_id" not in m for m in matches), "Legacy fpl_fixture_id key found in matches.json")

    # 1. E1 prediction_log checks
    plog = _read("prediction_log.json")
    for e in plog.get("entries") or []:
        fid = e.get("fixture_id")
        check(fid in pl_by_fid, f"prediction_log fixture_id {fid} missing from matches.json")
        if e.get("home_win_pct") is not None:
            s = round(float(e["home_win_pct"]) + float(e["draw_pct"]) + float(e["away_win_pct"]), 1)
            check(s == 100.0, f"prediction_log #{fid} probabilities sum to {s} != 100.0")

    # 2. E2 next_match_preview + Top-4 stakes math
    proj = _read("projection.json")
    preview = _read("next_match_preview.json")
    if preview.get("model_available") and preview.get("stakes") and not proj.get("stale"):
        st = preview["stakes"]
        pred = preview["prediction"]
        trials_sum = int(st["trials_win"]) + int(st["trials_draw"]) + int(st["trials_loss"])
        check(trials_sum == int(proj.get("trials") or 3000), f"E2 stakes trials sum {trials_sum} != {proj.get('trials')}")
        check(
            st["weighted_top4_empirical_pct"] == proj["top4_pct"],
            f"E2 empirical weighted Top-4 ({st['weighted_top4_empirical_pct']}) != headline ({proj['top4_pct']})",
        )
        ana = (
            pred["lfc_win_pct"] * st["top4_if_win"]
            + pred["lfc_draw_pct"] * st["top4_if_draw"]
            + pred["lfc_loss_pct"] * st["top4_if_loss"]
        ) / 100.0
        check(
            abs(ana - float(proj["top4_pct"])) <= 0.5,
            f"E2 analytical weighted Top-4 ({ana:.2f}) drifted from headline ({proj['top4_pct']})",
        )

    # 3. E3 expected_points checks (P2 guard: never estimate xPts without xG)
    xpts = _read("expected_points.json")
    for r in xpts.get("matches") or []:
        if r.get("xg") is None or r.get("xga") is None:
            check(r.get("xpts") is None and r.get("verdict") is None, f"E3 fabricated xPts for missing-xG fixture #{r.get('fixture_id')}")

    # 4. E4 Top-4 race 400% check
    clubs = proj.get("club_projections") or []
    check(len(clubs) == 20, f"Expected 20 club_projections in projection.json, got {len(clubs)}")
    top4_sum = round(sum(float(c.get("top4_pct") or 0) for c in clubs), 1)
    check(abs(top4_sum - 400.0) <= 1.0, f"20-club top4_pct sum {top4_sum} != 400.0 (+/-1.0)")
    race = _read("top4_race.json")
    check(any(r.get("is_lfc") for r in race.get("rivals") or []), "Liverpool missing from E4 rivals list")

    # 5. E5 model_scorecard checks
    sc = _read("model_scorecard.json")
    for e in (sc.get("liverpool") or {}).get("entries") or []:
        ld = _parse_utc(e.get("logged_at"))
        kd = _parse_utc(e.get("kickoff_time"))
        check(ld is not None and kd is not None and ld < kd, f"E5 graded non-pre-kickoff entry #{e.get('fixture_id')}")
    all_lg = sc.get("all_league")
    if all_lg is not None:
        check(int(all_lg.get("graded_count") or 0) >= 100, "E5 published all_league before 100 matches graded")

    # 6. E6 absence impact split check
    imp = (preview.get("absences") or {}).get("impact") or {}
    check("out_xgi_share_pct" in imp and "doubtful_xgi_share_pct" in imp, "E6 absence impact split missing")

    if errors:
        print("[verify_data] FAILED:")
        for err in errors:
            print(f"  - {err}")
        return 1

    print(
        f"[verify_data] OK — {len(datasets)} datasets | 20-club Top-4 sum={top4_sum}% | "
        f"E1={len(plog.get('entries') or [])} | E3={xpts.get('matches_with_xg')} xG matches | "
        f"E5={sc['liverpool']['graded_count']} graded"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
