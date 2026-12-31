/**
 * matches.js — Dedicated Matches page (#/matches) housing E2 Next-match preview
 * (and future E3/E4/E5/E6 match-level analytics).
 */

import { renderExpectedPointsChart } from '../charts/expectedPointsChart.js';
import { renderScorelinesChart, renderWdlBar } from '../charts/matchPreviewCharts.js';
import { renderTop4HistoryChart } from '../charts/top4HistoryChart.js';
import { loadAllDatasets } from '../lib/dataLoader.js';
import {
  escapeHtml,
  fmtLocalKickoff,
  fmtNum,
  fmtOrdinal,
  fmtShortDate,
  fmtSigned,
  renderFormDots,
} from '../lib/formatters.js';

function renderStaleBanner(isStale, staleSince, reason = '') {
  if (!isStale) return '';
  const sinceTxt = staleSince ? ` since ${escapeHtml(staleSince.replace('T', ' ').replace('Z', ' UTC'))}` : '';
  const detailTxt = reason ? ` — ${escapeHtml(reason)}` : ' — showing last verified snapshot';
  return `<div class="info-box stale-banner"><strong>Stale data${sinceTxt}</strong>${detailTxt}.</div>`;
}

function renderClubFormCard(club, isLfc = false) {
  if (!club) return '';
  const xgdVal = club.last_5_xgd;
  const xgdTone = xgdVal === null || xgdVal === undefined ? '#475569' : xgdVal >= 0 ? '#00857e' : '#b91c1c';
  const rows = [...(club.last_5_matches || [])].reverse();
  const gwTag = club.xg_range_label ? ` (${club.xg_range_label})` : '';
  const behind = Number(club.xg_matches_behind || 0);
  const behindNoun = behind === 1 ? 'result' : 'results';

  return `
    <div class="form-club-card ${isLfc ? 'is-lfc' : ''}">
      <div class="form-club-head">
        <div>
          <div class="form-club-name">${escapeHtml(club.team)}</div>
          <div class="form-club-meta">
            ${club.position != null ? `${fmtOrdinal(club.position)} in PL` : 'Premier League'}
            ${club.points != null ? ` · ${club.points} pts (${club.played} played)` : ''}
          </div>
        </div>
        <div class="form-club-xgd">
          <div class="form-club-xgd-label">Last 5 xGD${escapeHtml(gwTag)}</div>
          <div class="form-club-xgd-val" style="color:${xgdTone};">${fmtSigned(xgdVal, 2)}</div>
        </div>
      </div>

      <div class="form-club-strip">
        <div>
          <span class="form-strip-label">Last 5 results (oldest &rarr; newest):</span>
          ${renderFormDots(club.form || '')}
        </div>
        <div class="form-strip-xg">
          xG <strong>${fmtNum(club.last_5_xg, 2)}</strong> · xGA <strong>${fmtNum(club.last_5_xga, 2)}</strong>
        </div>
      </div>

      ${
        behind > 0
          ? `<div class="xg-behind-note">xG and match table cover ${escapeHtml(club.xg_range_label || 'archived matches')} (excludes ${behind} newer ${behindNoun} while FPL xG is unavailable).</div>`
          : ''
      }

      ${
        rows.length
          ? `
        <div class="table-wrap" style="margin-top:10px;">
          <table class="data-table">
            <thead>
              <tr>
                <th>GW</th>
                <th>Opponent</th>
                <th>Venue</th>
                <th class="num">Score</th>
                <th class="num">xG</th>
                <th class="num">xGA</th>
              </tr>
            </thead>
            <tbody>
              ${rows
                .map(
                  (m) => `
                <tr>
                  <td style="color:#64748b;">${m.gameweek || '—'}</td>
                  <td><strong>${escapeHtml(m.opponent)}</strong></td>
                  <td><span class="venue-tag venue-${escapeHtml(m.home_away)}">${m.home_away === 'H' ? 'Home' : 'Away'}</span></td>
                  <td class="num">
                    ${
                      m.gf != null && m.ga != null
                        ? `<span class="fdot fdot-${escapeHtml(m.result)}" style="margin-right:5px;">${escapeHtml(m.result)}</span><strong>${m.gf}-${m.ga}</strong>`
                        : '—'
                    }
                  </td>
                  <td class="num">${fmtNum(m.xg, 2)}</td>
                  <td class="num">${fmtNum(m.xga, 2)}</td>
                </tr>
              `
                )
                .join('')}
            </tbody>
          </table>
        </div>
      `
          : ''
      }
    </div>
  `;
}

