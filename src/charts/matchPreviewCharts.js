/**
 * matchPreviewCharts.js — Responsive D3.js v7 SVG visualizations for E2 (Next-match preview).
 *
 * Charts:
 *   - renderWdlBar: Win / Draw / Loss stacked horizontal probability bar (full & compact teaser modes)
 *   - renderScorelinesChart: Top most-likely Poisson scorelines horizontal bar chart
 *   - renderStakesChart: Conditional Top-4 odds (Win / Draw / Loss) vs current headline baseline
 */

import * as d3 from 'd3';
import { escapeHtml, fmtSigned, hideTooltip, showTooltip } from '../lib/formatters.js';

/**
 * Render Liverpool Win / Draw / Opponent Win stacked horizontal bar as responsive SVG.
 */
export function renderWdlBar(container, prediction, fixture, options = {}) {
  if (!container || !prediction) return;
  container.innerHTML = '';

  const compact = Boolean(options.compact);
  const opp = fixture?.opponent || 'Opponent';
  const segments = [
    {
      key: 'win',
      label: 'Liverpool win',
      shortLabel: 'LFC',
      pct: Number(prediction.lfc_win_pct || 0),
      color: '#c8102e',
    },
    {
      key: 'draw',
      label: 'Draw',
      shortLabel: 'Draw',
      pct: Number(prediction.lfc_draw_pct || 0),
      color: '#94a3b8',
    },
    {
      key: 'loss',
      label: `${opp} win`,
      shortLabel: opp,
      pct: Number(prediction.lfc_loss_pct || 0),
      color: '#334155',
    },
  ];

  const width = compact ? 760 : 760;
  const barY = 2;
  const barH = compact ? 28 : 34;
  const height = barH + 4;

  // Clean non-colliding flex legend above the SVG bar
  const legend = document.createElement('div');
  legend.className = `wdl-legend${compact ? ' is-compact' : ''}`;
  legend.innerHTML = segments
    .map(
      (s) => `
      <span class="wdl-legend-item wdl-key-${s.key}">
        <span class="wdl-swatch" style="background:${s.color};" aria-hidden="true"></span>
        <span class="wdl-legend-label">${escapeHtml(s.label)}</span>
        <strong>${s.pct.toFixed(1)}%</strong>
      </span>
    `
    )
    .join('');
  container.appendChild(legend);

  const svg = d3
    .select(container)
    .append('svg')
    .attr('viewBox', `0 0 ${width} ${height}`)
    .attr('preserveAspectRatio', 'xMidYMid meet')
    .attr('role', 'img')
    .attr(
      'aria-label',
      `Match win draw loss odds: Liverpool ${segments[0].pct}%, Draw ${segments[1].pct}%, ${opp} ${segments[2].pct}%`
    );

  const x = d3.scaleLinear().domain([0, 100]).range([0, width]);

  // Clip rounded corners on the outer stacked bar
  const clipId = `wdl-clip-${Math.random().toString(36).slice(2, 9)}`;
  svg
    .append('defs')
    .append('clipPath')
    .attr('id', clipId)
    .append('rect')
    .attr('x', 0)
    .attr('y', barY)
    .attr('width', width)
    .attr('height', barH)
    .attr('rx', 6);

  let cursor = 0;
  const positioned = segments.map((s) => {
    const start = cursor;
    cursor += s.pct;
    return { ...s, start, end: cursor };
  });

  const barGroup = svg.append('g').attr('clip-path', `url(#${clipId})`);

  barGroup
    .selectAll('rect')
    .data(positioned)
    .join('rect')
    .attr('x', (d) => x(d.start))
    .attr('y', barY)
    .attr('width', (d) => Math.max(0, x(d.end) - x(d.start)))
    .attr('height', barH)
    .attr('fill', (d) => d.color)
    .style('cursor', 'pointer')
    .on('mousemove', (event, d) => {
      showTooltip(event, d.label, [
        `Probability: ${d.pct.toFixed(1)}%`,
        `Expected goals: ${fixture?.home_team || 'Home'} ${prediction.expected_goals_home.toFixed(2)} – ${prediction.expected_goals_away.toFixed(2)} ${fixture?.away_team || 'Away'}`,
      ]);
    })
    .on('mouseleave', hideTooltip);

  // Thin white dividers between segments
  barGroup
    .selectAll('line.wdl-div')
    .data(positioned.slice(1))
    .join('line')
    .attr('x1', (d) => x(d.start))
    .attr('x2', (d) => x(d.start))
    .attr('y1', barY)
    .attr('y2', barY + barH)
    .attr('stroke', '#ffffff')
    .attr('stroke-width', 1.75);

  // Percentage labels inside bar segments wide enough to fit cleanly
  svg
    .selectAll('text.wdl-in-label')
    .data(positioned.filter((d) => d.pct >= 11))
    .join('text')
    .attr('x', (d) => x(d.start + d.pct / 2))
    .attr('y', barY + barH / 2 + 4.5)
    .attr('text-anchor', 'middle')
    .attr('font-size', compact ? 12 : 12.5)
    .attr('font-weight', 700)
    .attr('fill', '#ffffff')
    .style('pointer-events', 'none')
    .text((d) => `${d.pct.toFixed(1)}%`);
}

