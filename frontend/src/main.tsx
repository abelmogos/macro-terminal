import { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import FullCalendar from '@fullcalendar/react';
import dayGridPlugin from '@fullcalendar/daygrid';
import listPlugin from '@fullcalendar/list';
import luxonPlugin from '@fullcalendar/luxon3';
import { DateTime } from 'luxon';
import { formatFigure, releaseStatus, releaseTime } from './calendar';
import type { Release, Snapshot } from './calendar';
import type { HistorySnapshot } from './historyTypes';
import History from './History';
import Research from './Research';
import Overview, { LatestFigures, UpcomingList } from './Overview';
import Markets from './Markets';
import CentralBanks from './CentralBanks';
import Terms from './Terms';
import type { ResearchSnapshot } from './researchTypes';
import type { MarketSnapshot } from './marketTypes';
import './style.css';

const base = import.meta.env.BASE_URL;
const localZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
const agencyNames: Record<string, string> = {
  bls: 'BLS', bea: 'BEA', fed: 'Federal Reserve',
};
const official = [
  ['Bureau of Labor Statistics', 'https://www.bls.gov/schedule/'],
  ['Bureau of Economic Analysis', 'https://www.bea.gov/news/schedule'],
  ['Federal Reserve', 'https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm'],
];

function Details({ row, zone, now, close, researchId }: {
  row: Release; zone: string; now: number; close: () => void; researchId?: string;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  const values = [
    ['Consensus', row.consensus], ['Surprise', row.surprise],
  ] as const;
  return <dialog ref={dialog} onClose={close} aria-labelledby="release-title">
    <div className="detail-top"><span className="eyebrow">{row.agency}</span>
      <form method="dialog"><button type="submit" aria-label="Close release details">Close</button></form>
    </div>
    <h2 id="release-title">{row.name}</h2>
    {row.title !== row.name && <p>{row.title}</p>}
    <dl className="details-grid">
      <div><dt>Release date</dt><dd>{releaseTime(row, zone, 'ccc, LLL d, yyyy')}{row.scheduled_at ? ' · ' + releaseTime(row, zone, 'h:mm a ZZZZ') : ' · Time unavailable'}</dd></div>
      <div><dt>Reporting period</dt><dd>{row.period ?? 'Unavailable'}</dd></div>
      <div><dt>Publication status</dt><dd className="capitalize">{releaseStatus(row, now)}</dd></div>
      <div><dt>Market impact</dt><dd className="capitalize">{row.impact}</dd></div>
      <div><dt>Country</dt><dd>{row.country}</dd></div>

    </dl>
    {row.release ? <div className="metrics">
      <table aria-label="Published figures">
        <thead><tr><th scope="col">Published figure</th><th scope="col">Actual</th><th scope="col">Previous</th><th scope="col">Revised</th></tr></thead>
        <tbody>{row.release.metrics.map(metric => <tr key={`${metric.label}:${metric.units}`}>
          <th scope="row">{metric.label}<small>{metric.units}</small></th>
          {[metric.actual, metric.previous, metric.revised].map((value, index) =>
            <td key={index}>{formatFigure(value, metric.units)}</td>)}
        </tr>)}</tbody>
      </table>
    </div> : <p className="figures-missing">Published figures are unavailable for this event.</p>}
    <dl className="figures">{values.map(([label, value]) =>
      <div key={label}><dt>{label}</dt><dd>{formatFigure(value, row.units)}</dd></div>)}</dl>
    <div className="detail-links">
      {row.release && <a href={row.release.url}>Official bulletin</a>}
      {row.source_url !== row.release?.url && <a href={row.source_url}>Official schedule or indicator</a>}
      {researchId ? <a href={`#research/${researchId}`} onClick={close}>Research report</a> :
        row.report_url && <a href={row.report_url}>Research report</a>}</div>
  </dialog>;
}

const navigation = [
  ['overview', 'Overview'],
  ['calendar', 'Calendar'],
  ['research', 'Research'],
  ['markets', 'Markets'],
  ['history', 'Data Explorer'],
  ['central-banks', 'Central Banks'],
  ['methodology', 'Methodology'],
  ['terms', 'Terms'],
] as const;

function currentPage(hash: string) {
  const route = hash.slice(1).split('/')[0];
  return navigation.find(([id]) => id === route)?.[0] ?? 'overview';
}

function Methodology() {
  return <section className="method card">
    <h1>Methodology</h1>
    <h2>Official release schedules</h2>
    <p>The calendar combines the BLS and BEA subscription feeds with the Federal Reserve’s meeting and monthly calendars.</p>
    <ul>{official.map(([name, url]) => <li key={url}><a href={url}>{name}</a></li>)}</ul>
    <h2>Release dates and times</h2>
    <p>Timed releases convert from the publisher’s schedule to your selected time zone. Date-only entries use the publisher’s date and display no countdown. Reporting periods appear where the schedule identifies them.</p>
    <h2>Publication status</h2>
    <p>“Figures available” means the collector verified a matching official bulletin. “Awaiting release” means the scheduled time passed and the calendar has yet to confirm figures. “Postponed” flags a listing that the source removed or marked cancelled.</p>
    <h2>Market impact and figures</h2>
    <p>Each figure comes from the linked bulletin and reflects what that bulletin reported for that release. Previous values use the comparison reported in the same bulletin. Revised values appear when the bulletin provides a comparable revision. Market impact ratings come from the indicator configuration.</p>
    <h2>Treasury yields</h2>
    <p>Market Intelligence uses daily U.S. Treasury par yield observations. Daily changes are the difference between published observations for the same maturity, in basis points. The data has no intraday timestamps for release reactions.</p>
    <h2>Historical calculations</h2>
    <p>Charts use the latest captured bulletin estimate for each reporting period. The observation table and downloads retain earlier estimates and their publication dates. Rolling statistics use up to 12 observations. The percentile ranks the latest figure against earlier comparable observations. A missing release creates a gap.</p>
    <p>Previous-period revisions are the revised value minus the previously reported value in the same bulletin. A same-period estimate change compares consecutive bulletins for that period. Consensus and surprises appear in History when a sourced forecast is supplied for the exact release and series.</p>
  </section>;
}

function App() {
  const [snapshot, setSnapshot] = useState<Snapshot>();
  const [error, setError] = useState(false);
  const [hash, setHash] = useState(() => location.hash);
  const page = currentPage(hash);
  const historySeriesId = hash.startsWith('#history/') ? hash.slice('#history/'.length) : undefined;
  const researchId = hash.startsWith('#research/') ? hash.slice('#research/'.length) : undefined;
  const [research, setResearch] = useState<ResearchSnapshot>();
  const [researchError, setResearchError] = useState(false);
  const [researchLinks, setResearchLinks] = useState<Record<string, string>>({});
  const [history, setHistory] = useState<HistorySnapshot>();
  const [historyError, setHistoryError] = useState(false);
  const [markets, setMarkets] = useState<MarketSnapshot>();
  const [marketsError, setMarketsError] = useState(false);
  const [zone, setZone] = useState('America/New_York');
  const [query, setQuery] = useState('');
  const [country, setCountry] = useState('');
  const [category, setCategory] = useState('');
  const [impact, setImpact] = useState('');
  const [view, setView] = useState('dayGridMonth');
  const [rangeTitle, setRangeTitle] = useState('');
  const [selected, setSelected] = useState<Release>();
  const [now, setNow] = useState(Date.now);
  const [theme, setTheme] = useState(() => localStorage.getItem('macro-theme') === 'light' ? 'light' : 'dark');
  const [copyStatus, setCopyStatus] = useState('');
  const calendar = useRef<FullCalendar>(null);
  const feedUrl = new URL(base + 'calendar/macro-terminal.ics', location.href).href;

  useEffect(() => {
    const controller = new AbortController();
    fetch(base + 'calendar/events.json', { signal: controller.signal })
      .then(response => { if (!response.ok) throw Error('Calendar unavailable'); return response.json(); })
      .then(data => {
        if (data.schema_version !== 1 || !Array.isArray(data.events)) throw Error('Calendar unavailable');
        setSnapshot(data);
      }).catch(() => { if (!controller.signal.aborted) setError(true); });
    fetch(base + 'calendar/research/index.json', { signal: controller.signal })
      .then(response => response.ok ? response.json() : null)
      .then(data => { if (data?.schema_version === 1 && data.links) setResearchLinks(data.links); })
      .catch(() => { /* The calendar remains available without the optional research index. */ });
    const timer = window.setInterval(() => setNow(Date.now()), 15_000);
    const hashChange = () => setHash(location.hash);
    window.addEventListener('hashchange', hashChange);
    return () => { controller.abort(); clearInterval(timer); window.removeEventListener('hashchange', hashChange); };
  }, []);

  useEffect(() => { document.documentElement.dataset.theme = theme; localStorage.setItem('macro-theme', theme); }, [theme]);

  useEffect(() => {
    if ((page !== 'history' && page !== 'central-banks') || history) return;
    const controller = new AbortController();
    setHistoryError(false);
    fetch(base + 'calendar/analytics/history.json', { signal: controller.signal })
      .then(response => { if (!response.ok) throw Error('History unavailable'); return response.json(); })
      .then(data => {
        if (data.schema_version !== 1 || !Array.isArray(data.series)) throw Error('History unavailable');
        setHistory(data);
      }).catch(() => { if (!controller.signal.aborted) setHistoryError(true); });
    return () => controller.abort();
  }, [page, history]);

  useEffect(() => {
    if (page !== 'research' || research) return;
    const controller = new AbortController();
    setResearchError(false);
    fetch(base + 'calendar/research/reports.json', { signal: controller.signal })
      .then(response => { if (!response.ok) throw Error('Research unavailable'); return response.json(); })
      .then(data => {
        if (data.schema_version !== 1 || !Array.isArray(data.reports)) throw Error('Research unavailable');
        setResearch(data);
      }).catch(() => { if (!controller.signal.aborted) setResearchError(true); });
    return () => controller.abort();
  }, [page, research]);

  useEffect(() => {
    if ((page !== 'overview' && page !== 'markets') || markets) return;
    const controller = new AbortController();
    setMarketsError(false);
    fetch(base + 'calendar/markets.json', { signal: controller.signal })
      .then(response => { if (!response.ok) throw Error('Market data unavailable'); return response.json(); })
      .then(data => {
        if (data.schema_version !== 1 || !Array.isArray(data.series)) throw Error('Market data unavailable');
        setMarkets(data);
      }).catch(() => { if (!controller.signal.aborted) setMarketsError(true); });
    return () => controller.abort();
  }, [page, markets]);

  const rows = snapshot?.events ?? [];
  const viewZone = zone === 'local' ? localZone : zone;
  const latestByIndicator = new Map<string, Release>();
  for (const row of rows) {
    const previous = latestByIndicator.get(row.indicator)?.release;
    if (row.release && (!previous || row.release.published_date > previous.published_date)) {
      latestByIndicator.set(row.indicator, row);
    }
  }
  const latest = [...latestByIndicator.values()].sort((left, right) =>
    right.source_date.localeCompare(left.source_date));
  const categories = [...new Set(rows.map(row => row.category))].sort();
  const countries = [...new Set(rows.map(row => row.country))].sort();
  const needle = query.trim().toLowerCase();
  const filtered = rows.filter(row =>
    (!country || row.country === country) && (!category || row.category === category) &&
    (!impact || row.impact === impact) &&
    [row.name, row.title, row.agency, row.period, row.category, row.country].join(' ').toLowerCase().includes(needle));
  const easternDate = DateTime.fromMillis(now, { zone: 'America/New_York' }).toISODate()!;
  const scheduled = (page === 'calendar' ? filtered : rows).filter(row => row.status === 'scheduled' && (
    row.scheduled_at ? Date.parse(row.scheduled_at) > now
      : row.source_date >= easternDate
  ));
  const upcoming = scheduled.slice(0, 6);
  const stale = snapshot && (!Object.keys(snapshot.sources).length ||
    Object.values(snapshot.sources).some(stamp => now - Date.parse(stamp) > 30 * 3600_000));

  async function copyFeed() {
    try {
      await navigator.clipboard.writeText(feedUrl);
      setCopyStatus('Subscription URL copied.');
    } catch {
      setCopyStatus('Copy the subscription URL below.');
    }
  }

  return <>
    <header className="shell-header">
      <div className="header-inner">
        <a className="brand" href="#overview"><span className="brand-icon" aria-hidden="true"><i/><i/><i/><i/></span>Macro<span> Terminal</span></a>
        <nav className="primary-nav" aria-label="Main navigation">
          {navigation.map(([route, label]) => <a key={route} href={`#${route}`}
            aria-current={page === route ? 'page' : undefined}>{label}</a>)}
        </nav>
        <button className="theme" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? 'Light mode' : 'Dark mode'}</button>
      </div>
    </header>
    <main>
      {page === 'overview' ? <Overview snapshot={snapshot} latest={latest} upcoming={upcoming}
        markets={markets} now={now} zone={viewZone} stale={!!stale} error={error}
        links={researchLinks} select={setSelected}/> : page === 'markets' ? <>
          {marketsError && <p className="notice" role="alert">The market snapshot could not be loaded.</p>}
          <Markets data={markets}/>
        </> : page === 'central-banks' ? <>
          {error && <p className="notice" role="alert">The schedule snapshot could not be loaded.</p>}
          <CentralBanks events={rows} history={history} now={now} links={researchLinks} zone={viewZone}/>
        </> : page === 'terms' ? <Terms/> : page === 'methodology' ? <Methodology/> : page === 'research' ?
        research ? <Research data={research} resolvedId={researchId}/> :
          <section className="method card"><h1>Research</h1>
            <p role={researchError ? 'alert' : 'status'}>{researchError ?
              'Research briefs could not be loaded. Reload to try again.' : 'Loading research briefs…'}</p>
          </section> : page === 'history' ?
        history ? <History key={historySeriesId} data={history} initialSeriesId={historySeriesId}/> :
          <section className="method card"><h1>Historical analysis</h1>
            <p role={historyError ? 'alert' : 'status'}>{historyError ?
              'The historical data could not be loaded. Reload to try again.' : 'Loading historical data…'}</p>
          </section> : <>
        <div className="title-row">
          <div><h1>Economic Calendar</h1><p>Track scheduled U.S. economic releases and Federal Reserve decisions.</p></div>
          <div className="feed-actions">
            <a className="button" href={feedUrl} download>Download ICS</a>
            <button onClick={copyFeed}>Copy subscription URL</button>
          </div>
        </div>
        {copyStatus && <div className="notice" role="status">{copyStatus} <a href={feedUrl}>{feedUrl}</a></div>}
        {error && <p className="notice" role="alert">The calendar feed could not be loaded. Reload to try again.</p>}
        {(stale || !!snapshot?.errors.length) && <p className="notice" role="status">
          {snapshot?.errors.length ? `Last refresh failed for ${snapshot.errors.map(id => agencyNames[id] ?? id).join(', ')}. ` : ''}
          {stale ? 'One or more schedules may be stale. ' : ''}Check the official sources for the latest dates.
        </p>}
        {!!snapshot?.release_errors?.length && <p className="notice" role="status">
          Figure collection was incomplete for {snapshot.release_errors.map(id => agencyNames[id] ?? id).join(', ')}. Previously confirmed figures are still available.
        </p>}
        <LatestFigures rows={latest} select={setSelected}/>
        <section className="filters card" aria-label="Calendar filters">
          <label className="search">Search releases<input type="search" placeholder="Indicator, agency or reporting period" value={query} onChange={event => setQuery(event.target.value)}/></label>
          <label>Country<select value={country} onChange={event => setCountry(event.target.value)}><option value="">All countries</option>{countries.map(value => <option key={value}>{value}</option>)}</select></label>
          <label>Category<select value={category} onChange={event => setCategory(event.target.value)}><option value="">All categories</option>{categories.map(value => <option key={value}>{value}</option>)}</select></label>
          <label>Market impact<select value={impact} onChange={event => setImpact(event.target.value)}><option value="">All levels</option>{['High', 'Medium', 'Low'].map(value => <option value={value.toLowerCase()} key={value}>{value}</option>)}</select></label>
          <label>Time zone<select value={zone} onChange={event => setZone(event.target.value)}><option value="America/New_York">Eastern Time</option><option value="America/Chicago">Central Time</option><option value={localZone === 'America/New_York' || localZone === 'America/Chicago' ? 'local' : localZone}>Local time</option></select></label>
        </section>
        <div className="workspace">
          <section className="calendar card" aria-label="Release calendar">
            <div className="calendar-toolbar">
              <div className="date-control">
                <button aria-label="Previous date range" onClick={() => calendar.current?.getApi().prev()}>‹</button>
                <button aria-label="Next date range" onClick={() => calendar.current?.getApi().next()}>›</button>
                <button onClick={() => calendar.current?.getApi().today()}>Today</button>
              </div>
              <h2 aria-live="polite">{rangeTitle}</h2>
              <div className="view-control" aria-label="Calendar view">
                {Object.entries({ dayGridMonth: 'Month', listWeek: 'Week', listDay: 'Day' }).map(([key, label]) =>
                  <button key={key} aria-pressed={view === key} onClick={() => { calendar.current?.getApi().changeView(key); setView(key); }}>{label}</button>)}
              </div>
            </div>
            <FullCalendar ref={calendar} plugins={[dayGridPlugin, listPlugin, luxonPlugin]}
              initialView={view} headerToolbar={false} timeZone={zone} firstDay={1} fixedWeekCount={false}
              height="auto" dayMaxEvents={3} noEventsText={snapshot ? 'No releases in this period' : 'Schedule unavailable'}
              datesSet={info => setRangeTitle(info.view.title)}
              eventTimeFormat={{ hour: 'numeric', minute: '2-digit', meridiem: 'short' }}
              events={filtered.map(row => ({
                id: row.id, title: row.name, start: row.scheduled_at ?? row.source_date,
                allDay: !row.scheduled_at, className: ['release-event', row.indicator, row.status],
                interactive: true, extendedProps: { row },
              }))}
              eventClick={info => setSelected(info.event.extendedProps.row)}
            />
            <div className="calendar-footer">
              <span>{snapshot ? `${filtered.length} matching releases across all dates` : error ? 'Calendar unavailable' : 'Loading official schedules…'}</span>
              <span>U.S. economic releases</span>
            </div>
          </section>
          <aside className="upcoming card">
            <div className="upcoming-header"><h2>Upcoming releases</h2></div>
            {upcoming.length ? <UpcomingList rows={upcoming} now={now} zone={viewZone} select={setSelected}/> :
              <p className="empty">{snapshot ? 'No upcoming releases match these filters.' : 'Awaiting calendar feed.'}</p>}
            <div className="source-note">
              <h3>Schedule sources</h3>
              {official.map(([name, url]) => <a key={url} href={url}>{name}</a>)}
              {snapshot && <details className="sync-times">
                <summary>Last successful source syncs</summary>
                {Object.entries(snapshot.sources).map(([id, stamp]) =>
                  <small key={id}>{agencyNames[id] ?? id} · {DateTime.fromISO(stamp).setZone(zone).toFormat('LLL d, yyyy · h:mm a ZZZZ')}</small>)}
              </details>}
            </div>
          </aside>
        </div>
      </>}
      <footer>Macro Terminal <span>·</span> Economic research tools</footer>
    </main>
    {selected && <Details row={selected} zone={viewZone} now={now} close={() => setSelected(undefined)} researchId={researchLinks[selected.id]}/>}
  </>;
}

createRoot(document.getElementById('root')!).render(<App/>);
