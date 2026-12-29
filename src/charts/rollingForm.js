/**
 * rollingForm.js — "Hot and cold stretches: 5-match rolling form" barcode comparison (D3 SVG).
 * Mirrors dodgersdata.bot's interactive 20-game rolling win-percentage barcode chart.
 */

import * as d3 from 'd3';
import { hideTooltip, showTooltip } from '../lib/formatters.js';

function ppgColor(ppg) {
  if (ppg >= 2.4) return '#c8102e'; // Red-hot title pace
  if (ppg >= 2.0) return '#e04f67'; // Strong form
  if (ppg >= 1.6) return '#e8a5b0'; // Solid
  if (ppg >= 1.2) return '#cbd5e1'; // Lukewarm
  return '#334155'; // Cold stretch
}

export function renderRollingForm(container, { currentMatches, compareSeasonObj, seasonLabel }) {
  container.innerHTML = '';
  const played = (currentMatches || []).filter((m) => m.competition_code === 'PL' && m.status === 'FINISHED');
  const compGames = compareSeasonObj?.games || [];

  const rows = [
    {
      label: seasonLabel,
      games: played.map((m, i) => ({
        md: m.pl_game_number || i + 1,
        ppg: m.rolling_5_ppg,
        opp: m.opponent,
        ha: m.home_away,
        date: m.date,
        res: m.result,
        score: `${m.gf}-${m.ga}`,
      })),
    },
  ];
  if (compGames.length) {
    rows.push({
      label: compareSeasonObj.season,
      games: compGames.map((g) => ({
        md: g.matchday,
        ppg: g.rolling_5_ppg,
        opp: g.opponent || '',
        ha: g.home_away || '',
        date: g.date || '',
        res: g.result,
        score: `${g.gf}-${g.ga}`,
      })),
    });
  }

  const isCompact = (container.clientWidth || 900) < 580;
  const width = isCompact ? 460 : 920;
  const rowH = isCompact ? 38 : 44;
  const rowGap = isCompact ? 14 : 18;
  const margin = { top: 14, right: 12, bottom: 28, left: isCompact ? 58 : 72 };
  const height = margin.top + margin.bottom + rows.length * rowH + (rows.length - 1) * rowGap;
  const innerW = width - margin.left - margin.right;

  const svg = d3
    .select(container)
    .append('svg')
    .attr('viewBox', `0 0 ${width} ${height}`)
    .attr('preserveAspectRatio', 'xMidYMid meet')
    .attr('role', 'img')
    .attr('aria-label', 'Rolling 5-match points per game barcode comparison');

  const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);
  const x = d3.scaleBand().domain(d3.range(1, 39)).range([0, innerW]).padding(0.14);

  rows.forEach((row, rIdx) => {
    const yOff = rIdx * (rowH + rowGap);
    const rg = g.append('g').attr('transform', `translate(0,${yOff})`);

    // Track outline for all 38 matchdays
    rg.append('rect')
      .attr('x', 0)
      .attr('y', 0)
      .attr('width', innerW)
      .attr('height', rowH)
      .attr('rx', 4)
      .attr('fill', '#f8fafc')
      .attr('stroke', '#e2e8f0');

    // Season label on left
    rg.append('text')
      .attr('x', -10)
      .attr('y', rowH / 2 + 4)
      .attr('text-anchor', 'end')
      .attr('font-size', '12px')
      .attr('font-weight', '700')
      .attr('fill', rIdx === 0 ? '#c8102e' : '#00857e')
      .text(row.label);

    rg.selectAll('rect.slice')
      .data(row.games)
      .join('rect')
      .attr('class', 'slice')
      .attr('x', (d) => x(d.md))
      .attr('y', 4)
      .attr('width', x.bandwidth())
      .attr('height', rowH - 8)
      .attr('rx', 2)
      .attr('fill', (d) => ppgColor(d.ppg))
      .style('cursor', 'pointer')
      .on('mousemove', (event, d) => {
        const lines = [`5-match rolling PPG: ${Number(d.ppg).toFixed(2)} / 3.00`];
        if (d.opp) {
          const prep = d.ha === 'A' ? '@' : 'vs';
          lines.push(`Match: ${d.res} ${d.score} ${prep} ${d.opp}${d.date ? ` (${d.date})` : ''}`);
        } else {
          lines.push(`Result: ${d.res} (${d.score})`);
        }
        showTooltip(event, `${row.label} · Matchday ${d.md}`, lines);
      })
      .on('mouseleave', hideTooltip);
  });

  // Matchday x-axis along bottom
  const mdTicks = isCompact ? [1, 10, 20, 30, 38] : [1, 5, 10, 15, 20, 25, 30, 35, 38];
  g.append('g')
    .attr('transform', `translate(0,${rows.length * rowH + (rows.length - 1) * rowGap + 4})`)
    .call(
      d3
        .axisBottom(x)
        .tickValues(mdTicks)
        .tickFormat((d) => `MD${d}`)
        .tickSize(0)
    )
    .call((a) => a.select('.domain').remove())
    .selectAll('text')
    .attr('fill', '#64748b')
    .attr('font-size', isCompact ? '11.5px' : '11px');
}
