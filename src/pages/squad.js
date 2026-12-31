/**
 * squad.js — /squad page: full Liverpool FC squad with position filters, search, and stats.
 */

import { loadDataset } from '../lib/dataLoader.js';
import { escapeHtml, fmtNum } from '../lib/formatters.js';

export async function renderSquad(root) {
  const squadData = await loadDataset('squad');
  const players = squadData.players || [];

  let activePos = 'ALL';
  let query = '';
  let sortKey = 'minutes';
  let sortDir = -1;

  root.innerHTML = `
    <section class="dashboard-section first-section">
      <div class="section-header">
        <h1>Liverpool FC Squad (${escapeHtml(squadData.season || '')})</h1>
        <p>First-team squad statistics, Opta-backed expected goals/assists, and live availability status. Source: ${escapeHtml(squadData.source || '')}.</p>
      </div>
      ${
        squadData.stale
          ? `<div class="info-box" style="margin:0 0 14px;padding:10px 14px;border-left:3px solid #d99b00;background:#fef9e7;font-size:0.84rem;color:#78350f;"><strong>Stale data${squadData.stale_since ? ` since ${escapeHtml(squadData.stale_since.replace('T', ' ').replace('Z', ' UTC'))}` : ''}</strong> — FPL player feed unavailable; showing last verified squad snapshot.</div>`
          : ''
      }

      <div class="filter-bar">
        <div class="tab-bar" id="pos-filters">
          ${['ALL', 'GKP', 'DEF', 'MID', 'FWD']
            .map((pos) => `<button class="tab-btn ${pos === 'ALL' ? 'active' : ''}" data-pos="${pos}">${pos === 'ALL' ? 'All Players' : pos}</button>`)
            .join('')}
        </div>
        <input type="search" id="squad-search" class="search-input" placeholder="Filter by player name…" aria-label="Filter players" />
      </div>

      <div class="table-wrap">
        <table class="data-table" id="squad-table">
          <thead>
            <tr>
              <th data-sort="shirt_number" style="cursor:pointer;">#</th>
              <th>Player</th>
              <th class="hide-sm">Pos</th>
              <th class="hide-sm">Status</th>
              <th class="num" data-sort="minutes" style="cursor:pointer;">Min ▾</th>
              <th class="num" data-sort="goals" style="cursor:pointer;">G</th>
              <th class="num" data-sort="assists" style="cursor:pointer;">A</th>
              <th class="num" data-sort="xg" style="cursor:pointer;">xG</th>
              <th class="num hide-sm" data-sort="xa" style="cursor:pointer;">xA</th>
              <th class="num hide-sm" data-sort="xgi_per_90" style="cursor:pointer;">xGI/90</th>
              <th class="num hide-sm" data-sort="clean_sheets" style="cursor:pointer;">CS</th>
              <th class="num hide-sm" data-sort="bps" style="cursor:pointer;">BPS</th>
            </tr>
          </thead>
          <tbody id="squad-tbody"></tbody>
        </table>
      </div>
    </section>
  `;

  const tbody = root.querySelector('#squad-tbody');

  const draw = () => {
    const filtered = players
      .filter((p) => (activePos === 'ALL' ? true : p.position === activePos))
      .filter((p) => !query || p.name.toLowerCase().includes(query) || p.web_name.toLowerCase().includes(query))
      .sort((a, b) => {
        if (sortKey === 'shirt_number') {
          const av = a.shirt_number ?? 999;
          const bv = b.shirt_number ?? 999;
          return (av - bv) * sortDir;
        }
        const av = Number(a[sortKey] || 0);
        const bv = Number(b[sortKey] || 0);
        return (av - bv) * sortDir;
      });

    tbody.innerHTML = filtered.length
      ? filtered
          .map(
            (p) => `
          <tr>
            <td>${p.shirt_number != null ? `<span class="shirt-num" style="margin-right:0;">${p.shirt_number}</span>` : '<span style="color:#cbd5e1;">—</span>'}</td>
            <td class="xpts-opp-cell">
              <strong>${escapeHtml(p.name)}</strong>
              <div class="show-sm-block scorecard-subline">
                ${escapeHtml(p.position)} · <span class="status-pill status-${escapeHtml(p.status || 'a')}" style="font-size:0.66rem;padding:1px 6px;">${escapeHtml(p.status_label || 'Available')}</span>
              </div>
              ${p.news ? `<div style="font-size:0.74rem;color:#92600a;white-space:normal;">${escapeHtml(p.news)}</div>` : ''}
            </td>
            <td class="hide-sm"><span class="venue-tag">${escapeHtml(p.position)}</span></td>
            <td class="hide-sm"><span class="status-pill status-${escapeHtml(p.status || 'a')}">${escapeHtml(p.status_label || 'Available')}</span></td>
            <td class="num">${fmtNum(p.minutes)}</td>
            <td class="num"><strong>${p.goals}</strong></td>
            <td class="num">${p.assists}</td>
            <td class="num">${fmtNum(p.xg, 2)}</td>
            <td class="num hide-sm">${fmtNum(p.xa, 2)}</td>
            <td class="num hide-sm">${fmtNum(p.xgi_per_90, 2)}</td>
            <td class="num hide-sm">${p.clean_sheets}</td>
            <td class="num hide-sm">${p.bps}</td>
          </tr>
        `
          )
          .join('')
      : '<tr><td colspan="12" style="text-align:center;color:#64748b;padding:24px;">No players match your filter.</td></tr>';
  };

  draw();

  root.querySelectorAll('#pos-filters button').forEach((btn) => {
    btn.addEventListener('click', () => {
      activePos = btn.dataset.pos;
      root.querySelectorAll('#pos-filters button').forEach((b) => b.classList.toggle('active', b === btn));
      draw();
    });
  });

  root.querySelector('#squad-search').addEventListener('input', (e) => {
    query = e.target.value.trim().toLowerCase();
    draw();
  });

  root.querySelectorAll('th[data-sort]').forEach((th) => {
    th.addEventListener('click', () => {
      const key = th.dataset.sort;
      if (sortKey === key) sortDir *= -1;
      else {
        sortKey = key;
        sortDir = -1;
      }
      draw();
    });
  });
}
