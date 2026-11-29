/**
 * about.js — /about page: architecture, refresh schedule, and data sources.
 */

import { loadManifest } from '../lib/dataLoader.js';
import { escapeHtml } from '../lib/formatters.js';

export async function renderAbout(root) {
  const manifest = await loadManifest();

  root.innerHTML = `
    <section class="dashboard-section first-section">
      <div class="section-header">
        <h1>About LFC Data Bot</h1>
        <p>An open-source, automated statistical dashboard tracking Liverpool Football Club across the Premier League, UEFA Champions League, Carabao Cup, and FA Cup.</p>
      </div>

      <div class="info-box">
        <strong>Architecture inspired by <a href="https://dodgersdata.bot/" target="_blank" rel="noopener">Dodgers Data Bot</a></strong>:
        Numbered Python ETL scripts (<code>scripts/00_</code> through <code>99_publish_manifest.py</code>) fetch live match, standings, xG,
        domestic cup, and news feeds on a GitHub Actions schedule, publish versioned static JSON datasets into <code>public/data/</code>, and deploy a fast
        Vite + D3.js static site to GitHub Pages with zero external database or AWS S3 required.
      </div>

      <div class="two-col">
        <div class="info-box">
          <div class="subsection-title" style="margin-top:0;">Current pipeline status &amp; refresh schedule</div>
          <p style="margin:6px 0;"><strong>Season:</strong> ${escapeHtml(manifest.season || '—')}</p>
          <p style="margin:6px 0;"><strong>Phase:</strong> ${escapeHtml(manifest.phase?.label || '—')}</p>
          <p style="margin:6px 0;"><strong>Premier League source:</strong> ${escapeHtml(manifest.sources?.premier_league || '—')}</p>
          <p style="margin:6px 0;"><strong>Champions League source:</strong> ${escapeHtml(manifest.sources?.champions_league || '—')}</p>
          <p style="margin:6px 0;"><strong>Last generated:</strong> ${escapeHtml(manifest.generated_at || '—')}</p>
          <p style="margin:8px 0 0;"><strong>Automated schedule:</strong> 4&times; daily (Aug&ndash;May) at <code>06:00</code>, <code>14:30</code>, <code>18:30</code>, and <code>22:30 UTC</code> via GitHub Actions (plus manual on-demand runs). Uses 4&ndash;5 Football-Data.org requests per run with automatic <code>X-Requests-Available-Minute</code> / <code>X-RequestCounter-Reset</code> throttling compliance.</p>
        </div>

        <div class="info-box">
          <div class="subsection-title" style="margin-top:0;">Data sources &amp; API setup</div>
          <ul style="margin:8px 0 0;padding-left:18px;">
            <li><strong>Official FPL API (keyless):</strong> Live Premier League fixtures, standings, Opta xG/xA/xGI, player match histories, and squad injury flags.</li>
            <li><strong>Football-Data.org v4:</strong> Official Premier League (<code>PL</code>) &amp; Champions League (<code>CL</code>) tables, matches, and squad metadata. Add your free token as <code>FOOTBALL_DATA_API_KEY</code> in <code>.env</code> or GitHub Secrets.</li>
            <li><strong>ESPN Soccer API (keyless):</strong> Official squad shirt numbers plus Carabao Cup (EFL Cup) and FA Cup rounds &amp; results.</li>
            <li><strong>RSS Feeds:</strong> BBC Sport, The Guardian, and ESPN FC Liverpool headlines.</li>
          </ul>
        </div>
      </div>
    </section>
  `;
}
