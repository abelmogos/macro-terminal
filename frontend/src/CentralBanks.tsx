import { DateTime } from 'luxon';
import { formatFigure, releaseStatus, releaseTime } from './calendar';
import type { Release } from './calendar';
import { TrendChart } from './History';
import type { HistorySnapshot } from './historyTypes';
import './centralBanks.css';

const fedCalendar = 'https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm';
const fedProjections = 'https://www.federalreserve.gov/monetarypolicy/guide-to-the-summary-of-economic-projections.htm';
const fedHistory = 'https://www.federalreserve.gov/monetarypolicy/fomc_historical.htm';
const rangeLabel = 'Federal funds rate target range';
const eastern = 'America/New_York';
const dateLabel = new Intl.DateTimeFormat(undefined, {
  month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC',
});
const signed = new Intl.NumberFormat(undefined, { signDisplay: 'exceptZero', maximumFractionDigits: 2 });

type Props = {
  events: Release[];
  history: HistorySnapshot | undefined;
  now: number;
  links: Record<string, string>;
  zone?: string;
};

function rate(event: Release | undefined) {
  return event?.release?.metrics.find(metric => metric.label === rangeLabel && Array.isArray(metric.actual));
}

function decisionPassed(event: Release, now: number, easternToday: string) {
  return event.scheduled_at ? Date.parse(event.scheduled_at) <= now : event.source_date < easternToday;
}

function meetingTime(event: Release, zone: string) {
  return event.scheduled_at ? releaseTime(event, zone, 'h:mm a ZZZZ') : 'Time unavailable';
}

function rangeChange(current: Release, previous: Release | undefined) {
  const actual = rate(current)?.actual;
  const prior = rate(previous)?.actual;
  if (!Array.isArray(actual) || !Array.isArray(prior)) return '';
  const [low, high] = actual.map((bound, i) => (bound - prior[i]) * 100);
  if (low === 0 && high === 0) return 'Unchanged from the preceding confirmed decision';
  if (low === high) return `${signed.format(low)} bp since the preceding confirmed decision`;
  return `Lower bound ${signed.format(low)} bp · Upper bound ${signed.format(high)} bp`;
}

function researchUrl(event: Release, links: Record<string, string>) {
  if (links[event.id]) return `#research/${links[event.id]}`;
  return event.report_url?.startsWith('#research/') ? event.report_url : null;
}

function ResearchLink({ event, links }: { event: Release; links: Record<string, string> }) {
  const url = researchUrl(event, links);
  return url ? <a href={url}>Research brief</a> : null;
}

