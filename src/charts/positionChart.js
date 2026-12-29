/**
 * positionChart.js — Premier League table position progression (1st at top, 20th at bottom).
 */

import * as d3 from 'd3';
import { hideTooltip, showTooltip } from '../lib/formatters.js';

export function renderPositionChart(container, plMatches) {
  container.innerHTML = '';
  const played = (plMatches || []).filter(
    (m) => m.competition_code === 'PL' && m.status === 'FINISHED' && m.table_position
  );
  if (!played.length) {
    container.innerHTML = '<p class="chart-note">Table position history builds once Premier League matches complete.</p>';
    return;
  }

  const isCompact = (container.clientWidth || 900) < 580;
  const width = isCompact ? 460 : 920;
  const height = isCompact ? 210 : 225;
  const margin = { top: 18, right: isCompact ? 18 : 36, bottom: 34, left: isCompact ? 34 : 42 };
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;

  const svg = d3
    .select(container)
    .append('svg')
    .attr('viewBox', `0 0 ${width} ${height}`)
    .attr('preserveAspectRatio', 'xMidYMid meet')
    .attr('role', 'img')
    .attr('aria-label', 'Liverpool Premier League table position by matchday');

  const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);

  const maxRank = Math.max(8, (d3.max(played, (d) => d.table_position) || 6) + 2);
  const x = d3.scaleLinear().domain([1, Math.max(played.length, 15)]).range([0, innerW]);
  const y = d3.scaleLinear().domain([1, Math.min(20, maxRank)]).range([0, innerH]);

  // Shaded Top 4 Champions League qualification zone
  g.append('rect')
    .attr('x', 0)
    .attr('y', y(1) - 4)
    .attr('width', innerW)
    .attr('height', Math.max(0, y(4.5) - (y(1) - 4)))
    .attr('fill', 'rgba(0, 178, 169, 0.09)');

  // Subtle dashed Top 4 cutoff line
  g.append('line')
    .attr('x1', 0)
    .attr('x2', innerW)
    .attr('y1', y(4.5))
    .attr('y2', y(4.5))
    .attr('stroke', '#00b2a9')
    .attr('stroke-width', 1)
    .attr('stroke-dasharray', '4,3')
    .attr('opacity', 0.65);

  // Place zone legend cleanly in top margin so the rank line never crosses over it
  const legendLabel = 'UCL TOP 4 ZONE';
  g.append('rect')
    .attr('x', innerW - (isCompact ? 104 : 108))
    .attr('y', -14)
    .attr('width', 10)
    .attr('height', 8)
    .attr('rx', 1.5)
    .attr('fill', 'rgba(0, 178, 169, 0.35)')
    .attr('stroke', '#00b2a9')
    .attr('stroke-width', 0.8);

  g.append('text')
    .attr('x', innerW)
    .attr('y', -7)
    .attr('text-anchor', 'end')
    .attr('font-size', isCompact ? '10.5px' : '10px')
    .attr('font-weight', '700')
    .attr('fill', '#00857e')
    .text(legendLabel);

  const yTicks = [1, 2, 4, 6, 8, 10, 15, 20].filter((t) => t <= Math.min(20, maxRank));
  g.append('g')
    .selectAll('line')
    .data(yTicks)
    .join('line')
    .attr('x1', 0)
    .attr('x2', innerW)
    .attr('y1', (d) => y(d))
    .attr('y2', (d) => y(d))
    .attr('stroke', '#e5e7eb')
    .attr('stroke-dasharray', '2,3');

  g.append('g')
    .call(
      d3
        .axisLeft(y)
        .tickValues(yTicks)
        .tickFormat((d) => `#${d}`)
        .tickSize(0)
    )
    .call((a) => a.select('.domain').remove())
    .selectAll('text')
    .attr('fill', '#64748b')
    .attr('font-size', isCompact ? '12px' : '11.5px')
    .attr('dx', '-5');

  g.append('g')
    .attr('transform', `translate(0,${innerH})`)
    .call(d3.axisBottom(x).ticks(isCompact ? 6 : Math.min(12, played.length)).tickFormat((d) => `M${d}`).tickSize(0))
    .call((a) => a.select('.domain').attr('stroke', '#cbd5e1'))
    .selectAll('text')
    .attr('fill', '#64748b')
    .attr('font-size', isCompact ? '12px' : '11.5px')
    .attr('dy', '10');

  const line = d3
    .line()
    .x((d, i) => x(d.pl_game_number || i + 1))
    .y((d) => y(d.table_position));

  g.append('path')
    .datum(played)
    .attr('d', line)
    .attr('fill', 'none')
    .attr('stroke', '#c8102e')
    .attr('stroke-width', 2.8)
    .attr('stroke-linejoin', 'round');

  g.selectAll('.pos-dot')
    .data(played)
    .join('circle')
    .attr('class', 'pos-dot')
    .attr('cx', (d, i) => x(d.pl_game_number || i + 1))
    .attr('cy', (d) => y(d.table_position))
    .attr('r', 4.2)
    .attr('fill', '#c8102e')
    .attr('stroke', '#fff')
    .attr('stroke-width', 1.5)
    .style('cursor', 'pointer')
    .on('mousemove', (event, d) => {
      showTooltip(event, `Matchday ${d.matchday}: #${d.table_position}`, [
        `${d.result} ${d.gf}-${d.ga} vs ${d.opponent} (${d.venue})`,
        `Cumulative points: ${d.cum_points}`,
      ]);
    })
    .on('mouseleave', hideTooltip);
}
