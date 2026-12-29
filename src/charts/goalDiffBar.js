/**
 * goalDiffBar.js — Per-match Goal Differential diverging bar chart (D3 SVG).
 * Mirrors dodgersdata.bot's "Wins, losses and run differential" chart.
 */

import * as d3 from 'd3';
import { fmtShortDate, hideTooltip, showTooltip } from '../lib/formatters.js';

export function renderGoalDiffBar(container, plMatches) {
  container.innerHTML = '';
  const played = (plMatches || []).filter((m) => m.competition_code === 'PL' && m.status === 'FINISHED');
  if (!played.length) {
    container.innerHTML = '<p class="chart-note">No completed Premier League matches yet.</p>';
    return;
  }

  const isCompact = (container.clientWidth || 900) < 580;
  const width = isCompact ? 460 : 920;
  const height = isCompact ? 220 : 250;
  const margin = { top: 20, right: 12, bottom: 34, left: isCompact ? 34 : 40 };
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;

  const svg = d3
    .select(container)
    .append('svg')
    .attr('viewBox', `0 0 ${width} ${height}`)
    .attr('preserveAspectRatio', 'xMidYMid meet')
    .attr('role', 'img')
    .attr('aria-label', 'Liverpool Premier League per-match goal differential');

  const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);

  const maxAbs = Math.max(3, d3.max(played, (d) => Math.abs(d.gd || 0)) || 3);
  const x = d3
    .scaleBand()
    .domain(d3.range(1, Math.max(played.length, 15) + 1))
    .range([0, innerW])
    .padding(0.24);

  const y = d3.scaleLinear().domain([-maxAbs - 0.5, maxAbs + 0.5]).range([innerH, 0]);

  // Subtle horizontal gridlines
  const yTicks = d3.range(-maxAbs, maxAbs + 1, 1);
  g.append('g')
    .selectAll('line')
    .data(yTicks)
    .join('line')
    .attr('x1', 0)
    .attr('x2', innerW)
    .attr('y1', (d) => y(d))
    .attr('y2', (d) => y(d))
    .attr('stroke', (d) => (d === 0 ? '#64748b' : '#e5e7eb'))
    .attr('stroke-width', (d) => (d === 0 ? 1.4 : 1))
    .attr('stroke-dasharray', (d) => (d === 0 ? null : '2,3'));

  // Y axis
  g.append('g')
    .call(
      d3
        .axisLeft(y)
        .tickValues(yTicks)
        .tickFormat((d) => (d > 0 ? `+${d}` : `${d}`))
        .tickSize(0)
    )
    .call((axis) => axis.select('.domain').remove())
    .selectAll('text')
    .attr('fill', '#64748b')
    .attr('font-size', isCompact ? '12px' : '11.5px')
    .attr('dx', '-4');

  // X axis (matchday numbers)
  const tickStep = isCompact ? (played.length > 14 ? 3 : 2) : (played.length > 22 ? 2 : 1);
  g.append('g')
    .attr('transform', `translate(0,${innerH})`)
    .call(
      d3
        .axisBottom(x)
        .tickValues(x.domain().filter((d) => d % tickStep === 0 || d === 1))
        .tickFormat((d) => `M${d}`)
        .tickSize(0)
    )
    .call((axis) => axis.select('.domain').remove())
    .selectAll('text')
    .attr('fill', '#64748b')
    .attr('font-size', isCompact ? '11.5px' : '11px')
    .attr('dy', '10');

  // Diverging bars for wins/losses + crisp amber marker for draws
  const groups = g
    .selectAll('.gd-item')
    .data(played)
    .join('g')
    .attr('class', 'gd-item')
    .style('cursor', 'pointer')
    .on('mousemove', (event, d) => {
      const score = `${d.gf}-${d.ga}`;
      const gdStr = d.gd > 0 ? `+${d.gd}` : `${d.gd}`;
      showTooltip(event, `MD ${d.matchday}: ${d.home_away === 'H' ? 'vs' : '@'} ${d.opponent} (${d.result})`, [
        `Score: ${score} (GD ${gdStr}) · ${fmtShortDate(d.date)}`,
        d.xg !== null ? `xG: ${Number(d.xg).toFixed(2)} – ${Number(d.xga).toFixed(2)}` : '',
      ].filter(Boolean));
    })
    .on('mouseleave', hideTooltip);

  groups
    .filter((d) => d.gd !== 0)
    .append('rect')
    .attr('x', (d) => x(d.pl_game_number || d.matchday))
    .attr('width', x.bandwidth())
    .attr('y', (d) => (d.gd > 0 ? y(d.gd) : y(0)))
    .attr('height', (d) => Math.max(2, Math.abs(y(d.gd) - y(0))))
    .attr('rx', 2.5)
    .attr('fill', (d) => (d.gd > 0 ? '#16a34a' : '#dc2626'));

  groups
    .filter((d) => d.gd === 0)
    .append('circle')
    .attr('cx', (d) => (x(d.pl_game_number || d.matchday) || 0) + x.bandwidth() / 2)
    .attr('cy', y(0))
    .attr('r', Math.min(7, x.bandwidth() / 2.6))
    .attr('fill', '#94a3b8')
    .attr('stroke', '#ffffff')
    .attr('stroke-width', 1.5);

  // Subtle score label above/below bars when bars are wide enough
  if (!isCompact && played.length <= 24) {
    groups
      .append('text')
      .attr('x', (d) => (x(d.pl_game_number || d.matchday) || 0) + x.bandwidth() / 2)
      .attr('y', (d) => (d.gd > 0 ? y(d.gd) - 5 : d.gd < 0 ? y(d.gd) + 13 : y(0) - 10))
      .attr('text-anchor', 'middle')
      .attr('font-size', '10px')
      .attr('font-weight', '600')
      .attr('fill', (d) => (d.gd > 0 ? '#15803d' : d.gd < 0 ? '#b91c1c' : '#64748b'))
      .text((d) => `${d.gf}-${d.ga}`);
  }
}
