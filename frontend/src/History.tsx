import { useEffect, useId, useRef, useState } from 'react';
import type { PointerEvent } from 'react';
import { formatFigure } from './calendar';
import type { Figure } from './calendar';
import type { HistoryPoint, HistorySeries, HistorySnapshot, HistorySummary } from './historyTypes';
import './history.css';

const base = import.meta.env.BASE_URL;
const dateLabel = new Intl.DateTimeFormat(undefined, {
  month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC',
});
const monthLabel = new Intl.DateTimeFormat(undefined, {
  month: 'short', year: '2-digit', timeZone: 'UTC',
});
const decimal = new Intl.NumberFormat(undefined, { maximumFractionDigits: 3 });
const signed = new Intl.NumberFormat(undefined, { signDisplay: 'exceptZero', maximumFractionDigits: 3 });
const usesPercent = /(?:%|\bpercent\b)/i;

function seriesLabel(series: HistorySeries) {
  return `${series.label} · ${series.units}`;
}

function bounds(value: Figure): [number, number] {
  return typeof value === 'number' ? [value, value] : value;
}

function monthIndex(day: string) {
  return Number(day.slice(0, 4)) * 12 + Number(day.slice(5, 7));
}

function latestVintages(points: HistoryPoint[]) {
  const byDate = new Map<string, HistoryPoint>();
  for (const point of points) {
    byDate.set(point.observation_date, point);
  }
  return [...byDate.values()];
}

function chartSegments(points: HistoryPoint[], cadence: HistorySeries['cadence']) {
  const segments: HistoryPoint[][] = [];
  const maximumGap = cadence === 'monthly' ? 1 : cadence === 'quarterly' ? 3 : Infinity;
  let segment: HistoryPoint[] = [];
  for (const point of points) {
    const preceding = segment.at(-1);
    if (preceding && monthIndex(point.observation_date) - monthIndex(preceding.observation_date) > maximumGap) {
      segments.push(segment);
      segment = [];
    }
    segment.push(point);
  }
  if (segment.length) segments.push(segment);
  return segments;
}

function scaleTicks(points: HistoryPoint[]) {
  const figures = points.flatMap(point => bounds(point.actual));
  const low = Math.min(...figures);
  const high = Math.max(...figures);
  const padding = (high - low) * .08 || Math.max(Math.abs(low) * .08, .05);
  const start = low - padding;
  const end = high + padding;
  const rawStep = (end - start) / 4;
  const magnitude = 10 ** Math.floor(Math.log10(rawStep));
  const step = ([1, 2, 2.5, 5, 10].find(size => size * magnitude >= rawStep) ?? 10) * magnitude;
  const first = Math.floor(start / step);
  const last = Math.ceil(end / step);
  return Array.from({ length: last - first + 1 }, (_, index) => (first + index) * step);
}

function dateTicks(points: HistoryPoint[], maxLabels: number) {
  if (points.length <= maxLabels) return points;
  const first = Date.parse(points[0].observation_date);
  const last = Date.parse(points[points.length - 1].observation_date);
  const step = (last - first) / (maxLabels - 1);
  const ticks = [points[0]];
  for (let i = 1; i < maxLabels - 1; i += 1) {
    const target = first + i * step;
    const closest = points.reduce((best, point) =>
      Math.abs(Date.parse(point.observation_date) - target) < Math.abs(Date.parse(best.observation_date) - target)
        ? point : best);
    if (closest !== ticks.at(-1) && closest !== points.at(-1)) ticks.push(closest);
  }
  ticks.push(points[points.length - 1]);
  return ticks;
}

