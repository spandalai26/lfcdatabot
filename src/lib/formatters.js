/**
 * formatters.js — Formatting, heatmap shading, tooltip, and badge helpers.
 */

export function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function fmtNum(n, decimals = 0) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return '—';
  return Number(n).toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function fmtSigned(n, decimals = 0) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return '—';
  const num = Number(n);
  const prefix = num > 0 ? '+' : '';
  return `${prefix}${fmtNum(num, decimals)}`;
}

export function fmtOrdinal(n) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return '—';
  const num = Number(n);
  const mod100 = num % 100;
  if (mod100 >= 11 && mod100 <= 13) return `${num}th`;
  const suffix = { 1: 'st', 2: 'nd', 3: 'rd' }[num % 10] || 'th';
  return `${num}${suffix}`;
}

export function fmtShortDate(iso) {
  if (!iso) return 'TBD';
  const d = new Date(`${iso.slice(0, 10)}T12:00:00Z`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
}

export function fmtLocalKickoff(utcIso) {
  if (!utcIso) return 'Kickoff TBD';
  const d = new Date(utcIso);
  if (Number.isNaN(d.getTime())) return utcIso;
  try {
    const datePart = d.toLocaleDateString(undefined, {
      weekday: 'short',
      month: 'short',
      day: 'numeric',
    });
    const timePart = d.toLocaleTimeString(undefined, {
      hour: 'numeric',
      minute: '2-digit',
      timeZoneName: 'short',
    });
    return `${datePart} · ${timePart}`;
  } catch {
    return utcIso.replace('T', ' ').replace('Z', ' UTC');
  }
}

export function renderFormDots(formStr = '') {
  return `<span class="form-dots">${formStr
    .split('')
    .filter((c) => ['W', 'D', 'L'].includes(c))
    .map((c) => `<span class="fdot fdot-${c}" title="${c === 'W' ? 'Win' : c === 'D' ? 'Draw' : 'Loss'}">${c}</span>`)
    .join('')}</span>`;
}

/**
 * Compute subtle editorial heatmap background color for table cells.
 * Higher values receive richer Liverpool Red or Shankly Teal tint.
 */
export function heatStyle(value, min, max, palette = 'red', invert = false) {
  if (value === null || value === undefined || max <= min) return '';
  let ratio = (Number(value) - min) / (max - min);
  ratio = Math.max(0, Math.min(1, ratio));
  if (invert) ratio = 1 - ratio;
  const alpha = (0.04 + ratio * 0.24).toFixed(3);
  if (palette === 'teal') {
    return `background: rgba(0, 178, 169, ${alpha});`;
  }
  return `background: rgba(200, 16, 46, ${alpha});`;
}

export function showTooltip(event, title, lines = []) {
  const el = document.getElementById('chart-tooltip');
  if (!el) return;
  el.innerHTML = `<div class="tt-title">${escapeHtml(title)}</div>${lines
    .map((l) => `<div class="tt-sub">${escapeHtml(l)}</div>`)
    .join('')}`;
  el.hidden = false;
  const pad = 14;
  const x = Math.min(window.innerWidth - 255, event.clientX + pad);
  const y = Math.max(12, event.clientY - 12);
  el.style.left = `${x}px`;
  el.style.top = `${y}px`;
}

export function hideTooltip() {
  const el = document.getElementById('chart-tooltip');
  if (el) el.hidden = true;
}
