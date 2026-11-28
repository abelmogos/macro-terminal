import { useEffect, useId, useRef, useState } from 'react';
import type { PointerEvent } from 'react';
import type { MarketSnapshot } from './marketTypes';
import './markets.css';

type TreasurySeries = MarketSnapshot['series'][number];
type ChartSample = { position: number; label: string; yields: (number | null)[] };

const dateFormat = new Intl.DateTimeFormat(undefined, {
  month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC',
});
const shortDateFormat = new Intl.DateTimeFormat(undefined, {
  month: 'short', day: 'numeric', timeZone: 'UTC',
});
const timeFormat = new Intl.DateTimeFormat(undefined, {
  month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit',
  timeZone: 'UTC', timeZoneName: 'short',
});
const rateFormat = new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const basisFormat = new Intl.NumberFormat(undefined, { signDisplay: 'exceptZero', maximumFractionDigits: 1 });
const DAY_MS = 86_400_000;

function displayDate(day: string) {
  return dateFormat.format(new Date(day));
}

function displayRate(rate: number | null) {
  return rate === null ? 'Unavailable' : `${rateFormat.format(rate)}%`;
}

function basisPoints(value: number | null, comparison: number | null) {
  return value === null || comparison === null ? null : Math.round((value - comparison) * 100);
}

function displayBasis(value: number | null) {
  return value === null ? 'Unavailable' : `${basisFormat.format(value)} bp`;
}

function maturityLabel(months: number) {
  return months < 12 ? `${months}m` : `${months / 12}y`;
}

function YieldChart({ title, samples, labels, axisLabels }: {
  title: string;
  samples: ChartSample[];
  labels: string[];
  axisLabels: (sample: ChartSample) => string;
}) {
  const chartRef = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(520);
  const [activePosition, setActivePosition] = useState<number>();
  const legendId = useId();

  useEffect(() => {
    if (!chartRef.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(220, Math.round(entry.contentRect.width))));
    observer.observe(chartRef.current);
    return () => observer.disconnect();
  }, []);

  const values = samples.flatMap(sample => sample.yields.filter((value): value is number => value !== null));
  if (!values.length) return <p className="markets-note">No published yields are available for this selection.</p>;

  const low = Math.min(...values);
  const high = Math.max(...values);
  const pad = Math.max(.04, (high - low) * .12);
  const min = low - pad;
  const max = high + pad;
  const height = width < 400 ? 200 : 232;
  const plot = { left: 54, right: width - 16, top: 14, bottom: height - 35 };
  const first = samples[0].position;
  const last = samples[samples.length - 1].position;
  const x = (position: number) => first === last
    ? (plot.left + plot.right) / 2
    : plot.left + (position - first) / (last - first) * (plot.right - plot.left);
  const y = (value: number) => plot.bottom - (value - min) / (max - min) * (plot.bottom - plot.top);
  const activeIndex = samples.findIndex(sample => sample.position === activePosition);
  const selected = samples[activeIndex < 0 ? samples.length - 1 : activeIndex];
  const tickCount = Math.min(samples.length, width < 400 ? 5 : 8);
  const xTicks = Array.from({ length: tickCount }, (_, index) =>
    samples[Math.round(index * (samples.length - 1) / Math.max(1, tickCount - 1))]);
  const yTicks = Array.from({ length: 5 }, (_, index) => min + (max - min) * index / 4);

  function trace(index: number) {
    let connected = false;
    const path = [];
    for (const sample of samples) {
      const value = sample.yields[index];
      if (value === null) {
        connected = false;
      } else {
        path.push(`${connected ? 'L' : 'M'}${x(sample.position)},${y(value)}`);
        connected = true;
      }
    }
    return path.join(' ');
  }

  function pickSample(event: PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const location = (event.clientX - box.left) / box.width * width;
    const closest = samples.reduce((best, sample) =>
      Math.abs(x(sample.position) - location) < Math.abs(x(best.position) - location) ? sample : best);
    setActivePosition(closest.position);
  }

  return <figure className="yield-chart" aria-label={title}>
    <div className="yield-plot" ref={chartRef}>
      <svg role="img" aria-label={`${title}. Yields are percentages.`} aria-describedby={legendId}
        viewBox={`0 0 ${width} ${height}`}
        onPointerMove={event => { if (event.pointerType === 'mouse') pickSample(event); }}
        onPointerDown={pickSample}>
        {yTicks.map(value => <g key={value}>
          <line className="yield-gridline" x1={plot.left} x2={plot.right} y1={y(value)} y2={y(value)}/>
          <text textAnchor="end" x={plot.left - 7} y={y(value)} dy=".32em">{displayRate(value)}</text>
        </g>)}
        {xTicks.map((sample, index) => <text key={sample.position} x={x(sample.position)} y={plot.bottom + 22}
          textAnchor={xTicks.length === 1 ? 'middle' : index === 0 ? 'start' : index === xTicks.length - 1 ? 'end' : 'middle'}>
          {axisLabels(sample)}
        </text>)}
        {labels.map((label, index) => <g className={index ? 'yield-comparison' : 'yield-primary'} key={label}>
          <path d={trace(index)}/>
          {samples.length <= 24 && samples.map(sample => {
            const value = sample.yields[index];
            return value !== null && <circle key={sample.position} cx={x(sample.position)} cy={y(value)} r={3}/>;
          })}
        </g>)}
        <line className="yield-cursor" x1={x(selected.position)} x2={x(selected.position)} y1={plot.top} y2={plot.bottom}/>
        {selected.yields.map((value, index) => value !== null && <circle key={labels[index]}
          className={index ? 'yield-comparison yield-dot' : 'yield-primary yield-dot'}
          cx={x(selected.position)} cy={y(value)} r={4}/>)}
      </svg>
    </div>
    <figcaption className="yield-caption" id={legendId}>
      <strong>{selected.label}</strong>
      {labels.map((label, index) => <span className={index ? 'yield-key comparison' : 'yield-key'} key={label}>
        {label} · {displayRate(selected.yields[index])}
      </span>)}
    </figcaption>
    {samples.length > 1 && <label className="yield-scrubber">
      Explore observations
      <input type="range" min={0} max={samples.length - 1}
        value={activeIndex < 0 ? samples.length - 1 : activeIndex}
        aria-valuetext={`${selected.label}. ${labels.map((label, index) => `${label}, ${displayRate(selected.yields[index])}`).join('. ')}`}
        onChange={event => setActivePosition(samples[Number(event.target.value)].position)}/>
    </label>}
  </figure>;
}