export function TrendChart({ series, points }: { series: HistorySeries; points: HistoryPoint[] }) {
  const container = useRef<HTMLDivElement>(null);
  const title = useId();
  const [width, setWidth] = useState(680);
  const [index, setIndex] = useState(points.length - 1);
  const selected = points[index];

  useEffect(() => {
    if (!container.current) return;
    const observer = new ResizeObserver(([entry]) => {
      setWidth(Math.max(240, Math.round(entry.contentRect.width)));
    });
    observer.observe(container.current);
    return () => observer.disconnect();
  }, []);

  const height = width < 500 ? 224 : 285;
  const plot = { left: 60, right: width - 24, top: 16, bottom: height - 34 };
  const [first, last] = [Date.parse(points[0].observation_date), Date.parse(points[points.length - 1].observation_date)];
  const ticks = scaleTicks(points);
  const [min, max] = [ticks[0], ticks[ticks.length - 1]];
  const timeX = (date: string) => first === last
    ? (plot.left + plot.right) / 2
    : plot.left + (Date.parse(date) - first) / (last - first) * (plot.right - plot.left);
  const valueY = (value: number) => plot.bottom - (value - min) / (max - min) * (plot.bottom - plot.top);
  const coordinate = (point: HistoryPoint, side: 0 | 1) =>
    `${timeX(point.observation_date)},${valueY(bounds(point.actual)[side])}`;
  const selectedX = timeX(selected.observation_date);
  const ranges = typeof points[0].actual !== 'number';
  const segments = chartSegments(points, series.cadence);
  const format = usesPercent.test(series.units) ? '%' : '';

  function choosePoint(event: PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const pointer = (event.clientX - box.left) / box.width * width;
    const closest = points.reduce((best, point, i) =>
      Math.abs(timeX(point.observation_date) - pointer) < Math.abs(timeX(points[best].observation_date) - pointer)
        ? i : best, 0);
    setIndex(closest);
  }

  return <figure className="history-chart" aria-labelledby={title}>
    <div className="history-chart-header">
      <h2 id={title}>Historical trend</h2>
      <div className="history-point-label">
        <time dateTime={selected.observation_date}>{selected.period}</time>
        <span>{selected.estimate && `${selected.estimate} · `}{formatFigure(selected.actual, series.units)}</span>
      </div>
    </div>
    <div className="history-chart-plot" ref={container}>
      <svg viewBox={`0 0 ${width} ${height}`} role="img"
        aria-label={`${series.label} in ${series.units}, across ${points.length} reporting periods. Exact values are in the release table.`}
        onPointerMove={event => { if (event.pointerType === 'mouse') choosePoint(event); }}
        onPointerDown={choosePoint}>
        {ticks.map(value => <g key={value}>
          <line className={value === 0 ? 'history-zero' : 'history-gridline'}
            x1={plot.left} x2={plot.right} y1={valueY(value)} y2={valueY(value)} />
          <text textAnchor="end" x={plot.left - 10} y={valueY(value)} dy=".32em">
            {decimal.format(value)}{format}
          </text>
        </g>)}
        {dateTicks(points, width < 500 ? 3 : 6).map((point, i, all) =>
          <text key={point.observation_date} x={timeX(point.observation_date)} y={plot.bottom + 22}
            textAnchor={all.length === 1 ? 'middle' : i === 0 ? 'start' : i === all.length - 1 ? 'end' : 'middle'}>
            {monthLabel.format(new Date(point.observation_date))}
          </text>)}
        {segments.map(segment => <g key={segment[0].observation_date}>
          {ranges && <polygon className="history-band" points={[
            ...segment.map(point => coordinate(point, 0)),
            ...[...segment].reverse().map(point => coordinate(point, 1)),
          ].join(' ')} />}
          <polyline className="history-line" points={segment.map(point => coordinate(point, 0)).join(' ')} />
          {ranges && <polyline className="history-line" points={segment.map(point => coordinate(point, 1)).join(' ')} />}
        </g>)}
        <line className="history-selection-line" x1={selectedX} x2={selectedX} y1={plot.top} y2={plot.bottom} />
        {points.map(point => {
          const [lower, upper] = bounds(point.actual);
          const sides = lower === upper ? [lower] : [lower, upper];
          return <g key={point.observation_date}>{sides.map(value =>
            <circle key={value} className={point === selected ? 'history-dot selected' : 'history-dot'}
              cx={timeX(point.observation_date)} cy={valueY(value)} r={point === selected ? 4.5 : 2.8} />)}
          </g>;
        })}
      </svg>
    </div>
    {points.length > 1 && <label className="history-scrubber">
      <span>Explore releases</span>
      <input type="range" min={0} max={points.length - 1} value={index}
        onChange={event => setIndex(Number(event.target.value))}
        aria-valuetext={`${selected.period}, ${formatFigure(selected.actual, series.units)}`} />
    </label>}
    <figcaption>Reporting period · Latest published figure per period</figcaption>
  </figure>;
}