function renderStakesPanel(stakes) {
  if (!stakes) {
    return '<div class="info-box" style="margin-top:12px;">Top-4 stakes will appear once the season simulation includes this fixture.</div>';
  }

  const headline = Math.round(Number(stakes.headline_top4_pct || 0));
  const winPct = Math.round(Number(stakes.top4_if_win || 0));
  const drawPct = Math.round(Number(stakes.top4_if_draw || 0));
  const lossPct = Math.round(Number(stakes.top4_if_loss || 0));

  const winDelta = winPct - headline;
  const drawDelta = drawPct - headline;
  const lossDelta = lossPct - headline;

  return `
    <p class="chart-subtitle">
      Liverpool's Champions League Top-4 odds after each result (current: <strong>${headline}%</strong>).
    </p>
    <div class="stakes-grid">
      <div class="stake-pill win">
        <div class="stake-pill-lbl">Win</div>
        <div class="stake-pill-val">${winPct}%</div>
        <div class="stake-pill-delta">${fmtSigned(winDelta)} pts</div>
        <div class="stake-pill-trials">${fmtNum(stakes.trials_win)} sims</div>
      </div>
      <div class="stake-pill draw">
        <div class="stake-pill-lbl">Draw</div>
        <div class="stake-pill-val">${drawPct}%</div>
        <div class="stake-pill-delta">${fmtSigned(drawDelta)} pts</div>
        <div class="stake-pill-trials">${fmtNum(stakes.trials_draw)} sims</div>
      </div>
      <div class="stake-pill loss">
        <div class="stake-pill-lbl">Loss</div>
        <div class="stake-pill-val">${lossPct}%</div>
        <div class="stake-pill-delta">${fmtSigned(lossDelta)} pts</div>
        <div class="stake-pill-trials">${fmtNum(stakes.trials_loss)} sims</div>
      </div>
    </div>
    <p class="chart-note">
      ${escapeHtml(stakes.note || 'Grouped from the existing 3,000 season simulations by this match result.')}
      Rounded to whole percentage points to reflect simulation sample size.
    </p>
  `;
}

function renderPlPreviewBlocks(plFx, pred, stakes, form, options = {}) {
  const isSecondary = Boolean(options.isSecondary);
  const kickoffLocal = fmtLocalKickoff(plFx.kickoff_time);
  const fixtureTitle = `${plFx.home_team} vs ${plFx.away_team}`;
  const subParts = [
    plFx.competition,
    plFx.matchday ? `Matchday ${plFx.matchday}` : null,
    plFx.stadium || plFx.venue,
  ].filter(Boolean);

  const statusNote =
    pred?.status === 'locked'
      ? 'Prediction locked at kickoff.'
      : 'Prediction updates until kickoff.';

  return `
    <section class="match-hero-card${isSecondary ? ' is-secondary-pl' : ''}">
      ${isSecondary ? '<div class="pl-section-eyebrow">Next Premier League match</div>' : ''}
      <div class="match-hero-badges">
        <span class="comp-tag comp-PL">PL</span>
        <span class="venue-tag venue-${escapeHtml(plFx.lfc_venue)}">${escapeHtml(plFx.venue)}</span>
        <span class="match-hero-sub">${escapeHtml(subParts.join(' · '))}</span>
        ${pred?.model_version ? `<span class="pill pill-gray" style="margin-left:auto;">Model ${escapeHtml(pred.model_version)}</span>` : ''}
      </div>

      <h2 class="match-hero-title">${escapeHtml(fixtureTitle)}</h2>
      <div class="match-hero-kickoff">${escapeHtml(kickoffLocal)} <span class="kickoff-tz-note">(your local time)</span></div>

      ${
        pred
          ? `
        <div class="wdl-wrap">
          <div class="chart-svg-wrap" id="preview-wdl-bar"></div>
        </div>

        <div class="xg-strip">
          <div class="xg-side ${plFx.lfc_venue === 'H' ? 'is-lfc' : ''}">
            <div class="xg-side-label">${escapeHtml(plFx.home_team)} expected goals</div>
            <div class="xg-side-val">${fmtNum(pred.expected_goals_home, 2)} <span>xG</span></div>
          </div>
          <div class="xg-divider" aria-hidden="true">vs</div>
          <div class="xg-side ${plFx.lfc_venue === 'A' ? 'is-lfc' : ''}">
            <div class="xg-side-label">${escapeHtml(plFx.away_team)} expected goals</div>
            <div class="xg-side-val">${fmtNum(pred.expected_goals_away, 2)} <span>xG</span></div>
          </div>
        </div>

        <p class="absence-disclaimer" style="margin-top:12px;">
          ${escapeHtml(pred.absence_disclaimer || 'Odds do not adjust for player absences.')}
          ${statusNote ? ` · ${escapeHtml(statusNote)}` : ''}
        </p>
      `
          : '<div class="info-box" style="margin-top:14px;">Pre-kickoff model odds are currently unavailable for this fixture.</div>'
      }
    </section>

    <section class="dashboard-section" style="border-top:0;padding-top:4px;margin-bottom:36px;">
      <div class="two-col">
        <div class="preview-panel">
          <div class="subsection-title" style="margin-top:0;">Most likely scorelines</div>
          <p class="chart-subtitle">Top 5 exact scorelines (${escapeHtml(plFx.home_team)}–${escapeHtml(plFx.away_team)}) under the same Poisson expected goals.</p>
          <div class="chart-svg-wrap" id="preview-scorelines" style="margin-top:12px;"></div>
        </div>

        <div class="preview-panel">
          <div class="subsection-title" style="margin-top:0;">What is at stake: Top-4 odds</div>
          ${renderStakesPanel(stakes)}
        </div>
      </div>
    </section>

    <section class="dashboard-section" style="margin-bottom:36px;">
      <div class="section-header">
        <h2>Last five Premier League matches and xG difference</h2>
        <p>Recent league results and five-match Opta expected goal difference for both clubs.</p>
      </div>
      <div class="two-col">
        ${renderClubFormCard(form?.liverpool, true)}
        ${renderClubFormCard(form?.opponent, false)}
      </div>
    </section>
  `;
}

