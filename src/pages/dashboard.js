/**
 * dashboard.js — Main Liverpool FC editorial dashboard (inspired by dodgersdata.bot).
 */

import { renderCumulativeLine } from '../charts/cumulativeLine.js';
import { renderGoalDiffBar } from '../charts/goalDiffBar.js';
import { renderWdlBar } from '../charts/matchPreviewCharts.js';
import { renderPlayerSparklines } from '../charts/playerSparklines.js';
import { renderPositionChart } from '../charts/positionChart.js';
import { renderPointsHistogram, renderTitleOddsChart } from '../charts/projectionChart.js';
import { renderRollingForm } from '../charts/rollingForm.js';
import { renderXgComparison } from '../charts/xgComparison.js';
import { loadAllDatasets } from '../lib/dataLoader.js';
import {
  escapeHtml,
  fmtLocalKickoff,
  fmtNum,
  fmtShortDate,
  fmtSigned,
  heatStyle,
  renderFormDots,
} from '../lib/formatters.js';
import { renderTickerHtml } from '../lib/ticker.js';

function renderKpiGrid(cards) {
  return `
    <div class="kpi-grid">
      ${(cards || [])
        .map(
          (c) => `
        <div class="kpi-card tone-${escapeHtml(c.tone || 'primary')}">
          <div class="kpi-label">${escapeHtml(c.label)}</div>
          <div class="kpi-value">${escapeHtml(c.value)}</div>
          <div class="kpi-sub">${escapeHtml(c.sub || '')}</div>
        </div>
      `
        )
        .join('')}
    </div>
  `;
}

function renderTrendIcon(trend, basis = '') {
  const isUp = trend !== 'down';
  const path = isUp
    ? 'M3 17l6-6 4 4 8-8M15 7h6v6'
    : 'M3 7l6 6 4-4 8 8M15 17h6v-6';
  const label = basis || (isUp ? 'Positive 5-match xGD trend' : 'Negative 5-match xGD trend');
  return `
    <div class="hero-trend-icon ${isUp ? 'up' : 'down'}" title="${escapeHtml(label)}" aria-label="${escapeHtml(label)}">
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="${path}" />
      </svg>
    </div>
  `;
}

function formatLeadHtml(summary) {
  const raw = summary.lead_text || '';
  const match = raw.match(/^(LIVERPOOL \([^)]+\) — )(.*)$/);
  if (!match) return escapeHtml(raw);
  const [, dateline, rest] = match;
  let body = escapeHtml(rest);
  // Highlight Liverpool record & points inline (just like dodgersdata.bot)
  body = body.replace(
    new RegExp(`(${escapeHtml(summary.position_ordinal)})`),
    '<span class="highlight-stat">$1</span>'
  );
  body = body.replace(
    new RegExp(`(${escapeHtml(String(summary.points))} points)`),
    '<span class="highlight-stat">$1</span>'
  );
  body = body.replace(
    new RegExp(`(${escapeHtml(summary.record_str)})`),
    '<span class="highlight-stat">$1</span>'
  );
  return `<span class="dateline">${escapeHtml(dateline)}</span>${body}`;
}

function renderHeroSummary(summary) {
  const wc = summary.what_changed;
  if (!wc?.has_comparison) {
    return `<p class="hero-lead">${formatLeadHtml(summary)}</p>`;
  }

  const dateline = summary.dateline_date ? `LIVERPOOL (${summary.dateline_date}) — ` : '';
  const standingLine = `
    <p class="hero-standing-line">
      <span class="dateline">${escapeHtml(dateline)}</span><span class="highlight-stat">${escapeHtml(summary.position_ordinal)}</span>,
      <span class="highlight-stat">${escapeHtml(String(summary.points))} points</span>
      (<span class="highlight-stat">${escapeHtml(summary.record_str)}</span>).
    </p>
  `;

  if (wc.quiet_week || !(wc.items || []).length) {
    return `
      ${standingLine}
      <div class="hero-changes">
        <p class="hero-changes-quiet">
          ${escapeHtml(wc.summary_text || 'Little has changed since the last league match.')}
        </p>
      </div>
    `;
  }

  return `
    ${standingLine}
    <div class="hero-changes">
      <div class="hero-changes-eyebrow">What changed since the last league match</div>
      <ul class="hero-changes-list">
        ${wc.items
          .map(
            (item) => `
          <li class="hero-change-item dir-${escapeHtml(item.direction || 'neutral')}">
            <span class="change-dot" aria-hidden="true"></span>
            <span>${escapeHtml(item.text)}</span>
          </li>
        `
          )
          .join('')}
      </ul>
    </div>
  `;
}
function renderStaleBanner(isStale, staleSince, reason = '') {
  if (!isStale) return '';
  const sinceTxt = staleSince ? ` since ${escapeHtml(staleSince.replace('T', ' ').replace('Z', ' UTC'))}` : '';
  const detailTxt = reason ? ` — ${escapeHtml(reason)}` : ' — showing last verified snapshot';
  return `<div class="info-box" style="margin:0 0 12px;padding:10px 14px;border-left:3px solid #d99b00;background:#fef9e7;font-size:0.84rem;color:#78350f;"><strong>Stale data${sinceTxt}</strong>${detailTxt}.</div>`;
}