function delta(value: number | null, units: string) {
  if (value === null) return 'Unavailable';
  return signed.format(value) + (usesPercent.test(units) ? ' pp' : '');
}

function statValue(series: HistorySeries, field: keyof HistorySummary,
  render: (value: number) => string) {
  const { scalar, lower, upper } = series.stats;
  if (scalar && typeof scalar[field] === 'number') return render(scalar[field]);
  const low = lower?.[field];
  const high = upper?.[field];
  if (typeof low !== 'number' || typeof high !== 'number') return 'Unavailable';
  return low === high ? render(low) : `${render(low)} / ${render(high)}`;
}

function SeriesStats({ series, latest }: { series: HistorySeries; latest: HistoryPoint }) {
  const { units, stats } = series;
  const trend = stats.scalar?.trend ?? (
    stats.lower?.trend === stats.upper?.trend ? stats.lower?.trend : null
  );
  const percentRange = (summary: HistorySummary | null, field: 'min' | 'max') => {
    const value = summary?.[field];
    return typeof value === 'number' ? formatFigure(value, units) : 'Unavailable';
  };
  const hasScalar = !!stats.scalar;
  const min = percentRange(hasScalar ? stats.scalar : stats.lower, 'min');
  const max = percentRange(hasScalar ? stats.scalar : stats.upper, 'max');
  const count = stats.scalar?.count ?? stats.lower?.count ?? 0;
  const items = [
    ['Latest figure', formatFigure(latest.actual, units), latest.period],
    ['Change', statValue(series, 'change', value => delta(value, units)), trend ? `${trend} vs prior observation` : 'vs prior observation'],
    ['Average', statValue(series, 'average', value => formatFigure(value, units)), `Last ${count} observations`],
    ['Std. deviation', statValue(series, 'stdev', value => decimal.format(value) + (usesPercent.test(units) ? ' pp' : '')), 'Sample dispersion'],
    ['Percentile', statValue(series, 'percentile', value => `${decimal.format(value)}%`), 'Versus prior observations'],
    ['Sample range', min === 'Unavailable' || max === 'Unavailable' ? 'Unavailable' : `${min} to ${max}`, 'Minimum to maximum'],
  ];
  return <dl className="history-stats">
    {items.map(([label, value, caption]) => <div className="card" key={label}>
      <dt>{label}</dt>
      <dd>{value}</dd>
      <small>{caption}</small>
    </div>)}
  </dl>;
}

function Correlations({ data, series }: { data: HistorySnapshot; series: HistorySeries }) {
  const [comparisonId, setComparisonId] = useState('');
  const peers = data.correlations.flatMap(pair => {
    if (pair.left !== series.id && pair.right !== series.id) return [];
    const peer = data.series.find(row => row.id === (pair.left === series.id ? pair.right : pair.left));
    return peer ? [{ ...pair, peer }] : [];
  });
  const selected = peers.find(row => row.peer.id === comparisonId) ?? peers[0];
  if (!selected) return null;
  return <section className="history-correlation card" aria-labelledby="history-correlation-heading">
    <div>
      <h2 id="history-correlation-heading">Historical correlation</h2>
      <label>Compare with
        <select value={selected.peer.id} onChange={event => setComparisonId(event.target.value)}>
          {peers.map(({ peer }) =>
            <option value={peer.id} key={peer.id}>{peer.name} · {seriesLabel(peer)}</option>)}
        </select>
      </label>
    </div>
    <dl aria-live="polite">
      <dt>Pearson correlation</dt>
      <dd>{decimal.format(selected.value)}</dd>
      <small>{selected.count} matched reporting periods</small>
    </dl>
  </section>;
}

