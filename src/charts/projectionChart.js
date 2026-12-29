/**
 * projectionChart.js — Monte Carlo points distribution histogram & Title odds bars (D3 SVG).
 */

import * as d3 from 'd3';
import { hideTooltip, showTooltip } from '../lib/formatters.js';

export function renderPointsHistogram(container, projData) {
  container.innerHTML = '';
  const bins = projData?.points_histogram || [];
  if (!bins.length) return;

  const isCompact = (container.clientWidth || 460) < 420;
  const width = isCompact ? 380 : 460;
  const height = isCompact ? 220 : 225;
  const margin = { top: 22, right: 14, bottom: 34, left: 36 };
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;

  const svg = d3
    .select(container)
    .append('svg')
    .attr('viewBox', `0 0 ${width} ${height}`)
    .attr('preserveAspectRatio', 'xMidYMid meet')
    .attr('role', 'img')
    .attr('aria-label', 'Projected Liverpool final Premier League points distribution');

  const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);
  const x = d3.scaleBand().domain(bins.map((b) => b.label)).range([0, innerW]).padding(0.18);
  const y = d3.scaleLinear().domain([0, (d3.max(bins, (b) => b.pct) || 15) * 1.18]).range([innerH, 0]);

  g.append('g')
    .selectAll('line')
    .data(y.ticks(4))
    .join('line')
    .attr('x1', 0)
    .attr('x2', innerW)
    .attr('y1', (d) => y(d))
    .attr('y2', (d) => y(d))
    .attr('stroke', '#e5e7eb')
    .attr('stroke-dasharray', '2,3');

  g.append('g')
    .call(d3.axisLeft(y).ticks(4).tickFormat((d) => `${d}%`).tickSize(0))
    .call((a) => a.select('.domain').remove())
    .selectAll('text')
    .attr('fill', '#64748b')
    .attr('font-size', '10px');

  g.append('g')
    .attr('transform', `translate(0,${innerH})`)
    .call(
      d3
        .axisBottom(x)
        .tickValues(bins.filter((_, i) => i % 2 === 0).map((b) => b.label))
        .tickSize(0)
    )
    .call((a) => a.select('.domain').attr('stroke', '#cbd5e1'))
    .selectAll('text')
    .attr('fill', '#64748b')
    .attr('font-size', '10px')
    .attr('dy', '9');

  const p10 = projData.p10_points;
  const p90 = projData.p90_points;

  g.selectAll('rect')
    .data(bins)
    .join('rect')
    .attr('x', (d) => x(d.label))
    .attr('y', (d) => y(d.pct))
    .attr('width', x.bandwidth())
    .attr('height', (d) => Math.max(1, innerH - y(d.pct)))
    .attr('rx', 2)
    .attr('fill', (d) => (d.bin_end >= p10 && d.bin_start <= p90 ? '#c8102e' : '#e2e8f0'))
    .style('cursor', 'pointer')
    .on('mousemove', (event, d) => {
      showTooltip(event, `${d.label} final points`, [`Simulated frequency: ${d.pct}% of ${projData.trials.toLocaleString()} runs`]);
    })
    .on('mouseleave', hideTooltip);

  g.append('text')
    .attr('x', innerW / 2)
    .attr('y', -6)
    .attr('text-anchor', 'middle')
    .attr('font-size', '11px')
    .attr('font-weight', '700')
    .attr('fill', '#c8102e')
    .text(`Projected: ${projData.projected_points} pts (80% range: ${p10}–${p90})`);
}

export function renderTitleOddsChart(container, projData) {
  container.innerHTML = '';
  const contenders = projData?.contenders || [];
  if (!contenders.length) return;

  const isCompact = (container.clientWidth || 460) < 420;
  const width = isCompact ? 380 : 460;
  const height = 225;
  const margin = { top: 14, right: 50, bottom: 24, left: isCompact ? 86 : 100 };
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;

  const svg = d3
    .select(container)
    .append('svg')
    .attr('viewBox', `0 0 ${width} ${height}`)
    .attr('preserveAspectRatio', 'xMidYMid meet')
    .attr('role', 'img')
    .attr('aria-label', 'Premier League title win probability by club');

  const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);
  const y = d3.scaleBand().domain(contenders.map((c) => c.team)).range([0, innerH]).padding(0.28);
  const x = d3.scaleLinear().domain([0, Math.max(50, d3.max(contenders, (c) => c.title_pct) || 60)]).range([0, innerW]);

  g.selectAll('.track')
    .data(contenders)
    .join('rect')
    .attr('x', 0)
    .attr('y', (d) => y(d.team))
    .attr('width', innerW)
    .attr('height', y.bandwidth())
    .attr('rx', 3)
    .attr('fill', '#f1f5f9');

  g.selectAll('.bar')
    .data(contenders)
    .join('rect')
    .attr('x', 0)
    .attr('y', (d) => y(d.team))
    .attr('width', (d) => Math.max(2, x(d.title_pct)))
    .attr('height', y.bandwidth())
    .attr('rx', 3)
    .attr('fill', (d) => (d.is_lfc ? '#c8102e' : '#94a3b8'));

  g.selectAll('.team-lbl')
    .data(contenders)
    .join('text')
    .attr('x', -8)
    .attr('y', (d) => (y(d.team) || 0) + y.bandwidth() / 2 + 4)
    .attr('text-anchor', 'end')
    .attr('font-size', '11.5px')
    .attr('font-weight', (d) => (d.is_lfc ? '700' : '500'))
    .attr('fill', (d) => (d.is_lfc ? '#c8102e' : '#334155'))
    .text((d) => d.team);

  g.selectAll('.pct-lbl')
    .data(contenders)
    .join('text')
    .attr('x', (d) => x(d.title_pct) + 6)
    .attr('y', (d) => (y(d.team) || 0) + y.bandwidth() / 2 + 4)
    .attr('font-size', '11px')
    .attr('font-weight', '700')
    .attr('fill', (d) => (d.is_lfc ? '#c8102e' : '#475569'))
    .text((d) => `${d.title_pct}%`);
}
