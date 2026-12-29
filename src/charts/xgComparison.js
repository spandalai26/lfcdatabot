/**
 * xgComparison.js — Cumulative Actual Goals vs Expected Goals (xG / xGA) dual-line chart (D3 SVG).
 */

import * as d3 from 'd3';
import { hideTooltip, showTooltip } from '../lib/formatters.js';

export function renderXgComparison(
  container,
  { plMatches, actualKey = 'cum_gf', expectedKey = 'cum_xg', actualLabel = 'Goals scored', expectedLabel = 'Expected goals (xG)', primaryColor = '#c8102e' }
) {
  container.innerHTML = '';
  const played = (plMatches || []).filter((m) => m.competition_code === 'PL' && m.status === 'FINISHED');
  if (!played.length) return;

  const isCompact = (container.clientWidth || 450) < 420;
  const width = isCompact ? 380 : 450;
  const height = isCompact ? 225 : 240;
  const margin = { top: 20, right: 56, bottom: 34, left: 36 };
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;

  const svg = d3
    .select(container)
    .append('svg')
    .attr('viewBox', `0 0 ${width} ${height}`)
    .attr('preserveAspectRatio', 'xMidYMid meet')
    .attr('role', 'img')
    .attr('aria-label', `${actualLabel} vs ${expectedLabel}`);

  const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);

  const x = d3.scaleLinear().domain([1, Math.max(played.length, 10)]).range([0, innerW]);
  const maxVal = Math.max(
    d3.max(played, (d) => Math.max(d[actualKey] || 0, d[expectedKey] || 0)) || 10,
    8
  );
  const y = d3.scaleLinear().domain([0, Math.ceil(maxVal / 5) * 5 + 2]).range([innerH, 0]);

  g.append('g')
    .selectAll('line')
    .data(y.ticks(5))
    .join('line')
    .attr('x1', 0)
    .attr('x2', innerW)
    .attr('y1', (d) => y(d))
    .attr('y2', (d) => y(d))
    .attr('stroke', '#e5e7eb')
    .attr('stroke-dasharray', '2,3');

  g.append('g')
    .call(d3.axisLeft(y).ticks(5).tickSize(0))
    .call((a) => a.select('.domain').remove())
    .selectAll('text')
    .attr('fill', '#64748b')
    .attr('font-size', '10.5px');

  g.append('g')
    .attr('transform', `translate(0,${innerH})`)
    .call(d3.axisBottom(x).ticks(Math.min(8, played.length)).tickFormat((d) => `M${d}`).tickSize(0))
    .call((a) => a.select('.domain').attr('stroke', '#cbd5e1'))
    .selectAll('text')
    .attr('fill', '#64748b')
    .attr('font-size', '10.5px')
    .attr('dy', '9');

  // Subtle shaded difference area between actual & expected
  const area = d3
    .area()
    .x((d, i) => x(d.pl_game_number || i + 1))
    .y0((d) => y(d[expectedKey] || 0))
    .y1((d) => y(d[actualKey] || 0));

  g.append('path')
    .datum(played)
    .attr('d', area)
    .attr('fill', primaryColor)
    .attr('opacity', 0.1);

  const lineExpected = d3
    .line()
    .x((d, i) => x(d.pl_game_number || i + 1))
    .y((d) => y(d[expectedKey] || 0));

  const lineActual = d3
    .line()
    .x((d, i) => x(d.pl_game_number || i + 1))
    .y((d) => y(d[actualKey] || 0));

  g.append('path')
    .datum(played)
    .attr('d', lineExpected)
    .attr('fill', 'none')
    .attr('stroke', '#64748b')
    .attr('stroke-width', 2)
    .attr('stroke-dasharray', '4,3');

  g.append('path')
    .datum(played)
    .attr('d', lineActual)
    .attr('fill', 'none')
    .attr('stroke', primaryColor)
    .attr('stroke-width', 2.8);

  // Interactive hover dots on actual line
  g.selectAll('.xg-dot')
    .data(played)
    .join('circle')
    .attr('cx', (d, i) => x(d.pl_game_number || i + 1))
    .attr('cy', (d) => y(d[actualKey] || 0))
    .attr('r', 3.5)
    .attr('fill', primaryColor)
    .attr('stroke', '#fff')
    .attr('stroke-width', 1.2)
    .style('cursor', 'pointer')
    .on('mousemove', (event, d) => {
      const diff = Number(d[actualKey] || 0) - Number(d[expectedKey] || 0);
      showTooltip(event, `MD ${d.matchday} vs ${d.opponent}`, [
        `${actualLabel}: ${d[actualKey]}`,
        `${expectedLabel}: ${Number(d[expectedKey]).toFixed(1)} (${diff >= 0 ? '+' : ''}${diff.toFixed(1)})`,
      ]);
    })
    .on('mouseleave', hideTooltip);

  const last = played[played.length - 1];
  const lx = x(last.pl_game_number || played.length) + 6;
  const yAct = y(last[actualKey] || 0);
  let yExp = y(last[expectedKey] || 0);
  if (Math.abs(yAct - yExp) < 13) yExp = yAct + (yExp >= yAct ? 13 : -13);

  g.append('text')
    .attr('x', lx)
    .attr('y', yAct + 3)
    .attr('font-size', '11px')
    .attr('font-weight', '700')
    .attr('fill', primaryColor)
    .text(`Act ${last[actualKey]}`);

  g.append('text')
    .attr('x', lx)
    .attr('y', yExp + 3)
    .attr('font-size', '10.5px')
    .attr('font-weight', '600')
    .attr('fill', '#64748b')
    .text(`xG ${Number(last[expectedKey]).toFixed(1)}`);
}