function ReleaseTable({ series }: { series: HistorySeries }) {
  const { units, points } = series;
  const hasForecasts = points.some(point => point.consensus != null);
  const hasEstimate = points.some(point => point.estimate != null);
  const hasRevision = points.some(point => point.previous != null || point.revised != null);
  const hasZScore = points.some(point => point.surprise_z != null);
  return <section className="history-releases card" aria-labelledby="history-releases-title">
    <h2 id="history-releases-title">Released figures</h2>
    {!hasForecasts && <p>Consensus forecasts and economic surprises are unavailable for this series.</p>}
    <div className="history-table-scroll" tabIndex={0} role="region" aria-label="Scrollable release figures">
      <table aria-label={`${series.label} release history`}>
        <thead><tr>
          <th scope="col">Reporting period</th>
          <th scope="col">Published</th>
          <th scope="col">Actual</th>
          {hasRevision && <>
            <th scope="col">Previous</th>
            <th scope="col">Revised</th>
            <th scope="col">Revision</th>
          </>}
          {hasEstimate && <th scope="col">Change from prior estimate</th>}
          {hasForecasts && <>
            <th scope="col">Consensus</th>
            <th scope="col">Surprise</th>
          </>}
          {hasZScore && <th scope="col">Standardized surprise</th>}
          <th scope="col">Source</th>
        </tr></thead>
        <tbody>{[...points].reverse().map(point => <tr key={`${point.event_id}:${point.observation_date}`}>
          <th scope="row">{point.period}{point.estimate && <small>{point.estimate}</small>}</th>
          <td><time dateTime={point.published_date}>{dateLabel.format(new Date(point.published_date))}</time></td>
          <td>{formatFigure(point.actual, units)}</td>
          {hasRevision && <>
            <td>{formatFigure(point.previous, units)}</td>
            <td>{formatFigure(point.revised, units)}</td>
            <td>{delta(point.revision, units)}</td>
          </>}
          {hasEstimate && <td>{delta(point.vintage_change, units)}</td>}
          {hasForecasts && <>
            <td>{formatFigure(point.consensus, units)}
              {point.forecast_source && <small><a href={point.forecast_source}>Forecast source</a></small>}
              {point.forecast_as_of && <small>As of {dateLabel.format(new Date(point.forecast_as_of))}</small>}
            </td>
            <td>{delta(point.surprise, units)}</td>
          </>}
          {hasZScore && <td>{point.surprise_z === null ? 'Unavailable' : decimal.format(point.surprise_z)}</td>}
          <td><a href={point.url} aria-label={`Official bulletin for ${point.period}${point.estimate ? `, ${point.estimate}` : ''}`}>Bulletin</a></td>
        </tr>)}</tbody>
      </table>
    </div>
    {hasRevision && <p>Previous and revised figures are reported in the same bulletin. The revision is the difference between them.</p>}
  </section>;
}

export default function History({ data, initialSeriesId = '' }: { data: HistorySnapshot; initialSeriesId?: string }) {
  const [seriesId, setSeriesId] = useState(initialSeriesId);
  const series = data.series.find(row => row.id === seriesId) ?? data.series[0];
  const groups = [...new Set(data.series.map(row => row.name))];
  const points = series ? latestVintages(series.points) : [];
  const latest = points.at(-1);
  const calculation = latest?.derived;
  return <section className="history-page" aria-labelledby="history-heading">
    <header className="title-row">
      <div>
        <h1 id="history-heading">Economic History</h1>
        <p>Compare published figures across reporting periods and trace revisions to official releases.</p>
      </div>
      {latest && <div className="feed-actions">
        <a className="button" href={`${base}calendar/analytics/history.csv`} download>Download CSV</a>
        <a className="button" href={`${base}calendar/analytics/history.parquet`} download>Download Parquet</a>
      </div>}
    </header>
    {series && latest ? <>
      <section className="history-picker card" aria-label="Series selection">
        <label>Indicator and measure
          <select value={series.id} onChange={event => setSeriesId(event.target.value)}>
            {groups.map(name => <optgroup key={name} label={name}>
              {data.series.filter(row => row.name === name).map(choice =>
                <option key={choice.id} value={choice.id}>{seriesLabel(choice)}</option>)}
            </optgroup>)}
          </select>
        </label>
        <div className="history-unit">
          <h2>{series.label}</h2>
          <p>{series.units}</p>
          {calculation && <p>{calculation}</p>}
        </div>
      </section>
      <SeriesStats series={series} latest={latest} />
      {typeof latest.actual !== 'number' && <p className="history-bound-note">Paired statistics show the lower and upper bounds.</p>}
      <TrendChart key={`trend-${series.id}`} series={series} points={points} />
      <Correlations key={`correlation-${series.id}`} data={data} series={series} />
      <ReleaseTable series={series} />
    </> : <p className="notice" role="status">Historical figures are unavailable in this snapshot.</p>}
  </section>;
}