function renderAbsencesSection(absences) {
  const players = absences?.players || [];
  const counts = absences?.counts || { total: 0, out: 0, suspended: 0, injured: 0, doubtful: 0 };
  const impact = absences?.impact || null;

  const summaryBits = [];
  if (counts.suspended) summaryBits.push(`${counts.suspended} suspended`);
  if (counts.injured) summaryBits.push(`${counts.injured} injured`);
  if (counts.doubtful) summaryBits.push(`${counts.doubtful} doubtful`);
  const summaryText = summaryBits.length ? summaryBits.join(' · ') : 'No injured, suspended, or doubtful players reported';

  const impactStripHtml =
    impact && players.length
      ? `
        <div class="absence-impact-grid">
          <div class="absence-impact-card is-out">
            <div class="absence-impact-label">Out (injured or suspended)</div>
            <div class="absence-impact-val">${fmtNum(impact.out_xgi_share_pct, 1)}%</div>
            <div class="absence-impact-sub">of Liverpool's xG + xA this season (${counts.out ?? counts.injured + counts.suspended} ${(counts.out ?? counts.injured + counts.suspended) === 1 ? 'player' : 'players'})</div>
          </div>
          <div class="absence-impact-card is-doubtful">
            <div class="absence-impact-label">Doubtful</div>
            <div class="absence-impact-val">${fmtNum(impact.doubtful_xgi_share_pct, 1)}%</div>
            <div class="absence-impact-sub">of Liverpool's xG + xA this season (${counts.doubtful} ${counts.doubtful === 1 ? 'player' : 'players'})</div>
          </div>
        </div>
      `
      : '';

  return `
    <div class="chart-block">
      <div class="chart-header-row">
        <div>
          <div class="chart-title">Liverpool absences &amp; output missing</div>
          <p class="chart-subtitle">${escapeHtml(summaryText)} (from FPL / squad availability feed).</p>
        </div>
      </div>

      ${renderStaleBanner(absences?.stale, absences?.stale_since, 'FPL availability feed unavailable — showing last verified injury news')}
      ${impactStripHtml}

      ${
        players.length
          ? `
        <div class="table-wrap">
          <table class="data-table absences-table">
            <thead>
              <tr>
                <th>Player</th>
                <th class="hide-sm">Pos</th>
                <th>Status</th>
                <th class="num hide-sm">% Min</th>
                <th class="num hide-sm">xG+xA/90</th>
                <th class="hide-sm">Details</th>
              </tr>
            </thead>
            <tbody>
              ${players
                .map((p) => {
                  const minShareTxt =
                    p.minutes_share_pct != null ? `${Math.round(Number(p.minutes_share_pct))}%` : '—';
                  const xgi90Cell = p.minutes_only
                    ? '<span class="minutes-only-tag" title="Defenders &amp; goalkeepers: minutes share only">Min only</span>'
                    : p.xgi_per_90 != null
                      ? `<strong>${fmtNum(p.xgi_per_90, 2)}</strong>`
                      : '—';
                  const mobileMetricTxt = p.minutes_only
                    ? `${minShareTxt} of min · Min only`
                    : `${minShareTxt} of min · ${p.xgi_per_90 != null ? `${fmtNum(p.xgi_per_90, 2)} xG+xA/90` : '—'}`;
                  return `
                <tr>
                  <td class="xpts-opp-cell">
                    <div>
                      ${p.shirt_number != null ? `<span class="shirt-num">${p.shirt_number}</span>` : ''}
                      <strong>${escapeHtml(p.name)}</strong>
                    </div>
                    <div class="show-sm-block absence-mobile-metrics">${escapeHtml(mobileMetricTxt)}</div>
                    <div class="show-sm-block scorecard-subline">${escapeHtml(p.position)} · ${escapeHtml(p.news || p.status_label)}</div>
                  </td>
                  <td class="hide-sm" style="color:#64748b;">${escapeHtml(p.position)}</td>
                  <td><span class="status-pill status-${escapeHtml(p.status)}">${escapeHtml(p.status_label)}</span></td>
                  <td class="num hide-sm"><strong>${minShareTxt}</strong></td>
                  <td class="num hide-sm">${xgi90Cell}</td>
                  <td class="hide-sm" style="white-space:normal;color:#4b5563;">${escapeHtml(p.news || p.status_label)}</td>
                </tr>
              `;
                })
                .join('')}
            </tbody>
          </table>
        </div>
      `
          : '<div class="info-box">All Liverpool squad players are currently listed as available.</div>'
      }

      <p class="absence-disclaimer">
        <strong>Note:</strong> ${escapeHtml(impact?.framing_note || 'Measures attacking output missing, not points lost.')}
        ${escapeHtml(absences?.note || 'Model odds do not adjust for absences.')}
      </p>
    </div>
  `;
}

