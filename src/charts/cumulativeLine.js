/**
 * cumulativeLine.js — "Then and now" historical spaghetti chart (D3 SVG).
 * Supports cumulative points, cumulative goals scored, or cumulative goal diff.
 */

import * as d3 from 'd3';
import { hideTooltip, showTooltip } from '../lib/formatters.js';

export function renderCumulativeLine(
  container,
  {
    currentMatches,
    historicalSeasons,
    compareSeason,
    metric = 'cum_points',
    yLabel = 'Cumulative points',
    seasonLabel = 'Current',
    height = 300,
  }
) {
  container.innerHTML = '';
  const played = (currentMatches || []).filter((m) => m.competition_code === 'PL' && m.status === 'FINISHED');
  const seasons = historicalSeasons || [];

  const isCompact = (container.clientWidth || 900) < 580;
  const width = isCompact ? 460 : 920;
  const chartH = isCompact ? 260 : height;
  const margin = { top: 20, right: isCompact ? 92 : 116, bottom: 38, left: isCompact ? 36 : 46 };
  const innerW = width - margin.left - margin.right;
  const innerH = chartH - margin.top - margin.bottom;

  const svg = d3
    .select(container)
    .append('svg')
    .attr('viewBox', `0 0 ${width} ${chartH}`)
    .attr('preserveAspectRatio', 'xMidYMid meet')
    .attr('role', 'img')
    .attr('aria-label', `${yLabel} comparison across Liverpool Premier League seasons`);

  const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);

  const x = d3.scaleLinear().domain([1, 38]).range([0, innerW]);

  const maxHist =
    d3.max(seasons, (s) => d3.max(s.games || [], (gm) => gm[metric])) || (metric === 'cum_points' ? 99 : 101);
  const maxCur = d3.max(played, (d) => d[metric]) || 0;
  const yMax = Math.ceil(Math.max(maxHist, maxCur) / 10) * 10;
  const y = d3.scaleLinear().domain([0, yMax]).range([innerH, 0]);

  // Horizontal gridlines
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

  // Axes
  g.append('g')
    .call(d3.axisLeft(y).ticks(5).tickSize(0))
    .call((a) => a.select('.domain').remove())
    .selectAll('text')
    .attr('fill', '#64748b')
    .attr('font-size', isCompact ? '12px' : '11.5px')
    .attr('dx', '-5');

  const xTickVals = isCompact ? [1, 10, 20, 30, 38] : [1, 5, 10, 15, 20, 25, 30, 35, 38];
  g.append('g')
    .attr('transform', `translate(0,${innerH})`)
    .call(d3.axisBottom(x).tickValues(xTickVals).tickSize(0))
    .call((a) => a.select('.domain').attr('stroke', '#cbd5e1'))
    .selectAll('text')
    .attr('fill', '#64748b')
    .attr('font-size', isCompact ? '12px' : '11.5px')
    .attr('dy', '10');

  g.append('text')
    .attr('x', innerW / 2)
    .attr('y', innerH + 32)
    .attr('text-anchor', 'middle')
    .attr('font-size', isCompact ? '12px' : '11.5px')
    .attr('fill', '#64748b')
    .text('Premier League matchday');

  const line = d3
    .line()
    .x((d) => x(d.matchday || d.pl_game_number))
    .y((d) => y(d[metric]));

  // All historical spaghetti lines (1995-96 to 2024-25)
  g.append('g')
    .selectAll('path')
    .data(seasons.filter((s) => s.season !== compareSeason))
    .join('path')
    .attr('d', (s) => line(s.games || []))
    .attr('fill', 'none')
    .attr('stroke', '#dde2e8')
    .attr('stroke-width', 1.25)
    .attr('opacity', 0.85);

  // Selected comparison season highlighted in Shankly Teal
  const compared = seasons.find((s) => s.season === compareSeason);
  if (compared && compared.games?.length) {
    g.append('path')
      .datum(compared.games)
      .attr('d', line)
      .attr('fill', 'none')
      .attr('stroke', '#00b2a9')
      .attr('stroke-width', 2.4)
      .attr('stroke-dasharray', '5,3');

    const lastComp = compared.games[compared.games.length - 1];
    g.append('circle')
      .attr('cx', x(lastComp.matchday))
      .attr('cy', y(lastComp[metric]))
      .attr('r', 3.5)
      .attr('fill', '#00b2a9');

    g.append('text')
      .attr('x', x(lastComp.matchday) + 6)
      .attr('y', y(lastComp[metric]) + 4)
      .attr('font-size', '11px')
      .attr('font-weight', '700')
      .attr('fill', '#00857e')
      .text(`${compared.season} (${lastComp[metric]})`);
  }

  // Current season bold Liverpool Red line
  if (played.length) {
    const curPoints = played.map((m, idx) => ({
      matchday: m.pl_game_number || idx + 1,
      opponent: m.opponent,
      result: m.result,
      score: `${m.gf}-${m.ga}`,
      [metric]: m[metric],
    }));

    g.append('path')
      .datum(curPoints)
      .attr('d', line)
      .attr('fill', 'none')
      .attr('stroke', '#c8102e')
      .attr('stroke-width', 3.2)
      .attr('stroke-linecap', 'round')
      .attr('stroke-linejoin', 'round');

    // Interactive hover dots along current season
    g.selectAll('.cur-dot')
      .data(curPoints)
      .join('circle')
      .attr('class', 'cur-dot')
      .attr('cx', (d) => x(d.matchday))
      .attr('cy', (d) => y(d[metric]))
      .attr('r', (d, i) => (i === curPoints.length - 1 ? 5 : 3))
      .attr('fill', '#c8102e')
      .attr('stroke', '#ffffff')
      .attr('stroke-width', 1.4)
      .style('cursor', 'pointer')
      .on('mousemove', (event, d) => {
        const compAt = compared?.games?.[d.matchday - 1];
        const lines = [`${yLabel}: ${d[metric]} (${d.result} ${d.score} vs ${d.opponent})`];
        if (compAt) {
          const diff = d[metric] - compAt[metric];
          const compOpp = compAt.opponent ? ` (${compAt.result} ${compAt.gf}-${compAt.ga} ${compAt.home_away === 'A' ? '@' : 'vs'} ${compAt.opponent})` : '';
          lines.push(`${compared.season} at MD${d.matchday}: ${compAt[metric]} (${diff >= 0 ? '+' : ''}${diff})${compOpp}`);
        }
        showTooltip(event, `${seasonLabel} · Matchday ${d.matchday}`, lines);
      })
      .on('mouseleave', hideTooltip);

    const last = curPoints[curPoints.length - 1];
    g.append('text')
      .attr('x', x(last.matchday) + 8)
      .attr('y', y(last[metric]) + 4)
      .attr('font-size', '12px')
      .attr('font-weight', '700')
      .attr('fill', '#c8102e')
      .text(`${seasonLabel}: ${last[metric]}`);
  }
}
