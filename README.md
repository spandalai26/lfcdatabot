# LFC Data Bot

**Live site:** [spandalai26.github.io/lfcdatabot](https://spandalai26.github.io/lfcdatabot/)

An automated Liverpool Football Club statistical dashboard and data pipeline inspired by [dodgersdata.bot](https://dodgersdata.bot/) ([stiles/dodgers](https://github.com/stiles/dodgers)).

Tracks Liverpool FC across the **Premier League**, **UEFA Champions League**, **Carabao Cup (EFL Cup)**, and **FA Cup** with live standings, match-by-match goal differential, Opta-backed expected goals (`xG` / `xA` / `xGI`), Premier League era historical comparisons (`1995-96`–`2025-26`), Monte Carlo title & Top 4 projections, rolling player form sparklines, official shirt numbers, squad availability, and RSS news.

---

## Architecture

- **Frontend (`src/`):** Lightweight static web app built with **Vite + D3.js** rendering crisp inline SVGs, shaded heatmap tables, and an editorial light theme in Liverpool Red (`#C8102E`) and Shankly Teal (`#00B2A9`).
- **Data Pipeline (`scripts/`):** Numbered Python ETL scripts (`00_` through `99_publish_manifest.py`) writing static JSON datasets into `public/data/` indexed by `public/data/manifest.json` — **zero AWS S3 or external database required**.
- **Automation (`.github/workflows/fetch.yml`):** Automated GitHub Actions workflow that fetches fresh stats, commits updated JSON snapshots, builds `./dist`, and deploys to **GitHub Pages**.

### Data Sources

| Source | Cost / Auth | What It Powers |
|---|---|---|
| **Official FPL API** (`fantasy.premierleague.com/api/`) | Free & keyless | Live Premier League fixtures, standings & form backfill, Opta `xG`, `xA`, `xGI`, `xGC`, clean sheets, saves, BPS, match-by-match player form sparklines, and squad injury/availability flags |
| **Football-Data.org v4** (`api.football-data.org/v4/`, Team ID `64`) | Free API token | Official Premier League (`PL`) & UEFA Champions League (`CL`) standings, match results/fixtures, and squad metadata |
| **ESPN Soccer API** (`site.api.espn.com`, Team ID `364`) | Free & keyless | Official squad shirt numbers plus Carabao Cup (`eng.league_cup`) & FA Cup (`eng.fa`) rounds, scores, shootout notes, and upcoming draws |
| **BBC Sport / The Guardian / ESPN RSS** | Free & keyless | `LATEST` homepage ticker marquee and `/moves` news stream |
| **Historical Archive (`data/archive/`)** | Bundled | 31 Premier League seasons (`1995-96`–`2025-26`, including exact matchday-by-matchday 2025-26 archive) powering "Cumulative points: Then and now" and "Hot & cold stretches" comparisons |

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
| **Push to `main`** | On code changes | Rebuilds & redeploys automatically (ignores `public/data/**` bot commits) |

### Football-Data.org Throttling Compliance
- **Calls per run:** `4` requests (`5` max if Champions League form backfill runs), spaced `1.5s` apart — well within the **10 requests/minute** free-tier limit (`16` requests/day total).
- **Header-aware throttling:** `scripts/01_fetch_football_data.py` inspects `X-Requests-Available-Minute` and `X-RequestCounter-Reset` on every response (and handles HTTP `429`), automatically sleeping until the counter resets before making further requests.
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
*(Without a key, the pipeline still runs live against the keyless Official FPL API, ESPN Soccer API, and RSS feeds.)*

### 3. Run the Python data pipeline
```bash
# Live fetch (Football-Data.org + FPL + ESPN + RSS)
npm run data:update

# Deterministic offline build using cached/seed data
npm run data:seed

# Archive a completed season's exact 38-match PL trajectory (e.g., 2025 for 2025-26)
python scripts/00_seed_historical.py --fetch-season 2025
```

### 4. Start the local dev server
```bash
npm run dev
```
Open `http://localhost:5173` in your browser.

---

## Deploy to GitHub Pages

1. Push this repository to GitHub (`main` branch).
2. Under **Settings → Secrets and variables → Actions**, add a repository secret named `FOOTBALL_DATA_API_KEY` with your Football-Data.org token.
3. Under **Settings → Pages**, set **Source** to **GitHub Actions**.
4. Trigger **Actions → Fetch LFC Data & Deploy Site → Run workflow** (or wait for the next scheduled cron run).

---

## Pipeline Scripts (`scripts/`)

- `00_seed_historical.py` — Builds Premier League era (`1995-96`–`2025-26`) trajectories & supports `--fetch-season YYYY` exact archiving
- `01_fetch_football_data.py` — Pulls `PL` & `CL` standings, Liverpool matches, and squad from Football-Data.org v4 with header-aware throttling
- `02_fetch_fpl_data.py` — Pulls keyless `bootstrap-static`, `fixtures`, and per-player `element-summary` histories
- `02b_fetch_espn_cups_and_roster.py` — Pulls official squad shirt numbers plus Carabao Cup & FA Cup results and upcoming ties from ESPN
- `03_build_standings_and_matches.py` — Unifies PL/CL standings (with automatic match-result Form backfill), domestic cups, match logs, schedule, and attendance
- `04_build_player_stats.py` — Builds attacking & defending heatmap tables, rolling `xGI` sparklines, and full active squad with shirt numbers
- `05_generate_projection.py` — 3,000-trial Monte Carlo simulation for final points, Title %, Top 4 %, and CL Top 8 %
- `06_fetch_news_and_moves.py` — Pulls LFC RSS headlines + squad availability flags + club signings/contracts
- `07_build_summary.py` — Generates hero dateline summary, trend direction, and KPI card grids
- `99_publish_manifest.py` — Publishes `public/data/manifest.json` with SHA-256 cache-busting hashes
- `run_pipeline.py` — Orchestrator executing `00_` through `99_`