function renderExpectedPointsSection(xptsData) {
  if (!xptsData?.matches?.length) return '';
  const rowsNewest = [...xptsData.matches].reverse();
  const diff = Number(xptsData.points_diff || 0);
  const diffSub =
    diff > 5.0
      ? 'Ahead of chances created'
      : diff < -5.0
        ? 'Behind chances created'
        : 'In line with chances';
  const diffTone = diff > 5.0 ? 'teal' : diff < -5.0 ? 'alert' : 'neutral';
  const vc = xptsData.verdict_counts || { lfc: 0, even: 0, opp: 0 };
  const partialNote =
    xptsData.matches_with_xg < xptsData.matches_played
      ? ` (${xptsData.matches_with_xg} of ${xptsData.matches_played} matches with verified xG)`
      : '';

  return `
    <section class="dashboard-section" id="sec-xpts">
      <div class="section-header">
        <h2>Expected points (xPts)</h2>
        <p>
          Whether Premier League results match the chances created${escapeHtml(partialNote)}.
          Verdicts: <strong>${vc.lfc}</strong> favoured Liverpool · <strong>${vc.even}</strong> even · <strong>${vc.opp}</strong> favoured opponent.
        </p>
      </div>

      <div class="kpi-grid xpts-kpi-grid">
        <div class="kpi-card tone-primary">
          <div class="kpi-label">Actual points</div>
          <div class="kpi-value">${xptsData.actual_points_xg_scope ?? xptsData.actual_points}</div>
          <div class="kpi-sub">${xptsData.matches_with_xg} Premier League matches</div>
        </div>
        <div class="kpi-card tone-teal">
          <div class="kpi-label">Expected points (xPts)</div>
          <div class="kpi-value">${fmtNum(xptsData.expected_points, 1)}</div>
          <div class="kpi-sub">Poisson model from match xG</div>
        </div>
        <div class="kpi-card tone-${diffTone}">
          <div class="kpi-label">Actual vs. expected</div>
          <div class="kpi-value">${fmtSigned(diff, 1)}</div>
          <div class="kpi-sub">${escapeHtml(diffSub)}</div>
        </div>
      </div>
      <p class="xpts-variance-note">
        Normal finishing and goalkeeper luck moves a season total by roughly &plusmn;5 points, so gaps within 5 points are treated as in line with chances.
      </p>

      <div class="chart-block" style="margin-top:18px;">
        <div class="chart-title">Cumulative expected points vs. actual points</div>
        <p class="chart-subtitle">
          Solid <span class="pill pill-red">Actual points</span> compared with dashed
          <span class="pill pill-teal">Expected points (xPts)</span> across the same verified-xG matches. Hover any match for details.
        </p>
        <div class="chart-svg-wrap" id="chart-cum-xpts" style="margin-top:8px;"></div>
      </div>

      <div class="chart-block" style="margin-bottom:14px;">
        <div class="chart-title">Match-by-match expected points</div>
        <p class="chart-subtitle">Newest match first. Win, draw and loss odds are derived from each match's xG and xGA using the same Poisson method as the season model.</p>
        <div class="table-wrap" style="margin-top:10px;">
          <table class="data-table xpts-table">
            <thead>
              <tr>
                <th>GW</th>
                <th>Opponent</th>
                <th class="hide-sm">Venue</th>
                <th class="num">Score</th>
                <th class="num">xG</th>
                <th class="num">xPts</th>
                <th class="hide-sm">Verdict</th>
              </tr>
            </thead>
            <tbody>
              ${rowsNewest
                .map((m) => {
                  const verdictBadge = m.verdict
                    ? `<span class="verdict-pill verdict-${escapeHtml(m.verdict_code)}">${escapeHtml(m.verdict)}</span>`
                    : '<span class="pill pill-gray">xG pending</span>';
                  return `
                <tr>
                  <td style="color:#64748b;">${m.matchday || '—'}</td>
                  <td class="xpts-opp-cell">
                    <div>
                      <span class="show-sm-inline xpts-ha-tag">${m.home_away === 'H' ? 'vs' : '@'}</span>
                      <strong>${escapeHtml(m.opponent)}</strong>
                    </div>
                    <div class="show-sm-block xpts-mobile-verdict">${verdictBadge}</div>
                    ${m.note ? `<div class="match-context-note">${escapeHtml(m.note)}</div>` : ''}
                  </td>
                  <td class="hide-sm"><span class="venue-tag venue-${escapeHtml(m.home_away)}">${escapeHtml(m.venue)}</span></td>
                  <td class="num">
                    <span class="fdot fdot-${escapeHtml(m.result)}" style="margin-right:4px;">${escapeHtml(m.result)}</span>
                    <strong>${m.gf}-${m.ga}</strong>
                  </td>
                  <td class="num">
                    ${m.xg != null && m.xga != null ? `${fmtNum(m.xg, 2)}–${fmtNum(m.xga, 2)}` : '—'}
                  </td>
                  <td class="num"><strong>${m.xpts != null ? fmtNum(m.xpts, 2) : '—'}</strong></td>
                  <td class="hide-sm">${verdictBadge}</td>
                </tr>
              `;
                })
                .join('')}
            </tbody>
          </table>
        </div>
        <p class="xpts-caveat">
          <strong>Note:</strong> ${escapeHtml(xptsData.game_state_note || 'xG ignores game state. A team that leads early often stops creating.')}
          Verdicts reflect a &plusmn;${Math.round(Number(xptsData.verdict_margin_pp || 20))} percentage-point Poisson win-probability margin.
        </p>
      </div>
    </section>
  `;
}

