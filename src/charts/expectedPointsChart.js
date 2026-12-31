/**
 * expectedPointsChart.js — Cumulative Expected Points (xPts) vs Actual Points dual-line chart (D3 SVG).
 */

import * as d3 from 'd3';
import { fmtSigned, hideTooltip, showTooltip } from '../lib/formatters.js';

export function renderExpectedPointsChart(container, xptsData) {
  if (!container) return;
  container.innerHTML = '';

  const rows = (xptsData?.matches || []).filter(
    (m) =>
      m.xpts !== null &&
      m.xpts !== undefined &&
      m.cum_xpts !== null &&
      m.cum_xpts !== undefined
  );
  if (!rows.length) return;

  const actualOf = (d) => (d.cum_points_xg_scope != null ? d.cum_points_xg_scope : d.cum_points);

  const isCompact = (container.clientWidth || 760) < 520;
  const width = isCompact ? 420 : 760;
  const height = isCompact ? 240 : 275;
  const margin = { top: 20, right: isCompact ? 72 : 94, bottom: 34, left: 40 };
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;

  const svg = d3
    .select(container)
    .append('svg')
    .attr('viewBox', `0 0 ${width} ${height}`)
    .attr('preserveAspectRatio', 'xMidYMid meet')
    .attr('role', 'img')
    .attr('aria-label', 'Cumulative actual points compared against cumulative expected points');

  const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);

  const maxGame = Math.max(d3.max(rows, (d) => d.pl_game_number) || rows.length, 5);
  const maxVal = Math.max(
    d3.max(rows, (d) => Math.max(actualOf(d) || 0, d.cum_xpts || 0)) || 10,
    10
  );

  const x = d3.scaleLinear().domain([1, maxGame]).range([0, innerW]);
  const y = d3.scaleLinear().domain([0, Math.ceil((maxVal + 3) / 5) * 5]).range([innerH, 0]);

  // Horizontal dashed gridlines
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

  // Y axis
  g.append('g')
    .call(d3.axisLeft(y).ticks(5).tickSize(0))
    .call((a) => a.select('.domain').remove())
    .selectAll('text')
    .attr('fill', '#64748b')
    .attr('font-size', '11px');

  // X axis (integer matchdays)
  const tickCount = isCompact ? Math.min(6, rows.length) : Math.min(10, rows.length);
  g.append('g')
    .attr('transform', `translate(0,${innerH})`)
    .call(
      d3
        .axisBottom(x)
        .ticks(tickCount)
        .tickFormat((d) => (Number.isInteger(d) ? `M${d}` : ''))
        .tickSize(0)
    )
    .call((a) => a.select('.domain').attr('stroke', '#cbd5e1'))
    .selectAll('text')
    .attr('fill', '#64748b')
    .attr('font-size', '11px')
    .attr('dy', '10');

  // Subtle shaded gap between cumulative xPts and actual points
  const area = d3
    .area()
    .x((d) => x(d.pl_game_number))
    .y0((d) => y(d.cum_xpts))
    .y1((d) => y(actualOf(d)));

  g.append('path')
    .datum(rows)
    .attr('d', area)
    .attr('fill', '#c8102e')
    .attr('opacity', 0.08);

  const lineExpected = d3
    .line()
    .x((d) => x(d.pl_game_number))
    .y((d) => y(d.cum_xpts));

  const lineActual = d3
    .line()
    .x((d) => x(d.pl_game_number))
    .y((d) => y(actualOf(d)));

  // Cumulative xPts line (dashed Shankly Teal)
  g.append('path')
    .datum(rows)
    .attr('d', lineExpected)
    .attr('fill', 'none')
    .attr('stroke', '#00857e')
    .attr('stroke-width', 2.2)
    .attr('stroke-dasharray', '5,3');

  // Cumulative Actual Points line (solid LFC Red)
  g.append('path')
    .datum(rows)
    .attr('d', lineActual)
    .attr('fill', 'none')
    .attr('stroke', '#c8102e')
    .attr('stroke-width', 2.8);

  // Subtle dots on xPts line
  g.selectAll('.xpts-exp-dot')
    .data(rows)
    .join('circle')
    .attr('cx', (d) => x(d.pl_game_number))
    .attr('cy', (d) => y(d.cum_xpts))
    .attr('r', 2.8)
    .attr('fill', '#00857e')
    .attr('stroke', '#fff')
    .attr('stroke-width', 1)
    .style('pointer-events', 'none');

  // Interactive hover dots on Actual line
  g.selectAll('.xpts-act-dot')
    .data(rows)
    .join('circle')
    .attr('cx', (d) => x(d.pl_game_number))
    .attr('cy', (d) => y(actualOf(d)))
    .attr('r', 4)
    .attr('fill', '#c8102e')
    .attr('stroke', '#fff')
    .attr('stroke-width', 1.4)
    .style('cursor', 'pointer')
    .on('mousemove', (event, d) => {
      const actCum = actualOf(d);
      const cumDiff = Number(actCum) - Number(d.cum_xpts);
      const lines = [
        `Result: ${d.gf}-${d.ga} (${d.result}) · xG ${Number(d.xg).toFixed(2)}–${Number(d.xga).toFixed(2)}`,
        `Match xPts: ${Number(d.xpts).toFixed(2)} vs ${d.points} actual`,
        `Cumulative (xG matches): ${actCum} actual vs ${Number(d.cum_xpts).toFixed(1)} xPts (${fmtSigned(cumDiff, 1)})`,
        `Verdict: ${d.verdict}`,
      ];
      if (d.note) {
        lines.push(`Context: ${d.note}`);
      }
      showTooltip(event, `GW${d.matchday} ${d.home_away === 'H' ? 'vs' : '@'} ${d.opponent}`, lines);
    })
    .on('mouseleave', hideTooltip);

  // Direct end-of-line labels using pipeline totals (avoids JS float rounding drift like 30.95 -> 30.9)
  const last = rows[rows.length - 1];
  const finalActual = xptsData.actual_points_xg_scope ?? actualOf(last);
  const finalExpected =
    xptsData.expected_points != null ? Number(xptsData.expected_points) : Number(last.cum_xpts);

  const lx = x(last.pl_game_number) + 8;
  const yAct = y(actualOf(last));
  let yExp = y(last.cum_xpts);
  if (Math.abs(yAct - yExp) < 15) {
    yExp = yAct + (yExp >= yAct ? 15 : -15);
  }

  g.append('text')
    .attr('x', lx)
    .attr('y', yAct + 4)
    .attr('font-size', isCompact ? '10.5px' : '11.5px')
    .attr('font-weight', '700')
    .attr('fill', '#c8102e')
    .text(`Actual ${finalActual}`);

  g.append('text')
    .attr('x', lx)
    .attr('y', yExp + 4)
    .attr('font-size', isCompact ? '10.5px' : '11.5px')
    .attr('font-weight', '700')
    .attr('fill', '#00857e')
    .text(`xPts ${finalExpected.toFixed(1)}`);
}