function CurvePanel({ series, observedDate, previousDate }: {
  series: TreasurySeries[];
  observedDate: string;
  previousDate: string | null;
}) {
  const [comparison, setComparison] = useState(previousDate ?? '');
  const dates = new Set(series.flatMap(item => item.history.map(row => row.date)));
  if (previousDate) dates.add(previousDate);
  const compareDates = [...dates].filter(day => day < observedDate).sort().reverse();
  const samples = series.map((item, index) => ({
    position: index,
    label: item.label,
    yields: [
      item.yield_pct,
      comparison === previousDate ? item.previous_pct
        : item.history.find(point => point.date === comparison)?.yield_pct ?? null,
    ].slice(0, comparison ? 2 : 1),
  }));

  return <section className="market-panel card" aria-labelledby="curve-heading">
    <header className="market-panel-header">
      <div>
        <h2 id="curve-heading">Treasury yield curve</h2>
        <p>Par yields by maturity</p>
      </div>
      <label>Compare curve with
        <select value={comparison} onChange={event => setComparison(event.target.value)}>
          <option value="">Latest curve only</option>
          {compareDates.map(day => <option key={day} value={day}>{displayDate(day)}</option>)}
        </select>
      </label>
    </header>
    <YieldChart key={comparison} title="Treasury par yield curves" samples={samples}
      labels={[displayDate(observedDate), ...(comparison ? [displayDate(comparison)] : [])]}
      axisLabels={sample => maturityLabel(series[sample.position].months)}/>
    <div className="market-table-scroll" role="region" aria-label="Scrollable Treasury yield curve table" tabIndex={0}>
      <table aria-label="Treasury yield curve values">
        <thead><tr><th scope="col">Maturity</th><th scope="col">{displayDate(observedDate)}</th>
          {comparison && <><th scope="col">{displayDate(comparison)}</th><th scope="col">Change</th></>}
        </tr></thead>
        <tbody>{samples.map((sample, index) => <tr key={series[index].id}>
          <th scope="row">{sample.label}</th>
          <td>{displayRate(sample.yields[0])}</td>
          {comparison && <><td>{displayRate(sample.yields[1])}</td>
            <td>{displayBasis(basisPoints(sample.yields[0], sample.yields[1]))}</td></>}
        </tr>)}</tbody>
      </table>
    </div>
  </section>;
}

