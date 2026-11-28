import { DateTime } from 'luxon';
import { countdown, formatFigure, releaseTime } from './calendar';
import type { Release, Snapshot } from './calendar';
import type { MarketSnapshot } from './marketTypes';
import './overview.css';

const publisher: Record<string, string> = { bls: 'BLS', bea: 'BEA', fed: 'Federal Reserve' };

function dayLabel(day: string, format = 'MMM d, yyyy') {
  return DateTime.fromISO(day).toFormat(format);
}

export function LatestFigures({ rows, select }: { rows: Release[]; select: (row: Release) => void }) {
  if (!rows.length) return null;
  return <section className="latest" aria-labelledby="latest-heading">
    <h2 id="latest-heading">Latest published figures</h2>
    <div className="latest-grid">
      {rows.map(row => {
        const release = row.release!;
        const metric = release.metrics[0];
        const value = formatFigure(metric.actual, metric.units);
        return <button className="latest-release card" key={row.id} onClick={() => select(row)}
          aria-label={`View ${row.name} figures, ${value}, ${metric.units}, ${release.period}`}>
          <span>{row.name}</span>
          <strong>{value}</strong>
          <small>{metric.label} · {metric.units}</small>
          <small>{release.period}</small>
        </button>;
      })}
    </div>
  </section>;
}

export function UpcomingList({ rows, zone, now, select }: {
  rows: Release[]; zone: string; now: number; select: (row: Release) => void;
}) {
  return <ol>{rows.map(row => <li key={row.id}>
    <button className="upcoming-row" onClick={() => select(row)}>
      <span className="date-tile">
        <small>{releaseTime(row, zone, 'LLL')}</small>
        <strong>{releaseTime(row, zone, 'dd')}</strong>
      </span>
      <span className="release-text">
        <strong>{row.name}</strong>
        <small>{publisher[row.source] ?? row.agency} · {
          row.scheduled_at ? releaseTime(row, zone, 'h:mm a ZZZZ') : 'Time unavailable'
        }</small>
      </span>
      {row.scheduled_at && <span className="countdown">{countdown(row.scheduled_at, now)}</span>}
    </button>
  </li>)}</ol>;
}

function TreasurySummary({ markets }: { markets?: MarketSnapshot }) {
  const quotes = [24, 120, 360].map(months => markets?.series.find(row => row.months === months));
  const hasYields = quotes.some(row => row?.yield_pct != null);
  return <section className="card overview-panel" aria-labelledby="overview-treasury">
    <header>
      <h2 id="overview-treasury">U.S. Treasury yields</h2>
      <a href="#markets">Market intelligence</a>
    </header>
    {hasYields ? <>
      <dl className="overview-yields">
        {quotes.map((quote, index) => <div key={index}>
          <dt>{quote?.label ?? ['2-year', '10-year', '30-year'][index]}</dt>
          <dd>{quote?.yield_pct != null ? `${quote.yield_pct.toFixed(2)}%` : 'Unavailable'}</dd>
          {quote?.change_bp != null && <dd className={quote.change_bp > 0 ? 'positive' : quote.change_bp < 0 ? 'negative' : ''}>
            {quote.change_bp > 0 ? '+' : ''}{quote.change_bp} bp
          </dd>}
        </div>)}
      </dl>
      <p className="overview-panel-note">
        Daily par yields {markets?.observed_date && <>· <time dateTime={markets.observed_date}>{dayLabel(markets.observed_date)}</time></>}
        {markets?.error && ' · Cached'} {markets && <>· <a href={markets.source_url}>{markets.source_name}</a></>}
      </p>
    </> : <p className="empty">Daily Treasury figures are currently unavailable.</p>}
  </section>;
}

export default function Overview({ snapshot, latest, upcoming, markets, now, zone, stale, error, links, select }: {
  snapshot?: Snapshot; latest: Release[]; upcoming: Release[]; markets?: MarketSnapshot;
  now: number; zone: string; stale: boolean; error: boolean; links: Record<string, string>;
  select: (row: Release) => void;
}) {
  const recent = (snapshot?.events ?? []).flatMap(row => {
    const link = links[row.id] ? `#research/${links[row.id]}` : row.report_url;
    return row.release && link ? [{ row, link, release: row.release }] : [];
  }).sort((a, b) => b.release.published_date.localeCompare(a.release.published_date)).slice(0, 5);
  const incomplete = !!(snapshot?.errors.length || snapshot?.release_errors?.length);

  return <section className="overview" aria-labelledby="overview-title">
    <div className="title-row overview-title">
      <div>
        <h1 id="overview-title">U.S. macro overview</h1>
        <p>Official economic releases, Treasury yields and Federal Reserve decisions.</p>
      </div>
      {snapshot && <span className="overview-time">
        Calendar updated <time dateTime={snapshot.generated_at}>
          {DateTime.fromISO(snapshot.generated_at).setZone(zone).toFormat('MMM d, yyyy · h:mm a ZZZZ')}
        </time>
      </span>}
    </div>
    {error && <p className="notice" role="alert">The calendar feed could not be loaded.</p>}
    {!snapshot && !error && <p role="status">Loading official releases…</p>}
    {(stale || incomplete) && <p className="notice" role="status">
      {incomplete ? 'The latest source refresh was incomplete.' : 'Some calendar data may be stale.'} <a href="#calendar">See calendar source status</a>
    </p>}
    <LatestFigures rows={latest} select={select}/>
    <div className="overview-layout">
      <div className="overview-stack">
        <TreasurySummary markets={markets}/>
        <section className="card overview-panel" aria-labelledby="overview-research">
          <header>
            <h2 id="overview-research">Recent research</h2>
            <a href="#research">Research archive</a>
          </header>
          {recent.length ? <ol className="overview-briefs">{recent.map(({ row, link, release }) => <li key={row.id}>
            <a href={link}><strong>{row.indicator === 'gdp' ? row.title : row.name}</strong><small>{release.period}</small></a>
            <time dateTime={release.published_date}>{dayLabel(release.published_date, 'MMM d')}</time>
          </li>)}</ol> : <p className="empty">There are no linked research briefs in this snapshot.</p>}
        </section>
      </div>
      <section className="upcoming card overview-panel" aria-labelledby="overview-upcoming">
        <header>
          <h2 id="overview-upcoming">Upcoming releases</h2>
          <a href="#calendar">Open calendar</a>
        </header>
        {upcoming.length ? <UpcomingList rows={upcoming} now={now} zone={zone} select={select}/> :
          <p className="empty">There are no upcoming releases in this snapshot.</p>}
      </section>
    </div>
  </section>;
}