function renderStandingsTable(rows, isCl = false, meta = {}) {
  return `
    ${renderStaleBanner(meta.stale, meta.stale_since)}
    <div class="table-wrap">
      <table class="data-table standings-table">
        <thead>
          <tr>
            <th>#</th>
            <th>Club</th>
            <th class="num">P</th>
            <th class="num hide-sm">W</th>
            <th class="num hide-sm">D</th>
            <th class="num hide-sm">L</th>
            <th class="num hide-sm">GF</th>
            <th class="num hide-sm">GA</th>
            <th class="num">GD</th>
            <th class="num">Pts</th>
            <th>Form</th>
          </tr>
        </thead>
        <tbody>
          ${(rows || [])
            .map(
              (r) => `
            <tr class="${r.is_lfc ? 'is-lfc' : ''}">
              <td><span class="zone-dot zone-${escapeHtml(r.zone || 'mid')}"></span>${r.position}</td>
              <td class="club-cell">${escapeHtml(r.team)}</td>
              <td class="num">${r.played}</td>
              <td class="num hide-sm">${r.won}</td>
              <td class="num hide-sm">${r.drawn}</td>
              <td class="num hide-sm">${r.lost}</td>
              <td class="num hide-sm">${r.gf}</td>
              <td class="num hide-sm">${r.ga}</td>
              <td class="num">${fmtSigned(r.gd)}</td>
              <td class="num"><strong>${r.points}</strong></td>
              <td>${renderFormDots(r.form)}</td>
            </tr>
          `
            )
            .join('')}
        </tbody>
      </table>
    </div>
    <p class="chart-note">
      ${
        isCl
          ? 'Teal = Top 8 (automatic R16). Amber = Playoffs (9th–24th). Form reads oldest &rarr; newest (left to right).'
          : 'Teal = UCL Top 4. Amber = 5th. Slate = Relegation (18th–20th). Form reads oldest &rarr; newest (left to right).'
      }
    </p>
  `;
}

function renderDomesticCupsPanel(cupsData) {
  const cups = [cupsData?.carabao_cup, cupsData?.fa_cup].filter(Boolean);
  if (!cups.length) {
    return '<div class="info-box">No domestic cup data loaded yet.</div>';
  }

  return `
    <div class="two-col">
      ${cups
        .map((cup) => {
          const matches = cup.matches || [];
          return `
          <div>
            <div class="info-box" style="margin-bottom:12px;">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:6px;">
                <span class="subsection-title" style="margin:0;">${escapeHtml(cup.name)}</span>
                <span class="comp-tag comp-${escapeHtml(cup.code)}">${escapeHtml(cup.code)}</span>
              </div>
              <div style="font-size:0.86rem;color:#374151;margin-bottom:4px;">
                <strong>Status:</strong> ${escapeHtml(cup.status)}
              </div>
              <div style="font-size:0.82rem;color:#64748b;">
                Record: <strong>${cup.won}W-${cup.drawn}D-${cup.lost}L</strong> · Goals: <strong>${cup.gf}-${cup.ga}</strong>
              </div>
            </div>
            ${
              matches.length
                ? `
              <div class="table-wrap">
                <table class="data-table">
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th class="hide-sm">Round</th>
                      <th>Opponent</th>
                      <th class="hide-sm">Venue</th>
                      <th class="num">Result</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${matches
                      .map(
                        (m) => `
                      <tr>
                        <td>${fmtShortDate(m.date)}</td>
                        <td class="hide-sm" style="color:#5b6472;">${escapeHtml(m.round || '—')}</td>
                        <td class="xpts-opp-cell">
                          <strong>${escapeHtml(m.opponent)}</strong>
                          <div class="show-sm-block scorecard-subline">${escapeHtml(m.round || 'Cup')} · ${escapeHtml(m.venue)}</div>
                          ${m.note ? `<div style="font-size:0.73rem;color:#00857e;">${escapeHtml(m.note)}</div>` : ''}
                        </td>
                        <td class="hide-sm"><span class="venue-tag venue-${escapeHtml(m.home_away)}">${escapeHtml(m.venue)}</span></td>
                        <td class="num">
                          ${
                            m.status === 'FINISHED'
                              ? `<span class="fdot fdot-${escapeHtml(m.result)}" style="margin-right:6px;">${escapeHtml(m.result)}</span><strong>${m.gf}-${m.ga}</strong>`
                              : '<span class="pill pill-gray">Upcoming</span>'
                          }
                        </td>
                      </tr>
                    `
                      )
                      .join('')}
                  </tbody>
                </table>
              </div>
            `
                : `<p class="chart-note">No ${escapeHtml(cup.name)} fixtures scheduled yet for this season.</p>`
            }
          </div>
        `;
        })
        .join('')}
    </div>
    <p class="chart-note">Source: ${escapeHtml(cupsData?.source || 'ESPN Soccer API')}. Shootout victories are credited as W with penalty notes.</p>
  `;
}