export default function CentralBanks({ events, history, now, links, zone = eastern }: Props) {
  const today = DateTime.fromMillis(now, { zone: eastern }).toISODate() ?? '';
  const meetings = events.filter(event => event.indicator === 'fomc' && event.source === 'fed')
    .sort((left, right) => left.source_date.localeCompare(right.source_date));
  const upcoming = meetings.filter(event =>
    event.status === 'scheduled' && !event.release && !decisionPassed(event, now, today));
  const past = meetings.filter(event =>
    (event.release && event.release.published_date <= today) || decisionPassed(event, now, today)).reverse();
  const confirmed = past.filter(event => event.release && event.release.published_date <= today && rate(event));
  const [latest, prior] = confirmed;
  const latestRate = rate(latest);
  const next = upcoming[0];
  const series = history?.series.find(candidate => candidate.indicator === 'fomc' && candidate.label === rangeLabel);
  const points = series?.points.filter(point => point.published_date <= today && Array.isArray(point.actual)) ?? [];

  return <div className="fed-page">
    <div className="title-row">
      <div><h1>Central Banks</h1><p>Federal Reserve decisions, meeting dates and policy rate history.</p></div>
      <a className="button" href={fedCalendar}>Federal Reserve calendar</a>
    </div>

    <div className="fed-summary">
      <section className="card fed-summary-card" aria-labelledby="fed-rate-heading">
        <h2 id="fed-rate-heading">Latest confirmed target range</h2>
        {latest && latestRate && latest.release ? <>
          <strong className="fed-figure">{formatFigure(latestRate.actual, latestRate.units)}</strong>
          <p>Federal funds rate · <time dateTime={latest.release.published_date}>{dateLabel.format(new Date(latest.release.published_date))}</time></p>
          {prior && <p>{rangeChange(latest, prior)}</p>}
          <div className="fed-links">
            <a href={latest.release.url}>Official statement</a>
            <ResearchLink event={latest} links={links}/>
          </div>
        </> : <p>No published target range is available.</p>}
      </section>
      <section className="card fed-summary-card" aria-labelledby="fed-next-heading">
        <h2 id="fed-next-heading">Next scheduled FOMC decision</h2>
        {next ? <>
          <time className="fed-figure" dateTime={next.scheduled_at ?? next.source_date}>
            {releaseTime(next, zone, 'LLL d, yyyy')}
          </time>
          <p>{meetingTime(next, zone)}</p>
          {next.period?.includes('*') && <p>Scheduled with economic projections</p>}
          <div className="fed-links"><a href={next.source_url}>Official schedule</a></div>
        </> : <p>No upcoming FOMC decision is listed.</p>}
      </section>
    </div>

    <div className="fed-panel-grid">
      <section className="card fed-panel" aria-labelledby="fed-history-heading">
        <div className="fed-panel-header">
          <h2 id="fed-history-heading">Target range history</h2>
          {series && <a href={`#history/${series.id}`}>View in Data Explorer</a>}
        </div>
        {series && points.length ? <TrendChart key={points.at(-1)?.event_id} series={series} points={points}/> :
          <p className="fed-empty">Historical rate decisions are unavailable.</p>}
      </section>
      <section className="card fed-panel" aria-labelledby="fed-documents-heading">
        <div className="fed-panel-header"><h2 id="fed-documents-heading">Federal Reserve documents</h2></div>
        <ul className="fed-documents">
          <li><a href={fedCalendar}>FOMC statements and minutes</a><p>Published statements, minutes and projection materials by meeting.</p></li>
          <li><a href={fedProjections}>Summary of Economic Projections guide</a><p>How to read inflation, growth and policy-rate projections.</p></li>
          <li><a href={fedHistory}>Historical meeting materials</a><p>Federal Reserve records for earlier meetings.</p></li>
        </ul>
      </section>
    </div>

    <section className="card fed-panel" aria-labelledby="fed-meetings-heading">
      <div className="fed-panel-header">
        <h2 id="fed-meetings-heading">Upcoming FOMC meetings</h2>
      </div>
      {upcoming.length ? <ul className="fed-agenda">
        {upcoming.map(event => <li key={event.id}>
          <div>
            <strong>{event.period?.replace('*', '') || releaseTime(event, zone, 'ccc, LLL d, yyyy')}</strong>
            <p>Decision <time dateTime={event.scheduled_at ?? event.source_date}>{releaseTime(event, zone, 'LLL d')}</time>
              {' · '}{meetingTime(event, zone)}{event.period?.includes('*') && ' · Economic projections scheduled'}</p>
          </div>
          <a href={event.source_url}>Official schedule</a>
        </li>)}
      </ul> : <p className="fed-empty">No upcoming meetings in the calendar snapshot.</p>}
    </section>

    <section className="card fed-panel" aria-labelledby="fed-decisions-heading">
      <div className="fed-panel-header"><h2 id="fed-decisions-heading">Past FOMC decisions</h2></div>
      {past.length ? <div className="fed-table" tabIndex={0} role="region" aria-label="Past FOMC decisions table">
        <table>
          <thead><tr><th scope="col">Decision date</th><th scope="col">Target range</th><th scope="col">Status</th><th scope="col">Sources</th></tr></thead>
          <tbody>{past.map(event => {
            const published = event.release && event.release.published_date <= today;
            const target = published ? rate(event) : undefined;
            return <tr key={event.id}>
              <th scope="row"><time dateTime={event.source_date}>{dateLabel.format(new Date(event.source_date))}</time></th>
              <td>{target ? formatFigure(target.actual, target.units) : 'Unavailable'}</td>
              <td className="fed-status">{releaseStatus(event, now)}</td>
              <td><div className="fed-links">
                {published && event.release ? <a href={event.release.url}>Statement</a> : <a href={fedCalendar}>Fed archive</a>}
                {published && <ResearchLink event={event} links={links}/>}
              </div></td>
            </tr>;
          })}</tbody>
        </table>
      </div> : <p className="fed-empty">No past Fed decisions in the calendar snapshot.</p>}
    </section>
  </div>;
}
