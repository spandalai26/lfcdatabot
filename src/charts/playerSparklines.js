/**
 * playerSparklines.js — Small-multiples rolling xGI sparklines (D3 SVG).
 * Mirrors dodgersdata.bot's rolling 100 PA xwOBA small-multiples grid.
 */

import * as d3 from 'd3';
import { escapeHtml, hideTooltip, showTooltip } from '../lib/formatters.js';

export function renderPlayerSparklines(container, formData) {
  container.innerHTML = '';
  const players = formData?.players || [];
  const benchmark = formData?.benchmark_xgi ?? 0.42;
  if (!players.length) {
    container.innerHTML = '<p class="chart-note">Rolling xGI sparklines populate once match histories are available.</p>';
    return;
  }

  const grid = document.createElement('div');
  grid.className = 'sparkline-grid';
  container.appendChild(grid);

  const yMax = Math.max(1.2, d3.max(players, (p) => d3.max(p.values || [], (v) => v.xgi)) || 1.2);

  players.forEach((p) => {
    const card = document.createElement('div');
    card.className = 'spark-card';
    const arrow = p.trend === 'up' ? '▲' : '▼';
    card.innerHTML = `
      <div class="spark-head">
        <span class="spark-name">${escapeHtml(p.web_name)}</span>
        <span class="spark-val ${p.trend}">${arrow} ${Number(p.latest_xgi).toFixed(2)}</span>
      </div>
      <div class="spark-meta">${escapeHtml(p.position)} · ${Number(p.season_xgi_90).toFixed(2)} xGI/90</div>
      <div class="spark-svg"></div>
    `;
    grid.appendChild(card);

    const mount = card.querySelector('.spark-svg');
    const width = 200;
    const height = 66;
    const margin = { top: 6, right: 6, bottom: 6, left: 6 };
    const iw = width - margin.left - margin.right;
    const ih = height - margin.top - margin.bottom;

    const svg = d3.select(mount).append('svg').attr('viewBox', `0 0 ${width} ${height}`);
    const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);

    const vals = p.values || [];
    const x = d3.scaleLinear().domain([1, Math.max(2, vals.length)]).range([0, iw]);
    const y = d3.scaleLinear().domain([0, yMax]).range([ih, 0]);

    // Dashed Premier League average benchmark line
    g.append('line')
      .attr('x1', 0)
      .attr('x2', iw)
      .attr('y1', y(benchmark))
      .attr('y2', y(benchmark))
      .attr('stroke', '#cbd5e1')
      .attr('stroke-dasharray', '3,3');

    const strokeColor = p.trend === 'up' ? '#c8102e' : '#475569';

    const area = d3
      .area()
      .x((d) => x(d.match))
      .y0(ih)
      .y1((d) => y(d.xgi))
      .curve(d3.curveMonotoneX);

    const line = d3
      .line()
      .x((d) => x(d.match))
      .y((d) => y(d.xgi))
      .curve(d3.curveMonotoneX);

    g.append('path').datum(vals).attr('d', area).attr('fill', strokeColor).attr('opacity', 0.1);
    g.append('path')
      .datum(vals)
      .attr('d', line)
      .attr('fill', 'none')
      .attr('stroke', strokeColor)
      .attr('stroke-width', 2.2);

    const last = vals[vals.length - 1];
    if (last) {
      g.append('circle')
        .attr('cx', x(last.match))
        .attr('cy', y(last.xgi))
        .attr('r', 3.3)
        .attr('fill', strokeColor);
    }

    // Hover hitbox for sparkline details
    g.append('rect')
      .attr('width', iw)
      .attr('height', ih)
      .attr('fill', 'transparent')
      .style('cursor', 'pointer')
      .on('mousemove', (event) => {
        showTooltip(event, `${p.name} (${p.position})`, [
          `Latest rolling xGI: ${Number(p.latest_xgi).toFixed(2)}`,
          `Season xGI/90: ${Number(p.season_xgi_90).toFixed(2)} · PL avg: ${benchmark}`,
        ]);
      })
      .on('mouseleave', hideTooltip);
  });
}
