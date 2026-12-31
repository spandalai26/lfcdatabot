/**
 * top4HistoryChart.js — Liverpool Top-4 odds over time (D3 responsive inline SVG).
 *
 * Features:
 *   - Plots append-only daily Top-4 probabilities from `top4_race.history`.
 *   - Marks any `model_version` transitions with vertical dashed markers.
 *   - Renders a clean baseline starting-point view when only 1 point has been logged.
 */

import * as d3 from 'd3';
import { fmtShortDate, hideTooltip, showTooltip } from '../lib/formatters.js';

export function renderTop4HistoryChart(container, raceData) {
  if (!container) return;
  container.innerHTML = '';

  const points = (raceData?.history || []).filter(
    (p) => p.lfc_top4_pct !== null && p.lfc_top4_pct !== undefined
  );
  if (!points.length) return;

  const isCompact = (container.clientWidth || 760) < 520;
  const width = isCompact ? 420 : 760;
  const height = isCompact ? 225 : 250;
  const margin = { top: 26, right: isCompact ? 56 : 74, bottom: 34, left: 44 };
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;

  const svg = d3
    .select(container)
    .append('svg')
    .attr('viewBox', `0 0 ${width} ${height}`)
    .attr('preserveAspectRatio', 'xMidYMid meet')
    .attr('role', 'img')
    .attr('aria-label', 'Liverpool Top-4 probability over time');

  const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);

  const parsed = points.map((p, idx) => ({
    ...p,
    idx,
    dt: new Date(`${p.date}T12:00:00Z`),
    val: Number(p.lfc_top4_pct),
  }));

  const y = d3.scaleLinear().domain([0, 100]).range([innerH, 0]);

  // Horizontal gridlines (0, 25, 50, 75, 100%)
  g.append('g')
    .selectAll('line')
    .data([0, 25, 50, 75, 100])
    .join('line')
    .attr('x1', 0)
    .attr('x2', innerW)
    .attr('y1', (d) => y(d))
    .attr('y2', (d) => y(d))
    .attr('stroke', (d) => (d === 50 ? '#cbd5e1' : '#e5e7eb'))
    .attr('stroke-dasharray', (d) => (d === 50 ? '4,3' : '2,3'))
    .attr('stroke-width', (d) => (d === 50 ? 1.2 : 1));

  // Y axis
  g.append('g')
    .call(
      d3
        .axisLeft(y)
        .tickValues([0, 25, 50, 75, 100])
        .tickFormat((d) => `${d}%`)
        .tickSize(0)
    )
    .call((a) => a.select('.domain').remove())
    .selectAll('text')
    .attr('fill', '#64748b')
    .attr('font-size', '11px');

  // Single-point baseline view (Day 1 before next matchday result)
  if (parsed.length === 1) {
    const p0 = parsed[0];
    const cx = innerW * 0.22;
    const cy = y(p0.val);

    // Subtle baseline axis
    g.append('line')
      .attr('x1', 0)
      .attr('x2', innerW)
      .attr('y1', innerH)
      .attr('y2', innerH)
      .attr('stroke', '#cbd5e1');

    // Horizontal guide from starting point across the chart
    g.append('line')
      .attr('x1', cx)
      .attr('x2', innerW)
      .attr('y1', cy)
      .attr('y2', cy)
      .attr('stroke', '#c8102e')
      .attr('stroke-opacity', 0.25)
      .attr('stroke-dasharray', '3,4');

    // Soft halo + starting point dot
    g.append('circle')
      .attr('cx', cx)
      .attr('cy', cy)
      .attr('r', 11)
      .attr('fill', '#c8102e')
      .attr('opacity', 0.14);

    g.append('circle')
      .attr('cx', cx)
      .attr('cy', cy)
      .attr('r', 5.5)
      .attr('fill', '#c8102e')
      .attr('stroke', '#fff')
      .attr('stroke-width', 2)
      .style('cursor', 'pointer')
      .on('mousemove', (event) => {
        showTooltip(event, `Starting point · ${fmtShortDate(p0.date)}`, [
          `Top-4 odds: ${p0.val.toFixed(1)}%`,
          `Table: ${p0.lfc_position}th · ${p0.lfc_points} pts (${p0.lfc_played} played)`,
          `Model: ${p0.model_version || 'current'}`,
        ]);
      })
      .on('mouseleave', hideTooltip);

    g.append('text')
      .attr('x', cx + 14)
      .attr('y', cy - 6)
      .attr('font-family', "'Roboto Slab', Georgia, serif")
      .attr('font-size', isCompact ? '13px' : '14px')
      .attr('font-weight', '700')
      .attr('fill', '#c8102e')
      .text(`${p0.val.toFixed(1)}%`);

    g.append('text')
      .attr('x', cx + 14)
      .attr('y', cy + 12)
      .attr('font-size', isCompact ? '10.5px' : '11.5px')
      .attr('fill', '#64748b')
      .text(`Starting point (${fmtShortDate(p0.date)}) — line builds after each matchday result`);

    g.append('text')
      .attr('x', cx)
      .attr('y', innerH + 18)
      .attr('text-anchor', 'middle')
      .attr('font-size', '11px')
      .attr('fill', '#64748b')
      .text(fmtShortDate(p0.date));
    return;
  }

  // Multi-point time scale
  const extent = d3.extent(parsed, (d) => d.dt);
  const x = d3.scaleTime().domain(extent).range([0, innerW]);

  g.append('g')
    .attr('transform', `translate(0,${innerH})`)
    .call(
      d3
        .axisBottom(x)
        .ticks(isCompact ? 4 : Math.min(8, parsed.length))
        .tickFormat((d) =>
          d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })
        )
        .tickSize(0)
    )
    .call((a) => a.select('.domain').attr('stroke', '#cbd5e1'))
    .selectAll('text')
    .attr('fill', '#64748b')
    .attr('font-size', '11px')
    .attr('dy', '10');

  // Subtle area fill beneath Liverpool's Top-4 odds line
  const area = d3
    .area()
    .x((d) => x(d.dt))
    .y0(innerH)
    .y1((d) => y(d.val));

  g.append('path')
    .datum(parsed)
    .attr('d', area)
    .attr('fill', '#c8102e')
    .attr('opacity', 0.08);

  // Mark any model_version changes across history points
  const versionChanges = raceData?.version_changes || [];
  versionChanges.forEach((vc) => {
    const dt = new Date(`${vc.date}T12:00:00Z`);
    const vx = x(dt);
    g.append('line')
      .attr('x1', vx)
      .attr('x2', vx)
      .attr('y1', 0)
      .attr('y2', innerH)
      .attr('stroke', '#475569')
      .attr('stroke-width', 1.2)
      .attr('stroke-dasharray', '3,3');

    g.append('text')
      .attr('x', vx + 4)
      .attr('y', -8)
      .attr('font-size', '10px')
      .attr('font-weight', '700')
      .attr('fill', '#475569')
      .text(`Model ${vc.to_version}`);
  });

  // Main Top-4 probability line
  const line = d3
    .line()
    .x((d) => x(d.dt))
    .y((d) => y(d.val));

  g.append('path')
    .datum(parsed)
    .attr('d', line)
    .attr('fill', 'none')
    .attr('stroke', '#c8102e')
    .attr('stroke-width', 2.8);

  // Interactive hover dots
  g.selectAll('.top4-dot')
    .data(parsed)
    .join('circle')
    .attr('cx', (d) => x(d.dt))
    .attr('cy', (d) => y(d.val))
    .attr('r', 4)
    .attr('fill', '#c8102e')
    .attr('stroke', '#fff')
    .attr('stroke-width', 1.4)
    .style('cursor', 'pointer')
    .on('mousemove', (event, d) => {
      showTooltip(event, fmtShortDate(d.date), [
        `Top-4 odds: ${d.val.toFixed(1)}%`,
        `Table: ${d.lfc_position}th · ${d.lfc_points} pts (${d.lfc_played} played)`,
        `Projected points: ${Number(d.lfc_projected_points || 0).toFixed(1)}`,
        `Model: ${d.model_version || '—'}`,
      ]);
    })
    .on('mouseleave', hideTooltip);

  // Direct end-of-line label
  const last = parsed[parsed.length - 1];
  g.append('text')
    .attr('x', x(last.dt) + 8)
    .attr('y', y(last.val) + 4)
    .attr('font-size', isCompact ? '11px' : '12px')
    .attr('font-weight', '700')
    .attr('fill', '#c8102e')
    .text(`${last.val.toFixed(1)}%`);
}