function renderTop4RaceSection(raceData) {
  if (!raceData?.rivals?.length) return '';
  const cur = raceData.current || {};
  const rivals = raceData.rivals || [];
  const rivalMatches = raceData.remaining_rival_matches || [];
  const lockedAbove = raceData.locked_above || [];
  const historyLen = (raceData.history || []).length;

  let changeVal = 'Start';
  if (cur.change_status === 'model_updated') {
    changeVal = 'Model updated';
  } else if (cur.change_status === 'steady') {
    changeVal = 'Steady';
  } else if (cur.change_status === 'up' || cur.change_status === 'down') {
    changeVal = `${fmtSigned(cur.change_pp, 1)} pts`;
  }
  const changeTone =
    cur.change_status === 'up' ? 'teal' : cur.change_status === 'down' ? 'alert' : 'neutral';

  const lockedAboveNote = lockedAbove.length
    ? `Above 95%: ${lockedAbove.map((c) => `${c.team} (${fmtNum(c.top4_pct, 1)}%)`).join(', ')}. `
    : '';

  return `
    <section class="dashboard-section" id="sec-top4">
      <div class="section-header">
        <h2>Top-4 race tracker</h2>
        <p>
          Premier League top-4 finish race across clubs with a 5%–95% chance (Liverpool always included).
        </p>
      </div>

      ${renderStaleBanner(raceData.stale, raceData.stale_since, raceData.stale_reason)}

      <div class="kpi-grid xpts-kpi-grid">
        <div class="kpi-card tone-primary">
          <div class="kpi-label">Liverpool Top-4 odds</div>
          <div class="kpi-value">${fmtNum(cur.lfc_top4_pct, 1)}%</div>
          <div class="kpi-sub">${cur.lfc_position != null ? `${fmtOrdinal(cur.lfc_position)} · ` : ''}${cur.lfc_points ?? '—'} pts (${cur.lfc_played ?? '—'} played)</div>
        </div>
        <div class="kpi-card tone-${changeTone}">
          <div class="kpi-label">Since prior gameweek</div>
          <div class="kpi-value">${escapeHtml(changeVal)}</div>
          <div class="kpi-sub">${escapeHtml(cur.change_label || '')}</div>
        </div>
        <div class="kpi-card tone-neutral">
          <div class="kpi-label">Clubs in the race</div>
          <div class="kpi-value">${rivals.length}</div>
          <div class="kpi-sub">${rivalMatches.length} Liverpool head-to-head left</div>
        </div>
      </div>
      <p class="xpts-variance-note">
        With ${fmtNum(raceData.trials || 3000)} simulations, odds can move by roughly &plusmn;${Math.round(Number(raceData.noise_threshold_pp || 2))} percentage points through chance alone; smaller shifts are shown as steady rather than a rise or fall.
      </p>

      <div class="chart-block" style="margin-top:18px;">
        <div class="chart-title">Liverpool Top-4 odds over time</div>
        <p class="chart-subtitle">
          One point added per day after a Premier League result changes the table (skipped while stale). Model version: <span class="pill pill-gray">${escapeHtml(raceData.model_version || 'current')}</span>.
        </p>
        <div class="chart-svg-wrap" id="chart-top4-history" style="margin-top:8px;"></div>
        ${
          historyLen <= 1
            ? '<p class="chart-note">Starting point recorded — the trend line will build after each Premier League matchday.</p>'
            : ''
        }
      </div>

      <div class="chart-block">
        <div class="chart-title">Top-4 contenders (5%–95% odds)</div>
        <p class="chart-subtitle">Current table standing, mean projected points, and Top-4 finish odds.</p>
        <div class="table-wrap" style="margin-top:10px;">
          <table class="data-table top4-rivals-table">
            <thead>
              <tr>
                <th>#</th>
                <th>Club</th>
                <th class="num hide-sm">P</th>
                <th class="num">Pts</th>
                <th class="num">Proj.</th>
                <th class="num">Top-4 Odds</th>
              </tr>
            </thead>
            <tbody>
              ${rivals
                .map(
                  (c) => `
                <tr class="${c.is_lfc ? 'is-lfc' : ''}">
                  <td>${c.position}</td>
                  <td class="club-cell">${escapeHtml(c.team)}</td>
                  <td class="num hide-sm">${c.played}</td>
                  <td class="num"><strong>${c.points}</strong></td>
                  <td class="num">${fmtNum(c.projected_points, 1)}</td>
                  <td class="num top4-bar-cell">
                    <div class="bar-flex">
                      <div class="bar-track hide-sm"><div class="bar-fill" style="width:${Math.min(100, Number(c.top4_pct || 0)).toFixed(1)}%;"></div></div>
                      <span class="bar-val"><strong>${fmtNum(c.top4_pct, 1)}%</strong></span>
                    </div>
                  </td>
                </tr>
              `
                )
                .join('')}
            </tbody>
          </table>
        </div>
        <p class="chart-note">
          ${escapeHtml(lockedAboveNote)}${raceData.below_cutoff_count || 0} clubs sit below 5%.
        </p>
      </div>

      ${
        rivalMatches.length
          ? `
        <div class="chart-block" style="margin-bottom:10px;">
          <div class="chart-title">Remaining Liverpool matches against Top-4 rivals</div>
          <p class="chart-subtitle">
            ${escapeHtml(raceData.run_in_note || 'Upcoming league head-to-head fixtures against the clubs currently in the 5%–95% Top-4 race.')}
          </p>
          <div class="table-wrap" style="margin-top:10px;">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th class="hide-sm">GW</th>
                  <th>Opponent</th>
                  <th>Venue</th>
                  <th class="num">Opp. Top-4</th>
                </tr>
              </thead>
              <tbody>
                ${rivalMatches
                  .map(
                    (m) => `
                  <tr>
                    <td><strong>${fmtShortDate(m.date)}</strong></td>
                    <td class="hide-sm" style="color:#64748b;">GW${m.matchday || '—'}</td>
                    <td>
                      <strong>${escapeHtml(m.opponent)}</strong>
                      <span class="rival-match-meta">(${fmtOrdinal(m.opponent_position)} · ${m.opponent_points} pts)</span>
                    </td>
                    <td><span class="venue-tag venue-${escapeHtml(m.home_away)}">${escapeHtml(m.venue)}</span></td>
                    <td class="num"><strong>${fmtNum(m.opponent_top4_pct, 1)}%</strong></td>
                  </tr>
                `
                  )
                  .join('')}
              </tbody>
            </table>
          </div>
          <p class="chart-note">${escapeHtml(raceData.tv_schedule_note || 'Dates are provisional and may move for television broadcasts.')}</p>
        </div>
      `
          : ''
      }
    </section>
  `;
}