/**
 * Render top most-likely exact scorelines as a responsive D3 horizontal bar chart.
 */
export function renderScorelinesChart(container, scorelines, fixture) {
  if (!container || !scorelines?.length) return;
  container.innerHTML = '';

  const width = 440;
  const rowH = 34;
  const margin = { top: 8, right: 56, bottom: 10, left: 62 };
  const height = margin.top + margin.bottom + scorelines.length * rowH;
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;

  const svg = d3
    .select(container)
    .append('svg')
    .attr('viewBox', `0 0 ${width} ${height}`)
    .attr('preserveAspectRatio', 'xMidYMid meet')
    .attr('role', 'img')
    .attr('aria-label', 'Most likely exact scorelines');

  const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);

  const maxPct = Math.max(d3.max(scorelines, (d) => d.probability_pct) || 12, 10);
  const x = d3.scaleLinear().domain([0, maxPct * 1.12]).range([0, innerW]);
  const y = d3
    .scaleBand()
    .domain(scorelines.map((d) => d.score_home_away))
    .range([0, innerH])
    .padding(0.28);

  const colorOf = (outcome) => (outcome === 'W' ? '#c8102e' : outcome === 'D' ? '#94a3b8' : '#334155');
  const outcomeWord = (outcome) =>
    outcome === 'W' ? 'Liverpool win' : outcome === 'D' ? 'Draw' : `${fixture?.opponent || 'Opponent'} win`;

  // Background track bars
  g.selectAll('rect.track')
    .data(scorelines)
    .join('rect')
    .attr('x', 0)
    .attr('y', (d) => y(d.score_home_away))
    .attr('width', innerW)
    .attr('height', y.bandwidth())
    .attr('rx', 4)
    .attr('fill', '#f1f5f9');

  // Value bars
  g.selectAll('rect.val')
    .data(scorelines)
    .join('rect')
    .attr('x', 0)
    .attr('y', (d) => y(d.score_home_away))
    .attr('width', (d) => Math.max(4, x(d.probability_pct)))
    .attr('height', y.bandwidth())
    .attr('rx', 4)
    .attr('fill', (d) => colorOf(d.outcome))
    .attr('opacity', 0.9)
    .style('cursor', 'pointer')
    .on('mousemove', (event, d) => {
      const home = fixture?.home_team || 'Home';
      const away = fixture?.away_team || 'Away';
      showTooltip(event, `${home} ${d.home_goals}–${d.away_goals} ${away}`, [
        `Outcome: ${outcomeWord(d.outcome)}`,
        `Exact scoreline probability: ${d.probability_pct.toFixed(1)}%`,
      ]);
    })
    .on('mouseleave', hideTooltip);

  // Scoreline labels on the left
  g.selectAll('text.score-lbl')
    .data(scorelines)
    .join('text')
    .attr('x', -10)
    .attr('y', (d) => y(d.score_home_away) + y.bandwidth() / 2 + 4.5)
    .attr('text-anchor', 'end')
    .attr('font-family', "'Roboto Slab', Georgia, serif")
    .attr('font-size', 13)
    .attr('font-weight', 700)
    .attr('fill', '#111827')
    .text((d) => d.score_home_away);

  // Percentage labels on the right
  g.selectAll('text.pct-lbl')
    .data(scorelines)
    .join('text')
    .attr('x', (d) => x(d.probability_pct) + 8)
    .attr('y', (d) => y(d.score_home_away) + y.bandwidth() / 2 + 4)
    .attr('font-size', 12)
    .attr('font-weight', 700)
    .attr('fill', '#334155')
    .text((d) => `${d.probability_pct.toFixed(1)}%`);
}

/**
 * Render "What is at stake" Top-4 odds comparison chart (Win / Draw / Loss vs current headline odds).
 */