function TrendPanel({ series, observedDate }: { series: TreasurySeries[]; observedDate: string }) {
  const eligible = series.filter(item => item.history.length);
  const defaultPrimary = eligible.find(item => item.months === 120) ?? eligible[0];
  const defaultCompare = eligible.find(item => item.months === 24 && item !== defaultPrimary);
  const [primary, setPrimary] = useState(defaultPrimary?.id ?? '');
  const [comparison, setComparison] = useState(defaultCompare?.id ?? '');
  const [span, setSpan] = useState('90');

  const lines = [eligible.find(item => item.id === primary), eligible.find(item => item.id === comparison)]
    .filter((item): item is TreasurySeries => item !== undefined);
  const byDate = lines.map(item => new Map(item.history.map(point => [point.date, point.yield_pct])));
  const start = span ? Date.parse(observedDate) - Number(span) * DAY_MS : -Infinity;
  const dates = [...new Set(lines.flatMap(item => item.history.map(point => point.date)))]
    .filter(day => Date.parse(day) >= start).sort();
  const samples = dates.map(day => ({
    position: Date.parse(day),
    label: displayDate(day),
    yields: byDate.map(line => line.get(day) ?? null),
  }));

  return <section className="market-panel card" aria-labelledby="trend-heading">
    <header className="market-panel-header">
      <div>
        <h2 id="trend-heading">Daily Treasury yields</h2>
        <p>Compare maturities through time</p>
      </div>
      <label>History range
        <select value={span} onChange={event => setSpan(event.target.value)}>
          <option value="30">30 days</option>
          <option value="90">90 days</option>
          <option value="">All available dates</option>
        </select>
      </label>
    </header>
    {eligible.length ? <>
      <div className="market-series-selection">
        <label>Primary maturity
          <select value={primary} onChange={event => {
            const next = event.target.value;
            setPrimary(next);
            if (next === comparison) setComparison('');
          }}>
            {eligible.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
          </select>
        </label>
        <label>Comparison maturity
          <select value={comparison} onChange={event => setComparison(event.target.value)}>
            <option value="">No comparison</option>
            {eligible.filter(item => item.id !== primary).map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
          </select>
        </label>
      </div>
      <YieldChart key={`${primary}:${comparison}:${span}`} title="Historical daily Treasury par yields"
        samples={samples} labels={lines.map(item => item.label)}
        axisLabels={sample => shortDateFormat.format(new Date(sample.position))}/>
      {dates.length > 0 && <p className="markets-note">{displayDate(dates[0])} – {displayDate(dates[dates.length - 1])}</p>}
    </> : <p className="markets-note">Historical rates are unavailable in this snapshot.</p>}
  </section>;
}

export default function Markets({ data }: { data: MarketSnapshot | undefined }) {
  const series = [...(data?.series ?? [])].sort((left, right) => left.months - right.months);
  const available = Boolean(data?.observed_date && series.some(item => item.yield_pct !== null));
  const keyYields = series.filter(item => [24, 120, 360].includes(item.months));
  const ten = series.find(item => item.months === 120);
  const two = series.find(item => item.months === 24);
  return <section className="markets-page" aria-labelledby="markets-heading">
    <header className="title-row">
      <div>
        <h1 id="markets-heading">Market Intelligence</h1>
        <p>Official daily U.S. Treasury par yields and maturity comparisons.</p>
      </div>
      {data?.source_url && <a className="button" href={data.source_url} aria-label={`Open ${data.source_name} source`}>Official Treasury source</a>}
    </header>
    {available && data?.observed_date ? <>
      <div className="markets-observation">
        <h2>Latest Treasury rates</h2>
        <span>Daily observation <time dateTime={data.observed_date}>{displayDate(data.observed_date)}</time></span>
      </div>
      {data.error && <p className="notice" role="status">The Treasury data refresh failed. Showing the saved observation.</p>}
      <dl className="treasury-headlines">
        {(keyYields.length ? keyYields : series).map(item => <div className="card" key={item.id}>
          <dt>{item.label}</dt><dd>{displayRate(item.yield_pct)}</dd>
          <small>{item.change_bp === null ? 'Daily change unavailable' : `${displayBasis(item.change_bp)} daily change`}</small>
        </div>)}
        {ten && two && <div className="card">
          <dt>10y − 2y spread</dt><dd>{displayBasis(basisPoints(ten.yield_pct, two.yield_pct))}</dd>
          <small>Difference between yields</small>
        </div>}
      </dl>
      <div className="markets-layout">
        <CurvePanel series={series} observedDate={data.observed_date} previousDate={data.previous_date}/>
        <TrendPanel series={series} observedDate={data.observed_date}/>
      </div>
    </> : <p className="notice" role="status">Official Treasury yields are unavailable in this snapshot.</p>}
    <section className="market-panel market-coverage card" aria-labelledby="market-coverage-heading">
      <h2 id="market-coverage-heading">Market coverage</h2>
      <p>Treasury rates are daily observations. Intraday release reactions and market data for equities, currencies, commodities, and Fed funds futures are unavailable.</p>
      {data?.retrieved_at && <p className="markets-note">Treasury data retrieved <time dateTime={data.retrieved_at}>
        {timeFormat.format(new Date(data.retrieved_at))}
      </time></p>}
    </section>
  </section>;
}
