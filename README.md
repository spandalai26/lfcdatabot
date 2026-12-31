# LFC Data Bot

**Live site:** [spandalai26.github.io/lfcdatabot](https://spandalai26.github.io/lfcdatabot/)

An automated Liverpool Football Club statistical dashboard and data pipeline inspired by [dodgersdata.bot](https://dodgersdata.bot/) ([stiles/dodgers](https://github.com/stiles/dodgers)).

Tracks Liverpool FC across the **Premier League**, **UEFA Champions League**, **Carabao Cup (EFL Cup)**, and **FA Cup** with live standings, match-by-match goal differential, complete per-match Opta expected goals (`xG` / `xA` / `xGI`), real 1995–2026 Premier League historical comparisons, xG-based real-fixture Monte Carlo projections, rolling player form sparklines, official shirt numbers, squad availability, and RSS news.

---

## Architecture

- **Frontend (`src/`):** Lightweight static web app built with **Vite 6 + Vanilla JS (ES Modules) + D3.js v7** across Home (`#/`), Matches (`#/matches` — next-match preview, absence impact, expected points, Top-4 race tracker, and model scorecard), Squad (`#/squad`), Moves (`#/moves`), and About (`#/about`), styled in Liverpool Red (`#C8102E`) and Shankly Teal (`#00B2A9`).
- **Data Pipeline (`scripts/`):** Numbered Python 3.12+ ETL scripts (`00_` through `99_publish_manifest.py`) writing static JSON datasets into `public/data/` indexed by `public/data/manifest.json` — **zero AWS S3, database, or heavy Python stack required** (only `requests`, `python-dotenv`, and stdlib).
- **Failure-Safe Publishing & Pre-Deploy Checks:** When an upstream feed (Football-Data.org, FPL, or RSS) fails or sources are transiently out of sync (`played + remaining != 38`), the pipeline **never publishes invented headlines, goal-estimated xG, or degraded random-opponent odds** — it preserves the last verified snapshot and marks it `stale: true` with `stale_since` banners in the UI. Before every GitHub Pages deploy, the workflow runs `scripts/verify_data.py` (data invariants) and `scripts/check_mobile_layout.mjs` (Playwright 390px mobile table-overflow check across every route).
- **Automation (`.github/workflows/fetch.yml`):** Automated GitHub Actions workflow that fetches fresh stats, commits updated JSON + `public/og-card.png` + immutable archives, builds `./dist`, and deploys to **GitHub Pages**.

### Data Sources

| Source | Cost / Auth | What It Powers |
|---|---|---|
| **Official FPL API** (`fantasy.premierleague.com/api/`) | Free & keyless | Live Premier League fixtures (`finished` + `finished_provisional`), `event/{gw}/live/` immutable per-match Opta `xG`/`xGA` across all 20 clubs and all players, Opta `xA`/`xGI`/saves/BPS, rolling player sparklines, and squad injury/transfer flags |
| **Football-Data.org v4** (`api.football-data.org/v4/`, Team ID `64`) | Free API token | Official Premier League (`PL`) & UEFA Champions League (`CL`) standings, full CL League Phase fixture list, and Liverpool matches |
| **ESPN Soccer API** (`site.api.espn.com`, Team ID `364`) | Free & keyless | Official squad shirt numbers plus Carabao Cup (`eng.league_cup`) & FA Cup (`eng.fa`) rounds, scores, shootout notes, and upcoming draws |
| **BBC Sport / The Guardian / ESPN RSS** | Free & keyless | `LATEST` homepage ticker marquee, live headlines, and word-boundary-filtered Transfer Window Watch |
| **Verified Archives (`data/archive/`)** | Committed | 31 real Premier League seasons (`1995-96`–`2025-26` from `football-data.co.uk`), immutable per-match `fpl_match_xg_2026_27.json` (xG, final scores & red cards), `match_notes_2026_27.json`, pre-kickoff `prediction_log_2026_27.json`, append-only `top4_history_2026_27.json`, background `model_scorecard_league_2026_27.json`, pre-matchday `home_snapshots_2026_27.json`, verified `lfc_transfers_2026_27.json`, and `lfc_squad_baseline_2026_27.json` |

---

## Refresh Schedule & Rate-Limit Budget

Defined in [.github/workflows/fetch.yml](.github/workflows/fetch.yml):

| Trigger | Timing (UTC) | Purpose |
|---|---|---|
| **Scheduled cron (Aug–May)** | `06:00 UTC` | Morning refresh & overnight news |
| **Scheduled cron (Aug–May)** | `14:30 UTC` | Early Premier League kickoffs |
| **Scheduled cron (Aug–May)** | `18:30 UTC` | Afternoon Premier League full-time |
| **Scheduled cron (Aug–May)** | `22:30 UTC` | Evening PL, Champions League, & Carabao/FA Cup full-time |
| **Manual (`workflow_dispatch`)** | On demand | Run anytime from **Actions → Fetch LFC Data & Deploy Site → Run workflow** |
| **Push to `main`** | On code changes | Rebuilds & redeploys automatically (ignores `public/data/**`, `public/og-card.png`, and `data/archive/**` bot commits) |

### Football-Data.org Throttling Compliance
- **Calls per run:** `5` requests (`PL` standings, `CL` standings, team profile, Liverpool matches, full `CL` League Phase schedule), paced `1.5s` apart — half of the **10 requests/minute** free-tier limit (`20` requests/day total).
- **Header-aware throttling:** `scripts/01_fetch_football_data.py` inspects `X-Requests-Available-Minute` and `X-RequestCounter-Reset` on every response (and handles HTTP `429`), sleeping until the counter resets whenever remaining quota drops to `≤ 1`.
- **No overlapping runs:** GitHub Actions `concurrency: cancel-in-progress: true` prevents parallel runs from stacking requests.
- **Season rollover:** Season start year is auto-detected from UTC date (`Aug–Dec` = current year, `Jan–Jul` = previous year) so `LFC_SEASON_YEAR` does **not** need to be set in GitHub Secrets.

---

## Quick Start (Local)

### 1. Install dependencies
```bash
npm install
pip install -r requirements.txt
```

### 2. Optional: Add your free Football-Data.org API key
Copy `.env.example` to `.env` and add a free token from [football-data.org/client/register](https://www.football-data.org/client/register):
```env
FOOTBALL_DATA_API_KEY=your_token_here
```

### 3. Run the Python data pipeline
```bash
# Live fetch (Football-Data.org + FPL + ESPN + RSS)
npm run data:update

# Offline build preserving cached/archived data
npm run data:seed

# Re-download/verify all 1995-96..2025-26 real Premier League CSVs
python scripts/00_seed_historical.py --fetch-all-historical

# Archive a newly completed season via Football-Data.org v4 (e.g., 2026 for 2026-27)
python scripts/00_seed_historical.py --fetch-season 2026
```

### 4. Start the local dev server
```bash
npm run dev
```
Open `http://localhost:5173` in your browser.

---

## Pipeline Scripts (`scripts/`)

- `00_seed_historical.py` — Publishes real match-by-match Premier League archive (`1995-96`–`2025-26` from `football-data.co.uk`) without timestamp churn
- `01_fetch_football_data.py` — Pulls `PL` & `CL` standings, Liverpool matches, and full `CL` League Phase schedule from Football-Data.org v4 with header-aware throttling
- `02_fetch_fpl_data.py` — Pulls `bootstrap-static`, `fixtures`, `event/{gw}/live/` (locking immutable per-match Opta xG/xGA into `data/archive/fpl_match_xg_<season>.json`), and top-14 player `element-summary` histories
- `02b_fetch_espn_cups_and_roster.py` — Pulls official squad shirt numbers plus Carabao Cup & FA Cup results and upcoming ties from ESPN
- `03_build_standings_and_matches.py` — Unifies PL/CL standings (chronological oldest → newest Form dots), domestic cups, archived per-match Opta xG (zero goal-estimated xG), schedule, and static stadium attendance benchmarks (`attendance.json`)
- `04_build_player_stats.py` — Builds attacking & defending heatmap tables, rolling `xGI` sparklines, and full active squad with shirt numbers (preserving last-good data on FPL outage)
- `05_generate_projection.py` — 3,000-trial seeded Poisson Monte Carlo using per-match Opta xG/xGA (70%) + goals (30%), continuous 14-match Empirical-Bayes shrinkage, and real remaining PL & CL fixtures; publishes all-20 club Top-4 odds and grouped next-match Top-4 stakes (with hard `played + remaining == 38` sync guard and outage preservation)
- `05b_update_prediction_log.py` — Logs pre-kickoff Poisson predictions for all Premier League matches in `data/archive/prediction_log_<season>.json` and publishes Liverpool's entries to `public/data/prediction_log.json`, locking immutably at kickoff and reopening postponed ties under the same `fixture_id`
- `05c_build_next_match_preview.py` — Builds `public/data/next_match_preview.json` (next fixture, bridge to next PL odds during cup weeks, top scorelines, both clubs' last-5 form & xGD, split Out vs. Doubtful absence impact, and Top-4 stakes)
- `05d_build_expected_points.py` — Builds `public/data/expected_points.json` (per-match & cumulative Poisson xPts, verdicts, and red-card/manual context notes)
- `05e_build_top4_race.py` — Maintains append-only daily `data/archive/top4_history_<season>.json` and builds `public/data/top4_race.json` (5%–95% rivals table, prior-gameweek change with ±2 pt noise threshold, and remaining rival dates)
- `05f_build_model_scorecard.py` — Grades locked pre-kickoff predictions via Brier score against a frozen 173-match league baseline into `public/data/model_scorecard.json` and background `data/archive/model_scorecard_league_<season>.json`
- `06_fetch_news_and_moves.py` — Pulls live RSS headlines (zero fabricated fallbacks), word-boundary transfer filtering, verified transfers, live FPL departures, and baseline-diffed `"Added to squad"` / `"Loan Return"` auto-detection
- `07_build_summary.py` — Generates hero dateline summary, `"What changed since the last league match"` from `data/archive/home_snapshots_<season>.json`, block-over-block 5-match xGD trend direction, and KPI card grids
- `08_generate_og_image.py` — Pure-stdlib generator rendering a live `1200×630` Open Graph preview card (`public/og-card.png`)
- `99_publish_manifest.py` — Publishes `public/data/manifest.json` with SHA-256 cache-busting hashes
- `verify_data.py` — Pre-deploy Python data integrity check across E1–E6 datasets (`npm run check:data`)
- `check_mobile_layout.mjs` — Headless Chromium Playwright check verifying zero table overflows at `390px` viewport across all routes (`npm run check:mobile`)
- `run_pipeline.py` — Orchestrator executing `00_` through `99_`