function renderScorecardSection(scorecard) {
  const lfc = scorecard?.liverpool;
  if (!lfc) return '';

  const entriesNewest = [...(lfc.entries || [])].reverse();
  const gradedCount = Number(lfc.graded_count || 0);
  const minToJudge = Number(scorecard.min_matches_to_judge || 10);
  const tooEarly = Boolean(lfc.too_early_to_judge);
  const base = scorecard.baseline || {};
  const allLg = scorecard.all_league;
  const byVersion = lfc.by_version || [];
  const hasMultiVersion = byVersion.length > 1;

  const modelBrierTxt = lfc.model_brier != null ? fmtNum(lfc.model_brier, 3) : '—';
  const baseBrierTxt = lfc.baseline_brier != null ? fmtNum(lfc.baseline_brier, 3) : '—';
  const missedNote =
    lfc.missed_count > 0 ? ` · ${lfc.missed_count} missed before kickoff (excluded)` : '';

  const versionBreakdownHtml = hasMultiVersion
    ? `
      <div class="chart-block" style="margin-top:14px;margin-bottom:16px;">
        <div class="chart-title">Averages by model version</div>
        <p class="chart-subtitle">Tracked separately so model updates are never blended into a single average.</p>
        <div class="table-wrap" style="margin-top:8px;">
          <table class="data-table">
            <thead>
              <tr>
                <th>Model version</th>
                <th class="num">Graded</th>
                <th class="num">Model Brier</th>
                <th class="num">Baseline</th>
                <th class="hide-sm">Status</th>
              </tr>
            </thead>
            <tbody>
              ${byVersion
                .map(
                  (v) => `
                <tr>
                  <td><code>${escapeHtml(v.model_version)}</code></td>
                  <td class="num">${v.graded_count}</td>
                  <td class="num"><strong>${v.model_brier != null ? fmtNum(v.model_brier, 3) : '—'}</strong></td>
                  <td class="num" style="color:#64748b;">${v.baseline_brier != null ? fmtNum(v.baseline_brier, 3) : '—'}</td>
                  <td class="hide-sm">${escapeHtml(v.verdict_label || '')}</td>
                </tr>
              `
                )
                .join('')}
            </tbody>
          </table>
        </div>
      </div>
    `
    : '';

  return `
    <section class="dashboard-section" id="sec-scorecard">
      <div class="section-header">
        <h2>Model scorecard</h2>
        <p>
          An honest pre-kickoff record of Liverpool's Premier League match predictions, graded strictly on odds locked before kickoff.
        </p>
      </div>

      <div class="kpi-grid xpts-kpi-grid">
        <div class="kpi-card tone-primary">
          <div class="kpi-label">Matches graded</div>
          <div class="kpi-value">${gradedCount}</div>
          <div class="kpi-sub">${tooEarly ? `Too early to judge (need ${minToJudge})` : escapeHtml(lfc.verdict_label || 'No clear difference yet')}</div>
        </div>
        <div class="kpi-card tone-teal">
          <div class="kpi-label">${hasMultiVersion ? 'Combined model Brier' : 'Model Brier score'}</div>
          <div class="kpi-value">${escapeHtml(modelBrierTxt)}</div>
          <div class="kpi-sub">Lower is better · 0 = perfect</div>
        </div>
        <div class="kpi-card tone-neutral">
          <div class="kpi-label">League baseline Brier</div>
          <div class="kpi-value">${escapeHtml(baseBrierTxt)}</div>
          <div class="kpi-sub">Frozen ${fmtNum(base.home_win_pct, 1)} / ${fmtNum(base.draw_pct, 1)} / ${fmtNum(base.away_win_pct, 1)}%</div>
        </div>
      </div>

      ${
        tooEarly
          ? `
        <div class="info-box scorecard-notice">
          <strong>Too early to judge (${gradedCount} of ${minToJudge} Liverpool matches graded).</strong>
          ${escapeHtml(scorecard.record_note || "This record covers Liverpool's last 21 league matches of the season.")}
        </div>
      `
          : `
        <p class="xpts-variance-note">
          ${escapeHtml(scorecard.record_note || "This record covers Liverpool's last 21 league matches of the season.")}
        </p>
      `
      }

      ${versionBreakdownHtml}

      ${
        entriesNewest.length
          ? `
        <div class="chart-block" style="margin-top:16px;margin-bottom:14px;">
          <div class="chart-title">Graded Liverpool predictions</div>
          <p class="chart-subtitle">Newest match first. Pre-kickoff win / draw / loss probabilities are from Liverpool's perspective${escapeHtml(missedNote)}.</p>
          <div class="table-wrap" style="margin-top:10px;">
            <table class="data-table scorecard-table">
              <thead>
                <tr>
                  <th>GW</th>
                  <th>Opponent</th>
                  <th class="hide-sm">Venue</th>
                  <th class="num hide-sm">W / D / L</th>
                  <th class="num">Result</th>
                  <th class="num">Brier</th>
                  <th class="num hide-sm">Baseline</th>
                </tr>
              </thead>
              <tbody>
                ${entriesNewest
                  .map(
                    (e) => `
                  <tr>
                    <td style="color:#64748b;">${e.gameweek || '—'}</td>
                    <td class="xpts-opp-cell">
                      <div>
                        <span class="show-sm-inline xpts-ha-tag">${e.home_away === 'H' ? 'vs' : '@'}</span>
                        <strong>${escapeHtml(e.opponent)}</strong>
                      </div>
                      <div class="show-sm-block scorecard-subline">W/D/L ${Math.round(e.lfc_win_pct)}/${Math.round(e.lfc_draw_pct)}/${Math.round(e.lfc_loss_pct)}%</div>
                      ${
                        e.expected_goals_lfc != null && e.expected_goals_opp != null
                          ? `<div class="scorecard-subline">xG ${fmtNum(e.expected_goals_lfc, 2)}–${fmtNum(e.expected_goals_opp, 2)}</div>`
                          : ''
                      }
                    </td>
                    <td class="hide-sm"><span class="venue-tag venue-${escapeHtml(e.home_away)}">${escapeHtml(e.venue)}</span></td>
                    <td class="num hide-sm">
                      <span class="wdl-compact">${Math.round(e.lfc_win_pct)} / ${Math.round(e.lfc_draw_pct)} / ${Math.round(e.lfc_loss_pct)}%</span>
                    </td>
                    <td class="num">
                      <span class="fdot fdot-${escapeHtml(e.result)}" style="margin-right:4px;">${escapeHtml(e.result)}</span>
                      <strong>${e.gf}-${e.ga}</strong>
                    </td>
                    <td class="num">
                      <strong>${fmtNum(e.model_brier, 3)}</strong>
                      <div class="show-sm-block scorecard-subline">Base ${fmtNum(e.baseline_brier, 3)}</div>
                    </td>
                    <td class="num hide-sm" style="color:#64748b;">${fmtNum(e.baseline_brier, 3)}</td>
                  </tr>
                `
                  )
                  .join('')}
              </tbody>
            </table>
          </div>
        </div>
      `
          : '<div class="info-box">No locked pre-kickoff Liverpool matches have finished yet.</div>'
      }

      ${
        allLg
          ? `
        <div class="info-box" style="margin-top:12px;">
          <strong>All Premier League matches (${fmtNum(allLg.graded_count)} graded):</strong>
          Model Brier <strong>${fmtNum(allLg.model_brier, 3)}</strong> vs. frozen baseline <strong>${fmtNum(allLg.baseline_brier, 3)}</strong>.
        </div>
      `
          : ''
      }

      <p class="xpts-caveat">
        ${escapeHtml(scorecard.brier_note || 'Brier score measures probability error (lower is better; 0.667 is guessing one-third each).')}
        ${escapeHtml(base.description || '')}
      </p>
    </section>
  `;
}