function renderAttackingTables(players) {
  if (!players?.length) return '';
  const maxG = Math.max(...players.map((p) => p.goals), 1);
  const maxA = Math.max(...players.map((p) => p.assists), 1);
  const maxXg = Math.max(...players.map((p) => p.xg), 1);
  const maxXa = Math.max(...players.map((p) => p.xa), 1);
  const maxG90 = Math.max(...players.map((p) => p.g_per_90), 0.1);
  const maxXgi90 = Math.max(...players.map((p) => p.xgi_per_90), 0.1);

  const table1 = `
    <div>
      <div class="subsection-title" style="margin-top:0;">Goals, assists and expected totals</div>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Player</th>
              <th>Pos</th>
              <th class="num">G</th>
              <th class="num">A</th>
              <th class="num">xG</th>
              <th class="num">xA</th>
            </tr>
          </thead>
          <tbody>
            ${players
              .map(
                (p) => `
              <tr>
                <td>${p.shirt_number != null ? `<span class="shirt-num">${p.shirt_number}</span>` : ''}<strong>${escapeHtml(p.web_name)}</strong></td>
                <td style="color:#64748b;">${escapeHtml(p.position)}</td>
                <td class="num hm-cell" style="${heatStyle(p.goals, 0, maxG, 'red')}">${p.goals}</td>
                <td class="num hm-cell" style="${heatStyle(p.assists, 0, maxA, 'teal')}">${p.assists}</td>
                <td class="num hm-cell" style="${heatStyle(p.xg, 0, maxXg, 'red')}">${fmtNum(p.xg, 2)}</td>
                <td class="num hm-cell" style="${heatStyle(p.xa, 0, maxXa, 'teal')}">${fmtNum(p.xa, 2)}</td>
              </tr>
            `
              )
              .join('')}
          </tbody>
        </table>
      </div>
    </div>
  `;

  const table2 = `
    <div>
      <div class="subsection-title" style="margin-top:0;">Per-90 output and finishing over xG</div>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Player</th>
              <th class="num">Min</th>
              <th class="num">G/90</th>
              <th class="num">xGI/90</th>
              <th class="num">G&minus;xG</th>
            </tr>
          </thead>
          <tbody>
            ${players
              .map(
                (p) => `
              <tr>
                <td><strong>${escapeHtml(p.web_name)}</strong></td>
                <td class="num">${fmtNum(p.minutes)}</td>
                <td class="num hm-cell" style="${heatStyle(p.g_per_90, 0, maxG90, 'red')}">${fmtNum(p.g_per_90, 2)}</td>
                <td class="num hm-cell" style="${heatStyle(p.xgi_per_90, 0, maxXgi90, 'red')}">${fmtNum(p.xgi_per_90, 2)}</td>
                <td class="num" style="color:${p.xg_diff >= 0 ? '#00857e' : '#475569'};font-weight:600;">${fmtSigned(p.xg_diff, 2)}</td>
              </tr>
            `
              )
              .join('')}
          </tbody>
        </table>
      </div>
    </div>
  `;

  return `<div class="two-col">${table1}${table2}</div>`;
}

function renderDefendingTables(players) {
  if (!players?.length) return '';
  const maxCs = Math.max(...players.map((p) => p.clean_sheets), 1);
  const maxSaves = Math.max(...players.map((p) => p.saves), 1);
  const maxBps = Math.max(...players.map((p) => p.bps), 1);
  const maxBonus = Math.max(...players.map((p) => p.bonus), 1);

  const table1 = `
    <div>
      <div class="subsection-title" style="margin-top:0;">Clean sheets, xGC and saves</div>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Player</th>
              <th>Pos</th>
              <th class="num">Min</th>
              <th class="num">CS</th>
              <th class="num">xGC</th>
              <th class="num">Saves</th>
            </tr>
          </thead>
          <tbody>
            ${players
              .map(
                (p) => `
              <tr>
                <td>${p.shirt_number != null ? `<span class="shirt-num">${p.shirt_number}</span>` : ''}<strong>${escapeHtml(p.web_name)}</strong></td>
                <td style="color:#64748b;">${escapeHtml(p.position)}</td>
                <td class="num">${fmtNum(p.minutes)}</td>
                <td class="num hm-cell" style="${heatStyle(p.clean_sheets, 0, maxCs, 'teal')}">${p.clean_sheets}</td>
                <td class="num">${fmtNum(p.xgc, 1)}</td>
                <td class="num hm-cell" style="${p.saves > 0 ? heatStyle(p.saves, 0, maxSaves, 'red') : ''}">${p.saves || '—'}</td>
              </tr>
            `
              )
              .join('')}
          </tbody>
        </table>
      </div>
    </div>
  `;

  const table2 = `
    <div>
      <div class="subsection-title" style="margin-top:0;">Bonus points, BPS and discipline</div>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Player</th>
              <th class="num">xGC/90</th>
              <th class="num">Bonus</th>
              <th class="num">BPS</th>
              <th class="num">YC</th>
            </tr>
          </thead>
          <tbody>
            ${players
              .map(
                (p) => `
              <tr>
                <td><strong>${escapeHtml(p.web_name)}</strong></td>
                <td class="num">${fmtNum(p.xgc_per_90, 2)}</td>
                <td class="num hm-cell" style="${heatStyle(p.bonus, 0, maxBonus, 'teal')}">${p.bonus}</td>
                <td class="num hm-cell" style="${heatStyle(p.bps, 0, maxBps, 'red')}">${p.bps}</td>
                <td class="num">${p.yellow_cards}</td>
              </tr>
            `
              )
              .join('')}
          </tbody>
        </table>
      </div>
    </div>
  `;

  return `<div class="two-col">${table1}${table2}</div>`;
}

