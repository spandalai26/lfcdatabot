/**
 * moves.js — /moves page: squad availability/injuries, verified 2026-27 transfers, and live LFC news.
 */

import { loadDataset } from '../lib/dataLoader.js';
import { escapeHtml, fmtShortDate } from '../lib/formatters.js';

export async function renderMoves(root) {
  const data = await loadDataset('transfers');
  const availability = data.availability || [];
  const transfers = data.transfers || [];
  const transferNews = data.transfer_news || [];
  const news = data.news || [];
  const season = data.season || '2026-27';

  const ins = transfers.filter((t) => t.direction === 'in');
  const outs = transfers.filter((t) => t.direction === 'out');

  const renderMoveCard = (t) => {
    const isOut = t.direction === 'out';
    const pillClass = isOut ? 'pill-slate' : t.direction === 'contract' ? 'pill-teal' : 'pill-green';
    const cardClass = isOut ? 'out' : t.direction === 'contract' ? 'contract' : '';
    return `
      <div class="move-card ${cardClass}">
        <div class="move-meta">
          <span class="pill ${pillClass}">${escapeHtml(t.type)}</span>
          ${t.window ? `<span>${escapeHtml(t.window)}</span>` : ''}
          <span>${fmtShortDate(t.date)}</span>
          ${t.club ? `<span>&middot; ${isOut ? 'To' : 'From'} <strong>${escapeHtml(t.club)}</strong></span>` : ''}
        </div>
        <div class="move-title">${escapeHtml(t.player)}</div>
        <div class="move-desc">${escapeHtml(t.detail)}</div>
      </div>
    `;
  };

  root.innerHTML = `
    <section class="dashboard-section first-section">
      <div class="section-header">
        <h1>Liverpool FC Moves, Squad Fitness &amp; Latest News</h1>
        <p>${escapeHtml(season)} verified signings, departures &amp; loans (with live FPL updates), squad availability flags, and automated LFC RSS headlines.</p>
      </div>

      <div class="two-col">
        <div>
          <div class="subsection-title" style="margin-top:0;">${escapeHtml(season)} Signings &amp; Loans In (${ins.length})</div>
          <div class="move-list">
            ${ins.length ? ins.map(renderMoveCard).join('') : '<div class="info-box">No incoming moves recorded for this season yet.</div>'}
          </div>

          <div class="subsection-title">${escapeHtml(season)} Departures &amp; Loans Out (${outs.length})</div>
          <div class="move-list">
            ${outs.length ? outs.map(renderMoveCard).join('') : '<div class="info-box">No outgoing moves recorded for this season yet.</div>'}
          </div>

          <div class="subsection-title">Squad availability &amp; fitness</div>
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
        </div>

        <div>
          ${
            transferNews.length
              ? `
            <div class="subsection-title" style="margin-top:0;">Transfer window watch (live RSS)</div>
            <div class="move-list" style="margin-bottom:24px;">
              ${transferNews
                .map(
                  (n) => `
                <div class="move-card contract">
                  <div class="move-meta">
                    <span class="ticker-badge move">Transfer RSS</span>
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
          `
              : ''
          }

          <div class="subsection-title" style="${transferNews.length ? '' : 'margin-top:0;'}">Latest Liverpool FC headlines</div>
          ${
            data.rss_stale
              ? `<div class="info-box" style="margin:0 0 12px;padding:10px 14px;border-left:3px solid #d99b00;background:#fef9e7;font-size:0.84rem;color:#78350f;"><strong>News feed stale${data.rss_stale_since ? ` since ${escapeHtml(data.rss_stale_since.replace('T', ' ').replace('Z', ' UTC'))}` : ''}</strong> — RSS sources were unreachable on the latest refresh.</div>`
              : ''
          }
          <div class="move-list">
            ${
              news.length
                ? news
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
                    .join('')
                : '<div class="info-box">No live RSS headlines available right now.</div>'
            }
          </div>
        </div>
      </div>
    </section>
  `;
}
