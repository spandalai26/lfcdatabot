# LFC Data Bot

**Live site:** [spandalai26.github.io/lfcdatabot](https://spandalai26.github.io/lfcdatabot/)

An automated Liverpool Football Club statistical dashboard and data pipeline inspired by [dodgersdata.bot](https://dodgersdata.bot/) ([stiles/dodgers](https://github.com/stiles/dodgers)).

Tracks Liverpool FC across the **Premier League** and **UEFA Champions League** with live standings, match-by-match goal differential, Opta-backed expected goals (`xG` / `xA` / `xGI`), Premier League era historical comparisons (`1995-96`–present), Monte Carlo title & Top 4 projections, rolling player form sparklines, squad availability, and RSS news.

---

## Architecture

- **Frontend (`src/`):** Lightweight static web app built with **Vite + D3.js** rendering crisp inline SVGs, shaded heatmap tables, and an editorial light theme in Liverpool Red (`#C8102E`) and Shankly Teal (`#00B2A9`).
- **Data Pipeline (`scripts/`):** Numbered Python ETL scripts (`00_` through `99_publish_manifest.py`) writing static JSON datasets into `public/data/` indexed by `public/data/manifest.json` — **zero AWS S3 or external database required**.
- **Automation (`.github/workflows/fetch.yml`):** Runs 4× daily (August–May) via GitHub Actions to fetch fresh stats, commit updated JSON snapshots, build `./dist`, and deploy to **GitHub Pages**.

### Data Sources

| Source | Cost / Auth | What It Powers |
|---|---|---|
| **Official FPL API** (`fantasy.premierleague.com/api/`) | Free & keyless | Live Premier League fixtures, standings fallback, Opta `xG`, `xA`, `xGI`, `xGC`, clean sheets, saves, BPS, match-by-match player form sparklines, and squad injury/availability flags |
| **Football-Data.org v4** (`api.football-data.org/v4/`, Team ID `64`) | Free API token | Official Premier League (`PL`) & UEFA Champions League (`CL`) standings, match results/fixtures, and squad metadata |
| **BBC Sport / The Guardian / ESPN RSS** | Free & keyless | `LATEST` homepage ticker marquee and `/moves` news stream |
| **Historical Archive (`data/archive/lfc_pl_history.json`)** | Bundled | 30 Premier League seasons (`1995-96`–`2024-25`) powering "Cumulative points: Then and now" and "Hot & cold stretches" comparisons |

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
*(Without a key, the pipeline still runs live against the keyless Official FPL API + RSS feeds and falls back gracefully for Champions League data.)*

### 3. Run the Python data pipeline
```bash
# Live fetch (FPL + Football-Data.org + RSS)
npm run data:update

# Or deterministic offline seed build (no network needed)
npm run data:seed
```

### 4. Start the local dev server
```bash
npm run dev
```
Open `http://localhost:5173` in your browser.

---

## Deploy to GitHub Pages

1. Push this repository to GitHub (`main` branch).
2. In your GitHub repo go to **Settings → Secrets and variables → Actions** and add a repository secret named `FOOTBALL_DATA_API_KEY` with your Football-Data.org token.
3. Go to **Settings → Pages** and set **Source** to **GitHub Actions**.
4. Trigger **Actions → Fetch LFC Data & Deploy Site → Run workflow** (or wait for the scheduled cron run).

---

## Pipeline Scripts (`scripts/`)

- `00_seed_historical.py` — Generates Premier League era (`1995-96`–`2024-25`) trajectories & rolling 5-match form
- `01_fetch_football_data.py` — Pulls `PL` & `CL` standings, Liverpool matches, and squad from Football-Data.org v4
- `02_fetch_fpl_data.py` — Pulls keyless `bootstrap-static`, `fixtures`, and per-player `element-summary` histories
- `03_build_standings_and_matches.py` — Unifies PL/CL standings, cumulative match logs, schedule, and attendance
- `04_build_player_stats.py` — Builds attacking & defending heatmap tables, rolling `xGI` sparklines, and full squad
- `05_generate_projection.py` — 3,000-trial Monte Carlo simulation for final points, Title %, Top 4 %, and CL Top 8 %
- `06_fetch_news_and_moves.py` — Pulls LFC RSS headlines + squad availability flags + club signings/contracts
- `07_build_summary.py` — Generates hero dateline summary, trend direction, and KPI card grids
- `99_publish_manifest.py` — Publishes `public/data/manifest.json` with SHA-256 cache-busting hashes
- `run_pipeline.py` — Orchestrator executing `00_` through `99_`