function renderScheduleTables(schedule) {
  const last10 = schedule?.last_10 || [];
  const next10 = schedule?.next_10 || [];

  const lastHtml = `
    <div>
      <div class="subsection-title" style="margin-top:0;">Last 10 matches</div>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Date</th>
              <th>Comp</th>
              <th>Opponent</th>
              <th>Venue</th>
              <th class="num">Result</th>
            </tr>
          </thead>
          <tbody>
            ${last10
              .map(
                (m) => `
              <tr>
                <td>${fmtShortDate(m.date)}</td>
                <td><span class="comp-tag comp-${escapeHtml(m.competition_code)}">${escapeHtml(m.competition_code)}</span></td>
                <td><strong>${escapeHtml(m.opponent)}</strong></td>
                <td><span class="venue-tag venue-${escapeHtml(m.home_away)}">${escapeHtml(m.venue)}</span></td>
                <td class="num">
                  <span class="fdot fdot-${escapeHtml(m.result)}" style="margin-right:6px;">${escapeHtml(m.result)}</span>
                  <strong>${m.gf}-${m.ga}</strong>
                </td>
              </tr>
            `
              )
              .join('')}
          </tbody>
        </table>
      </div>
    </div>
  `;

  const nextHtml = `
    <div>
      <div class="subsection-title" style="margin-top:0;">Next 10 fixtures</div>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Date</th>
              <th>Comp</th>
              <th>Opponent</th>
              <th>Venue</th>
              <th class="num">FDR</th>
            </tr>
          </thead>
          <tbody>
            ${next10
              .map(
                (m) => `
              <tr>
                <td>${fmtShortDate(m.date)}</td>
                <td><span class="comp-tag comp-${escapeHtml(m.competition_code)}">${escapeHtml(m.competition_code)}</span></td>
                <td><strong>${escapeHtml(m.opponent)}</strong></td>
                <td><span class="venue-tag venue-${escapeHtml(m.home_away)}">${escapeHtml(m.venue)}</span></td>
                <td class="num">
                  <span class="pill ${m.difficulty >= 4 ? 'pill-red' : m.difficulty === 3 ? 'pill-gray' : 'pill-teal'}">${m.difficulty || 3}/5</span>
                </td>
              </tr>
            `
              )
              .join('')}
          </tbody>
        </table>
      </div>
    </div>
  `;

  return `<div class="two-col">${lastHtml}${nextHtml}</div>`;
}

function renderAttendanceTable(attData) {
  const clubs = attData?.clubs || [];
  if (!clubs.length) return '';
  const maxAtt = Math.max(...clubs.map((c) => c.avg_attendance), 1);

  return `
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th>#</th>
            <th>Club</th>
            <th class="hide-sm">Stadium</th>
            <th class="num">Avg. Fans</th>
            <th class="num hide-sm">Capacity</th>
            <th class="num">% Full</th>
          </tr>
        </thead>
        <tbody>
          ${clubs
            .map((c) => {
              const pct = ((c.avg_attendance / maxAtt) * 100).toFixed(1);
              return `
              <tr class="${c.is_lfc ? 'is-lfc' : ''}">
                <td>${c.rank}</td>
                <td class="xpts-opp-cell">
                  <div>${escapeHtml(c.team)}</div>
                  <div class="show-sm-block scorecard-subline">${escapeHtml(c.stadium)}</div>
                </td>
                <td class="hide-sm" style="color:#5b6472;">${escapeHtml(c.stadium)}</td>
                <td class="num bar-cell">
                  <div class="bar-flex">
                    <div class="bar-track hide-sm"><div class="bar-fill" style="width:${pct}%;"></div></div>
                    <span class="bar-val"><strong>${fmtNum(c.avg_attendance)}</strong></span>
                  </div>
                </td>
                <td class="num hide-sm">${fmtNum(c.capacity)}</td>
                <td class="num">${fmtNum(c.fill_pct, 1)}%</td>
              </tr>
            `;
            })
            .join('')}
        </tbody>
      </table>
    </div>
    <p class="chart-note">${escapeHtml(attData.note || '')}</p>
  `;
}

function renderNextMatchTeaser(preview) {
  if (!preview?.has_next_match || !preview.fixture) return '';
  const fx = preview.fixture;
  const pred = preview.prediction;
  const nextPl = preview.next_pl_fixture;
  const venuePrefix = fx.lfc_venue === 'H' ? 'vs' : '@';
  const venueDetail = fx.stadium || fx.venue;
  const kickoffLocal = fmtLocalKickoff(fx.kickoff_time);

  const nextPlStrip =
    !preview.is_pl && nextPl && pred
      ? `
        <div class="teaser-next-pl-strip">
          <span class="comp-tag comp-PL">PL</span>
          <span>Next league match: <strong>Liverpool ${nextPl.lfc_venue === 'H' ? 'vs' : '@'} ${escapeHtml(nextPl.opponent)}</strong> (${escapeHtml(fmtLocalKickoff(nextPl.kickoff_time))})</span>
          <span class="teaser-next-pl-odds">Liverpool win <strong>${pred.lfc_win_pct.toFixed(1)}%</strong></span>
        </div>
      `
      : '';

  return `
    <section class="home-teaser-card" aria-label="Next match preview">
      <div class="teaser-top">
        <div class="teaser-meta">
          <span class="teaser-eyebrow">Next match</span>
          <span class="comp-tag comp-${escapeHtml(fx.competition_code)}">${escapeHtml(fx.competition_code)}</span>
          <span class="venue-tag venue-${escapeHtml(fx.lfc_venue)}">${escapeHtml(venueDetail)}</span>
        </div>
        <a href="#/matches" class="teaser-link">Full match preview &rarr;</a>
      </div>
      <div class="teaser-body">
        <div class="teaser-match-info">
          <div class="teaser-opponent">Liverpool ${venuePrefix} ${escapeHtml(fx.opponent)}</div>
          <div class="teaser-kickoff">${escapeHtml(kickoffLocal)}</div>
        </div>
        <div class="teaser-visual">
          ${
            preview.is_pl && pred
              ? '<div class="chart-svg-wrap" id="home-teaser-wdl"></div>'
              : `<div class="teaser-nonpl-note">${escapeHtml(preview.model_note || 'Model covers Premier League matches only.')}</div>${nextPlStrip}`
          }
        </div>
      </div>
    </section>
  `;
}