export function renderStakesChart(container, stakes) {
  if (!container || !stakes) return;
  container.innerHTML = '';

  const rows = [
    {
      label: 'Win',
      val: stakes.top4_if_win,
      swing: stakes.win_swing,
      trials: stakes.trials_win,
      color: '#16a34a',
    },
    {
      label: 'Draw',
      val: stakes.top4_if_draw,
      swing: stakes.draw_swing,
      trials: stakes.trials_draw,
      color: '#64748b',
    },
    {
      label: 'Loss',
      val: stakes.top4_if_loss,
      swing: stakes.loss_swing,
      trials: stakes.trials_loss,
      color: '#c8102e',
    },
  ].filter((r) => r.val !== null && r.val !== undefined);

  if (!rows.length) return;

  const headline = Number(stakes.headline_top4_pct || 0);
  const width = 440;
  const margin = { top: 26, right: 86, bottom: 24, left: 52 };
  const height = 166;
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;

  const svg = d3
    .select(container)
    .append('svg')
    .attr('viewBox', `0 0 ${width} ${height}`)
    .attr('preserveAspectRatio', 'xMidYMid meet')
    .attr('role', 'img')
    .attr('aria-label', 'Top-4 odds after win, draw, or loss');

  const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);

  const x = d3.scaleLinear().domain([0, 100]).range([0, innerW]);
  const y = d3
    .scaleBand()
    .domain(rows.map((r) => r.label))
    .range([0, innerH])
    .padding(0.32);

  // Subtle grid ticks
  g.append('g')
    .attr('transform', `translate(0,${innerH})`)
    .call(d3.axisBottom(x).ticks(5).tickFormat((d) => `${d}%`).tickSize(-innerH))
    .call((ax) => ax.select('.domain').remove())
    .call((ax) => ax.selectAll('.tick line').attr('stroke', '#e5e7eb').attr('stroke-dasharray', '2,2'))
    .call((ax) => ax.selectAll('.tick text').attr('fill', '#64748b').attr('font-size', 10.5));

  // Bars
  g.selectAll('rect.stake-bar')
    .data(rows)
    .join('rect')
    .attr('x', 0)
    .attr('y', (d) => y(d.label))
    .attr('width', (d) => Math.max(4, x(d.val)))
    .attr('height', y.bandwidth())
    .attr('rx', 4)
    .attr('fill', (d) => d.color)
    .attr('opacity', 0.85)
    .style('cursor', 'pointer')
    .on('mousemove', (event, d) => {
      showTooltip(event, `Top-4 odds after a ${d.label.toLowerCase()}`, [
        `Top-4 probability: ${d.val.toFixed(1)}% (${fmtSigned(d.swing, 1)} pts vs current)`,
        `Based on ${Number(d.trials || 0).toLocaleString()} of ${Number(stakes.trials || 3000).toLocaleString()} simulations`,
      ]);
    })
    .on('mouseleave', hideTooltip);

  // Current headline Top-4 dashed reference line
  const bx = x(headline);
  g.append('line')
    .attr('x1', bx)
    .attr('x2', bx)
    .attr('y1', -6)
    .attr('y2', innerH + 2)
    .attr('stroke', '#111827')
    .attr('stroke-width', 1.6)
    .attr('stroke-dasharray', '4,3');

  g.append('text')
    .attr('x', bx)
    .attr('y', -11)
    .attr('text-anchor', 'middle')
    .attr('font-size', 10.5)
    .attr('font-weight', 700)
    .attr('fill', '#111827')
    .text(`Now ${headline.toFixed(1)}%`);

  // Left labels
  g.selectAll('text.stake-lbl')
    .data(rows)
    .join('text')
    .attr('x', -10)
    .attr('y', (d) => y(d.label) + y.bandwidth() / 2 + 4)
    .attr('text-anchor', 'end')
    .attr('font-size', 12)
    .attr('font-weight', 700)
    .attr('fill', '#1f2937')
    .text((d) => d.label);

  // Right value + swing labels
  g.selectAll('text.stake-val')
    .data(rows)
    .join('text')
    .attr('x', (d) => x(d.val) + 7)
    .attr('y', (d) => y(d.label) + y.bandwidth() / 2 + 4)
    .attr('font-size', 11.5)
    .attr('font-weight', 700)
    .attr('fill', '#1f2937')
    .text((d) => `${d.val.toFixed(1)}% (${fmtSigned(d.swing, 1)})`);
}
