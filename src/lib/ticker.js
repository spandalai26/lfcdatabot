/**
 * ticker.js — LATEST news & squad updates marquee (mirrors dodgersdata.bot ticker).
 */

import { escapeHtml } from './formatters.js';

export function renderTickerHtml(tickerData) {
  const items = tickerData?.items || [];
  if (!items.length) return '';

  const renderItem = (item) => {
    const badgeClass = item.kind === 'status' ? 'status' : item.kind === 'move' ? 'move' : 'news';
    const isExternal = item.url && item.url.startsWith('http');
    const targetAttrs = isExternal ? 'target="_blank" rel="noopener"' : '';
    const link = item.url
      ? `<a href="${escapeHtml(item.url)}" ${targetAttrs}>${escapeHtml(item.headline)}</a>`
      : `<span>${escapeHtml(item.headline)}</span>`;
    return `
      <span class="ticker-item">
        <span class="ticker-badge ${badgeClass}">${escapeHtml(item.badge || 'News')}</span>
        <span style="color:#8892a0;font-size:0.78rem;">${escapeHtml(item.source || '')}</span>
        ${link}
      </span>
    `;
  };

  // Duplicate track so CSS marquee loops seamlessly
  const content = items.map(renderItem).join('');
  return `
    <div class="ticker-bar" aria-label="Latest Liverpool FC news and squad updates">
      <div class="ticker-label">
        <svg width="11" height="13" viewBox="0 0 12 14" fill="currentColor" aria-hidden="true">
          <path d="M7.2 0L0 8.2h4.7L3.8 14 12 5.4H7.1L7.2 0z"/>
        </svg>
        Latest
      </div>
      <div class="ticker-viewport">
        <div class="ticker-track">${content}${content}</div>
      </div>
      <a class="ticker-more" href="#/moves" title="All squad moves and news">&rarr;</a>
    </div>
  `;
}