function renderTop4Teaser(raceData) {
  const cur = raceData?.current;
  if (!cur || cur.lfc_top4_pct == null) return '';

  let deltaHtml = '';
  if (cur.change_status === 'model_updated') {
    deltaHtml = `<span class="top4-delta-pill is-steady">Model updated</span>`;
  } else if (cur.change_status === 'up') {
    deltaHtml = `<span class="top4-delta-pill is-up">&#9650; ${escapeHtml(cur.change_label)}</span>`;
  } else if (cur.change_status === 'down') {
    deltaHtml = `<span class="top4-delta-pill is-down">&#9660; ${escapeHtml(cur.change_label)}</span>`;
  } else if (cur.change_status === 'steady') {
    deltaHtml = `<span class="top4-delta-pill is-steady">Steady · ${escapeHtml(cur.change_label)}</span>`;
  } else {
    deltaHtml = `<span class="top4-delta-pill is-steady">${escapeHtml(cur.change_label || 'Tracking started')}</span>`;
  }

  return `
    <section class="top4-teaser-strip" aria-label="Top-4 race summary">
      <div class="top4-teaser-left">
        <span class="teaser-eyebrow">Top-4 race</span>
        <span class="top4-teaser-val">${fmtNum(cur.lfc_top4_pct, 1)}%</span>
        <span class="top4-teaser-sub">Top-4 finish odds</span>
        ${deltaHtml}
      </div>
      <a href="#/matches?section=sec-top4" class="teaser-link">Top-4 race tracker &rarr;</a>
    </section>
  `;
}