export async function renderMatches(root) {
  const {
    next_match_preview: preview,
    expected_points: xptsData,
    top4_race: raceData,
    model_scorecard: scorecardData,
  } = await loadAllDatasets(['next_match_preview', 'expected_points', 'top4_race', 'model_scorecard']);
  const fx = preview?.fixture;

  const jumpNavHtml = `
    <nav class="section-jump-nav" aria-label="Jump to matches section">
      <button class="jump-btn active" data-jump="sec-next-match">Next match</button>
      <button class="jump-btn" data-jump="sec-absences">Absences</button>
      <button class="jump-btn" data-jump="sec-xpts">Expected points</button>
      <button class="jump-btn" data-jump="sec-top4">Top-4 race</button>
      <button class="jump-btn" data-jump="sec-scorecard">Scorecard</button>
    </nav>
  `;

  if (!preview?.has_next_match || !fx) {
    root.innerHTML = `
      <div class="section-header">
        <h1>Matches</h1>
        <p>Next-match preview, expected points, Top-4 race tracker, and model scorecard.</p>
      </div>
      <div class="info-box">${escapeHtml(preview?.model_note || 'No upcoming Liverpool fixtures are currently scheduled.')}</div>
      ${renderExpectedPointsSection(xptsData)}
      ${renderTop4RaceSection(raceData)}
      ${renderScorecardSection(scorecardData)}
    `;
    renderExpectedPointsChart(root.querySelector('#chart-cum-xpts'), xptsData);
    renderTop4HistoryChart(root.querySelector('#chart-top4-history'), raceData);
    return;
  }

  const pred = preview.prediction;
  const stakes = preview.stakes;
  const form = preview.form_comparison || {};

  // Non-Premier League next fixture (Cup or Champions League): keep at top, add next PL match below
  if (!preview.is_pl) {
    const kickoffLocal = fmtLocalKickoff(fx.kickoff_time);
    const fixtureTitle = `${fx.home_team} vs ${fx.away_team}`;
    const subParts = [
      fx.competition,
      fx.round || (fx.matchday ? `Matchday ${fx.matchday}` : null),
      fx.stadium || fx.venue,
    ].filter(Boolean);
    const plFx = preview.next_pl_fixture;

    root.innerHTML = `
      <div class="section-header">
        <h1>Matches</h1>
        <p>Next Liverpool fixture, upcoming Premier League outlook, squad availability, expected points, Top-4 race, and model scorecard.</p>
      </div>

      ${jumpNavHtml}

      ${renderStaleBanner(preview.stale, preview.stale_since, preview.stale_reason)}

      <div id="sec-next-match" style="scroll-margin-top:112px;">
        <section class="match-hero-card">
          <div class="pl-section-eyebrow">Next match</div>
          <div class="match-hero-badges">
            <span class="comp-tag comp-${escapeHtml(fx.competition_code)}">${escapeHtml(fx.competition_code)}</span>
            <span class="venue-tag venue-${escapeHtml(fx.lfc_venue)}">${escapeHtml(fx.venue)}</span>
            <span class="match-hero-sub">${escapeHtml(subParts.join(' · '))}</span>
          </div>
          <h2 class="match-hero-title">${escapeHtml(fixtureTitle)}</h2>
          <div class="match-hero-kickoff">${escapeHtml(kickoffLocal)} <span class="kickoff-tz-note">(your local time)</span></div>
          <div class="info-box" style="margin:16px 0 0;">
            <strong>League-only model:</strong> ${escapeHtml(preview.model_note || 'The prediction model covers Premier League matches only.')}
          </div>
        </section>

        ${plFx ? renderPlPreviewBlocks(plFx, pred, stakes, form, { isSecondary: true }) : ''}
      </div>

      <section class="dashboard-section" id="sec-absences" style="margin-bottom:24px;">
        ${renderAbsencesSection(preview.absences)}
      </section>

      ${renderExpectedPointsSection(xptsData)}
      ${renderTop4RaceSection(raceData)}
      ${renderScorecardSection(scorecardData)}
    `;

    if (plFx && pred) {
      renderWdlBar(root.querySelector('#preview-wdl-bar'), pred, plFx, { compact: false });
    }
    if (plFx && preview.scorelines?.length) {
      renderScorelinesChart(root.querySelector('#preview-scorelines'), preview.scorelines, plFx);
    }
    renderExpectedPointsChart(root.querySelector('#chart-cum-xpts'), xptsData);
    renderTop4HistoryChart(root.querySelector('#chart-top4-history'), raceData);
  } else {
    root.innerHTML = `
      <div class="section-header">
        <h1>Matches</h1>
        <p>Pre-match outlook, Poisson scorelines, recent xG form, absences, Top-4 stakes, expected points, Top-4 race, and model scorecard.</p>
      </div>

      ${jumpNavHtml}

      ${renderStaleBanner(preview.stale, preview.stale_since, preview.stale_reason)}

      <div id="sec-next-match" style="scroll-margin-top:112px;">
        ${renderPlPreviewBlocks(fx, pred, stakes, form, { isSecondary: false })}
      </div>

      <section class="dashboard-section" id="sec-absences" style="margin-bottom:24px;">
        ${renderAbsencesSection(preview.absences)}
      </section>

      ${renderExpectedPointsSection(xptsData)}
      ${renderTop4RaceSection(raceData)}
      ${renderScorecardSection(scorecardData)}
    `;

    if (pred) {
      renderWdlBar(root.querySelector('#preview-wdl-bar'), pred, fx, { compact: false });
    }
    if (preview.scorelines?.length) {
      renderScorelinesChart(root.querySelector('#preview-scorelines'), preview.scorelines, fx);
    }
    renderExpectedPointsChart(root.querySelector('#chart-cum-xpts'), xptsData);
    renderTop4HistoryChart(root.querySelector('#chart-top4-history'), raceData);
  }

  // Smooth jump nav buttons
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
