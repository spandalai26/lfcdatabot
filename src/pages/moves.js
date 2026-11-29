/**
 * moves.js — /moves page: squad availability/injuries, transfers & contracts, and latest RSS headlines.
 */

import { loadDataset } from '../lib/dataLoader.js';
import { escapeHtml, fmtShortDate } from '../lib/formatters.js';

export async function renderMoves(root) {
  const data = await loadDataset('transfers');
  const availability = data.availability || [];
  const transfers = data.transfers || [];
  const news = data.news || [];

  root.innerHTML = `
    <section class="dashboard-section first-section">
      <div class="section-header">
        <h1>Liverpool FC Moves, Squad Fitness &amp; Latest News</h1>
        <p>Availability flags from the Official FPL feed, key transfers and contracts, and automated LFC headlines.</p>
      </div>

      <div class="two-col">
        <div>
          <div class="subsection-title" style="margin-top:0;">Squad availability &amp; fitness</div>
          <div class="move-list">
            ${
              availability.length
                ? availability
                    .map(
                      (a) => `
                  <div class="move-card status">
                    <div class="move-meta">
                      <span class="status-pill status-d">${escapeHtml(a.status || 'Update')}</span>
                      <span>${escapeHtml(a.position || '')}</span>
                    </div>
                    <div class="move-title">${escapeHtml(a.player)}</div>
                    <div class="move-desc">${escapeHtml(a.headline)}</div>
                  </div>
                `
                    )
                    .join('')
                : '<div class="info-box">No active injury or suspension flags reported.</div>'
            }
          </div>

          <div class="subsection-title">Club signings &amp; contracts</div>
          <div class="move-list">
            ${transfers
              .map(
                (t) => `
              <div class="move-card ${t.direction === 'contract' ? 'contract' : ''}">
                <div class="move-meta">
                  <span class="pill ${t.direction === 'contract' ? 'pill-teal' : 'pill-red'}">${escapeHtml(t.type)}</span>
                  <span>${fmtShortDate(t.date)}</span>
                </div>
                <div class="move-title">${escapeHtml(t.player)}</div>
                <div class="move-desc">${escapeHtml(t.detail)}</div>
              </div>
            `
              )
              .join('')}
          </div>
        </div>

        <div>
          <div class="subsection-title" style="margin-top:0;">Latest Liverpool FC headlines</div>
          <div class="move-list">
            ${news
              .map(
                (n) => `
              <div class="move-card">
                <div class="move-meta">
                  <span class="ticker-badge news">${escapeHtml(n.source || 'RSS')}</span>
                  <span>${escapeHtml(n.display_date || '')}</span>
                </div>
                <div class="move-title">
                  <a href="${escapeHtml(n.url)}" target="_blank" rel="noopener">${escapeHtml(n.headline)} &nearr;</a>
                </div>
              </div>
            `
              )
              .join('')}
          </div>
        </div>
      </div>
    </section>
  `;
}
