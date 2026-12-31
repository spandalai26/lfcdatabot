/**
 * main.js — Client hash router, mobile nav toggle, and footer metadata hydration.
 */

import './styles/main.css';
import { loadDataset } from './lib/dataLoader.js';
import { escapeHtml } from './lib/formatters.js';
import { renderAbout } from './pages/about.js';
import { renderDashboard } from './pages/dashboard.js';
import { renderMatches } from './pages/matches.js';
import { renderMoves } from './pages/moves.js';
import { renderSquad } from './pages/squad.js';

const ROUTES = {
  '': { key: 'home', render: renderDashboard, title: 'LFC Data Bot — Liverpool FC Stats, Standings & Analytics' },
  '/': { key: 'home', render: renderDashboard, title: 'LFC Data Bot — Liverpool FC Stats, Standings & Analytics' },
  '/matches': { key: 'matches', render: renderMatches, title: 'Matches — LFC Data Bot' },
  '/squad': { key: 'squad', render: renderSquad, title: 'Squad — LFC Data Bot' },
  '/moves': { key: 'moves', render: renderMoves, title: 'Moves & News — LFC Data Bot' },
  '/about': { key: 'about', render: renderAbout, title: 'About — LFC Data Bot' },
};

function setupMobileNav() {
  const toggle = document.getElementById('nav-toggle');
  const nav = document.getElementById('site-nav');
  if (!toggle || !nav) return;

  toggle.addEventListener('click', () => {
    const isOpen = nav.classList.toggle('open');
    toggle.setAttribute('aria-expanded', String(isOpen));
  });

  nav.querySelectorAll('a').forEach((link) => {
    link.addEventListener('click', () => {
      nav.classList.remove('open');
      toggle.setAttribute('aria-expanded', 'false');
    });
  });
}

async function hydrateFooter() {
  try {
    const summary = await loadDataset('summary');
    const el = document.getElementById('footer-meta');
    if (el && summary.updated_display) {
      el.innerHTML = `
        <div>Updated: ${escapeHtml(summary.updated_display)}</div>
        <div>Sources: Football-Data.org v4, Official FPL API (Opta xG), BBC / Guardian / ESPN RSS</div>
      `;
    }
  } catch {
    // Keep default static footer text
  }
}

async function renderRoute() {
  const app = document.getElementById('app');
  const rawHash = window.location.hash.replace(/^#/, '') || '/';
  const [pathPart, queryPart] = rawHash.split('?');
  const route = ROUTES[pathPart] || ROUTES['/'];
  const params = new URLSearchParams(queryPart || '');
  const targetSection = params.get('section');

  document.title = route.title;
  document.querySelectorAll('[data-nav]').forEach((a) => {
    a.classList.toggle('active', a.dataset.nav === route.key);
  });

  app.innerHTML = `
    <div class="loading-state">
      <div class="spinner" aria-hidden="true"></div>
      <p>Loading Liverpool FC data…</p>
    </div>
  `;

  try {
    await route.render(app);
    const sectionEl = targetSection ? document.getElementById(targetSection) : null;
    if (sectionEl) {
      sectionEl.scrollIntoView({ behavior: 'instant', block: 'start' });
    } else {
      window.scrollTo({ top: 0, behavior: 'instant' });
    }
  } catch (err) {
    console.error(err);
    app.innerHTML = `
      <div class="info-box" style="margin-top:24px;">
        <strong>Unable to load dataset.</strong>
        <p style="margin:6px 0 0;">Run <code>python scripts/run_pipeline.py</code> to generate <code>public/data/*.json</code>, then reload.</p>
        <p style="margin:6px 0 0;color:#64748b;font-size:0.84rem;">${escapeHtml(err.message)}</p>
      </div>
    `;
  }
}

setupMobileNav();
hydrateFooter();
window.addEventListener('hashchange', renderRoute);
renderRoute();