export async function renderDashboard(root) {
  const data = await loadAllDatasets([
    'summary',
    'pl_standings',
    'cl_standings',
    'domestic_cups',
    'matches',
    'historical_seasons',
    'player_attacking',
    'player_defending',
    'player_form_xgi',
    'schedule',
    'attendance',
    'projection',
    'next_match_preview',
    'top4_race',
    'news_ticker',
  ]);

  const {
    summary,
    pl_standings: plData,
    cl_standings: clData,
    domestic_cups: cupsData,
    matches: matchesData,
    historical_seasons: histData,
    player_attacking: atkData,
    player_defending: defData,
    player_form_xgi: xgiFormData,
    schedule,
    attendance,
    projection,
    next_match_preview: previewData,
    top4_race: top4RaceData,
    news_ticker: tickerData,
  } = data;

  const seasonsDesc = [...(histData.seasons || [])].reverse();
  const defaultCompare = histData.default_compare_season || '2024-25';
  const seasonOptions = seasonsDesc
    .map(
      (s) =>
        `<option value="${escapeHtml(s.season)}" ${s.season === defaultCompare ? 'selected' : ''}>${escapeHtml(s.season)} (${s.points} pts${s.champion ? ' ★' : ''})</option>`
    )
    .join('');

  const lastM = summary.last_match;
  const nextM = summary.next_match;

  root.innerHTML = `
    <section class="hero">
      ${renderTrendIcon(summary.trend, summary.trend_basis)}
      <h1>${escapeHtml(summary.headline)}</h1>
      ${renderHeroSummary(summary)}
      <div class="hero-match-strip">
        ${
          lastM
            ? `<span class="strip-chip">Last (${escapeHtml(lastM.competition_code)}): <strong>${escapeHtml(lastM.result)} ${lastM.gf}-${lastM.ga} ${lastM.home_away === 'H' ? 'vs' : '@'} ${escapeHtml(lastM.opponent)}</strong></span>`
            : ''
        }
        ${
          nextM
            ? `<span class="strip-chip">Next (${escapeHtml(nextM.competition_code)}): <strong>${nextM.home_away === 'H' ? 'vs' : '@'} ${escapeHtml(nextM.opponent)}</strong> · ${fmtShortDate(nextM.date)}</span>`
            : ''
        }
        ${
          summary.rolling_5_xgd !== undefined
            ? `<span class="strip-chip" title="${escapeHtml(summary.trend_basis || '')}">5-match xGD: <strong style="color:${summary.trend === 'up' ? '#15803d' : '#b91c1c'};">${fmtSigned(summary.rolling_5_xgd, 2)}${summary.rolling_5_xgd_delta != null ? ` (${summary.rolling_5_xgd_delta >= 0 ? '▲' : '▼'} ${fmtSigned(summary.rolling_5_xgd_delta, 2)} vs prior 5)` : ''}</strong></span>`
            : ''
        }
      </div>
    </section>

    ${renderTickerHtml(tickerData)}

    ${renderNextMatchTeaser(previewData)}
    ${renderTop4Teaser(top4RaceData)}

    <nav class="section-jump-nav" aria-label="Jump to dashboard section">
      <button class="jump-btn" data-jump="sec-performance">Performance</button>
      <button class="jump-btn" data-jump="sec-standings">Tables</button>
      <button class="jump-btn" data-jump="sec-odds">Odds</button>
      <button class="jump-btn" data-jump="sec-attacking">xG</button>
      <button class="jump-btn" data-jump="sec-players">Players</button>
      <button class="jump-btn" data-jump="sec-defending">Defending</button>
      <button class="jump-btn" data-jump="sec-schedule">Schedule</button>
      <button class="jump-btn" data-jump="sec-stadiums">Stadiums</button>
    </nav>

    <!-- 1. Season Performance & Standings -->
    <section class="dashboard-section first-section" id="sec-performance">
      <div class="section-header">
        <h2>${escapeHtml(summary.season)} Premier League performance and standings</h2>
        <p>Key totals, pace comparisons against Liverpool's ${escapeHtml(defaultCompare)} campaign, and Premier League ranks.</p>
      </div>
      ${renderKpiGrid(summary.performance_kpis)}

      <div class="chart-block">
        <div class="chart-title">Results and goal differential</div>
        <p class="chart-subtitle">
          Per-match Premier League goal margin: <span class="pill pill-green">Wins</span> above zero,
          <span class="pill pill-draw">Draws</span> on the axis, and <span class="pill pill-loss">Losses</span> below zero. Hover any match for xG details.
        </p>
        <div class="chart-svg-wrap" id="chart-gd"></div>
      </div>

      <div class="chart-block">
        <div class="chart-header-row">
          <div>
            <div class="chart-title">Cumulative points: Then and now</div>
            <p class="chart-subtitle">
              Comparing <span class="pill pill-red">${escapeHtml(summary.season)}</span> against
              <span class="pill pill-teal" id="cum-compare-pill">${escapeHtml(defaultCompare)}</span> and every Premier League season since 1995-96.
            </p>
          </div>
          <label class="chart-control">
            Compare season
            <select class="chart-select" id="select-cum-season">${seasonOptions}</select>
          </label>
        </div>
        <div class="chart-svg-wrap" id="chart-cum-points"></div>
      </div>

      <div class="chart-block">
        <div class="chart-title">League position progression</div>
        <p class="chart-subtitle">Matchday-by-matchday Premier League table standing relative to the Champions League Top 4 zone.</p>
        <div class="chart-svg-wrap" id="chart-position"></div>
      </div>

      <div class="chart-block">
        <div class="chart-header-row">
          <div>
            <div class="chart-title">Hot and cold stretches: 5-match rolling form</div>
            <p class="chart-subtitle">
              Rolling 5-match points per game: <span class="pill pill-red">Title-pace surges</span> vs.
              <span class="pill pill-slate">Cold stretches</span> across the 38-match campaign.
            </p>
          </div>
          <label class="chart-control">
            Compare with another season
            <select class="chart-select" id="select-form-season">${seasonOptions}</select>
          </label>
        </div>
        <div class="chart-svg-wrap" id="chart-rolling-form"></div>
        <div class="form-callouts" id="form-callouts"></div>
      </div>

      <div class="chart-block" id="sec-standings" style="scroll-margin-top:112px;">
        <div class="chart-header-row">
          <div>
            <div class="chart-title">Competitions: Premier League, Champions League &amp; Domestic Cups</div>
            <p class="chart-subtitle">Switch between Premier League standings, UEFA Champions League table, and Carabao Cup / FA Cup runs.</p>
          </div>
          <div class="tab-bar" role="tablist">
            <button class="tab-btn active" data-standings-tab="pl" role="tab" aria-selected="true">Premier League</button>
            <button class="tab-btn" data-standings-tab="cl" role="tab" aria-selected="false">Champions League</button>
            <button class="tab-btn" data-standings-tab="cups" role="tab" aria-selected="false">Carabao &amp; FA Cup</button>
          </div>
        </div>
        <div id="standings-panel-pl">${renderStandingsTable(plData.standings, false, plData)}</div>
        <div id="standings-panel-cl" hidden>${renderStandingsTable(clData.standings, true, clData)}</div>
        <div id="standings-panel-cups" hidden>${renderDomesticCupsPanel(cupsData)}</div>
      </div>
    </section>

    <!-- 2. Season Projection & Title Odds -->
    <section class="dashboard-section" id="sec-odds">
      <div class="section-header">
        <h2>Season projections and title odds</h2>
        <p>
          Poisson Monte Carlo simulation (${fmtNum(projection.trials)} seeded trials) using
          ${projection.model_meta?.uses_xg ? 'per-match Opta xG/xGA (70%) + goals (30%)' : 'goals'}, continuous Empirical-Bayes shrinkage (${projection.model_meta?.prior_games || 14}-match prior),
          and ${projection.model_meta?.uses_real_fixtures ? `the actual remaining ${projection.remaining_pl_matches} Premier League fixtures` : `remaining ${projection.remaining_pl_matches} Premier League matches`}.
          <a href="./data/projection.json" target="_blank" rel="noopener">Download JSON &rarr;</a>
        </p>
      </div>
      ${renderStaleBanner(projection.stale, projection.stale_since, projection.stale_reason)}
      <div class="form-callouts" style="margin-top:0;margin-bottom:20px;">
        <div class="form-callout">
          <div class="form-callout-label">Premier League Title Odds</div>
          <div class="form-callout-val">${projection.title_pct}%</div>
        </div>
        <div class="form-callout teal">
          <div class="form-callout-label">Top 4 (UCL Qualification)</div>
          <div class="form-callout-val">${projection.top4_pct}%</div>
        </div>
        <div class="form-callout slate">
          <div class="form-callout-label">${projection.cl_simulated ? `CL League Phase Top 8 (${projection.remaining_cl_matches} left)` : 'Premier League Top 5'}</div>
          <div class="form-callout-val">${projection.cl_simulated && projection.cl_top8_pct !== null ? `${projection.cl_top8_pct}%` : `${projection.top5_ucl_pct}%`}</div>
        </div>
      </div>
      <div class="two-col">
        <div>
          <div class="subsection-title" style="margin-top:0;">Projected final points distribution</div>
          <div class="chart-svg-wrap" id="chart-proj-hist"></div>
        </div>
        <div>
          <div class="subsection-title" style="margin-top:0;">Premier League title probability</div>
          <div class="chart-svg-wrap" id="chart-proj-odds"></div>
        </div>
      </div>
    </section>

    <!-- 3. Team Attacking & Expected Goals -->
    <section class="dashboard-section" id="sec-attacking">
      <div class="section-header">
        <h2>Team attacking and expected goals (xG)</h2>
        <p>Comparing Liverpool's actual goal output and defensive resilience against Opta-backed expected goals trajectories.</p>
      </div>
      ${renderKpiGrid(summary.attacking_kpis)}
      <div class="two-col">
        <div>
          <div class="subsection-title" style="margin-top:0;">Cumulative goals vs. xG</div>
          <p class="chart-subtitle">Solid <span class="pill pill-red">Actual goals</span> vs. dashed expected goals.</p>
          <div class="chart-svg-wrap" id="chart-xg-for"></div>
        </div>
        <div>
          <div class="subsection-title" style="margin-top:0;">Cumulative conceded vs. xGA</div>
          <p class="chart-subtitle">Solid <span class="pill pill-teal">Goals conceded</span> vs. dashed expected goals against.</p>
          <div class="chart-svg-wrap" id="chart-xg-against"></div>
        </div>
      </div>
    </section>

    <!-- 4. Player Attacking & Rolling Form -->
    <section class="dashboard-section" id="sec-players">
      <div class="section-header">
        <h2>Player attacking leaders and recent form</h2>
        <p>Top 10 Liverpool outfield attackers by goal involvement, plus rolling match-by-match expected goal involvement (xGI).</p>
      </div>
      ${renderStaleBanner(atkData.stale, atkData.stale_since, 'FPL Opta player stats unavailable — showing last verified snapshot')}
      ${renderAttackingTables(atkData.players)}

      <div class="chart-block">
        <div class="chart-title">Recent form: Rolling expected goal involvement (xGI)</div>
        <p class="chart-subtitle">
          Rolling 3-match xGI trend per regular contributor. Dashed line shows Premier League starter benchmark (${xgiFormData.benchmark_xgi} xGI).
          <span class="pill pill-red">▲ Rising</span> vs. <span class="pill pill-slate">▼ Cooling</span>.
        </p>
        ${renderStaleBanner(xgiFormData.stale, xgiFormData.stale_since, 'FPL rolling form feed unavailable')}
        <div id="chart-sparklines"></div>
      </div>
    </section>

    <!-- 5. Team Defending & Goalkeepers -->
    <section class="dashboard-section" id="sec-defending">
      <div class="section-header">
        <h2>Defending, goalkeepers and European form</h2>
        <p>Defensive solidity, clean sheet volume, goalkeeper saves, and bonus-point system (BPS) impact.</p>
      </div>
      ${renderKpiGrid(summary.defending_kpis)}
      ${renderStaleBanner(defData.stale, defData.stale_since, 'FPL Opta player stats unavailable — showing last verified snapshot')}
      ${renderDefendingTables(defData.players)}
    </section>

    <!-- 6. Schedule -->
    <section class="dashboard-section" id="sec-schedule">
      <div class="section-header">
        <h2>Schedule and upcoming fixtures</h2>
        <p>Most recent results and upcoming fixtures across <span class="comp-tag comp-PL">PL</span> <span class="comp-tag comp-CL">CL</span> <span class="comp-tag comp-EFL">EFL</span> <span class="comp-tag comp-FAC">FAC</span> with difficulty rating (FDR).</p>
      </div>
      ${renderScheduleTables(schedule)}
    </section>

    <!-- 7. Fan Support -->
    <section class="dashboard-section" id="sec-stadiums">
      <div class="section-header">
        <h2>Fan support: Premier League stadium benchmarks</h2>
        <p>
          <span class="pill pill-gray">Static reference · ${escapeHtml(attendance.benchmark_season || '2024-25 / 2025-26')}</span>
          Historical average league attendance and stadium capacity across Premier League grounds with Anfield highlighted (not live matchday turnstile counts).
        </p>
      </div>
      ${renderAttendanceTable(attendance)}
    </section>
  `;

  // Render D3 SVG charts
  if (previewData?.is_pl && previewData.prediction) {
    renderWdlBar(root.querySelector('#home-teaser-wdl'), previewData.prediction, previewData.fixture, {
      compact: true,
    });
  }
  const allMatches = matchesData.matches || [];
  renderGoalDiffBar(root.querySelector('#chart-gd'), allMatches);
  renderPositionChart(root.querySelector('#chart-position'), allMatches);
  renderPointsHistogram(root.querySelector('#chart-proj-hist'), projection);
  renderTitleOddsChart(root.querySelector('#chart-proj-odds'), projection);
  renderXgComparison(root.querySelector('#chart-xg-for'), {
    plMatches: allMatches,
    actualKey: 'cum_gf',
    expectedKey: 'cum_xg',
    actualLabel: 'Goals scored',
    expectedLabel: 'Expected goals (xG)',
    primaryColor: '#c8102e',
  });
  renderXgComparison(root.querySelector('#chart-xg-against'), {
    plMatches: allMatches,
    actualKey: 'cum_ga',
    expectedKey: 'cum_xga',
    actualLabel: 'Goals conceded',
    expectedLabel: 'Expected goals against (xGA)',
    primaryColor: '#00b2a9',
  });
  renderPlayerSparklines(root.querySelector('#chart-sparklines'), xgiFormData);

  // Interactive Cumulative Points season picker
  const cumSelect = root.querySelector('#select-cum-season');
  const cumPill = root.querySelector('#cum-compare-pill');
  const drawCumulative = (seasonKey) => {
    cumPill.textContent = seasonKey;
    renderCumulativeLine(root.querySelector('#chart-cum-points'), {
      currentMatches: allMatches,
      historicalSeasons: histData.seasons,
      compareSeason: seasonKey,
      metric: 'cum_points',
      yLabel: 'Cumulative points',
      seasonLabel: summary.season,
    });
  };
  drawCumulative(defaultCompare);
  cumSelect.addEventListener('change', (e) => drawCumulative(e.target.value));

  // Interactive Rolling 5-match Form season picker & dynamic callouts
  const formSelect = root.querySelector('#select-form-season');
  const calloutsEl = root.querySelector('#form-callouts');
  const plPlayed = allMatches.filter((m) => m.competition_code === 'PL' && m.status === 'FINISHED');

  const drawForm = (seasonKey) => {
    const compObj = (histData.seasons || []).find((s) => s.season === seasonKey);
    renderRollingForm(root.querySelector('#chart-rolling-form'), {
      currentMatches: allMatches,
      compareSeasonObj: compObj,
      seasonLabel: summary.season,
    });

    const curLatest = plPlayed[plPlayed.length - 1];
    const eligibleCur = plPlayed.length >= 5 ? plPlayed.slice(4) : plPlayed;
    const curLow = eligibleCur.reduce((acc, m) => (!acc || m.rolling_5_ppg < acc.rolling_5_ppg ? m : acc), null);

    calloutsEl.innerHTML = `
      <div class="form-callout">
        <div class="form-callout-label">Current 5-match form</div>
        <div class="form-callout-val">${curLatest ? Number(curLatest.rolling_5_ppg).toFixed(2) : '—'} PPG</div>
      </div>
      <div class="form-callout slate">
        <div class="form-callout-label">${escapeHtml(summary.season)} low point</div>
        <div class="form-callout-val">${curLow ? `${Number(curLow.rolling_5_ppg).toFixed(2)} PPG (MD${curLow.matchday})` : '—'}</div>
      </div>
      <div class="form-callout teal">
        <div class="form-callout-label">${escapeHtml(seasonKey)} low point</div>
        <div class="form-callout-val">${compObj ? `${Number(compObj.low_5_ppg).toFixed(2)} PPG (MD${compObj.low_5_matchday})` : '—'}</div>
      </div>
    `;
  };
  drawForm(defaultCompare);
  formSelect.addEventListener('change', (e) => drawForm(e.target.value));

  // Standings PL / CL / Domestic Cups tab switcher
  const tabBtns = root.querySelectorAll('[data-standings-tab]');
  const panelPl = root.querySelector('#standings-panel-pl');
  const panelCl = root.querySelector('#standings-panel-cl');
  const panelCups = root.querySelector('#standings-panel-cups');
  tabBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      const target = btn.dataset.standingsTab;
      tabBtns.forEach((b) => {
        const active = b.dataset.standingsTab === target;
        b.classList.toggle('active', active);
        b.setAttribute('aria-selected', String(active));
      });
      panelPl.hidden = target !== 'pl';
      panelCl.hidden = target !== 'cl';
      panelCups.hidden = target !== 'cups';
    });
  });

  // Smooth section jump links (without altering #/ hash router)
  const jumpBtns = root.querySelectorAll('.jump-btn');
  jumpBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      const targetEl = root.querySelector(`#${btn.dataset.jump}`);
      if (targetEl) {
        jumpBtns.forEach((b) => b.classList.toggle('active', b === btn));
        targetEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    });
  });
}
