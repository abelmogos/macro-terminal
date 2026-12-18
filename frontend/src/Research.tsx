import { useEffect, useRef, useState } from 'react';
import type { MouseEvent, Ref } from 'react';
import { formatFigure } from './calendar';
import type { Figure } from './calendar';
import type { ResearchSnapshot } from './researchTypes';
import './research.css';

const base = import.meta.env.BASE_URL;
const pageSize = 10;
const calendarDate = new Intl.DateTimeFormat(undefined, {
  year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC',
});
const calendarTime = new Intl.DateTimeFormat(undefined, {
  year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
  timeZone: 'UTC', timeZoneName: 'short',
});

type Brief = ResearchSnapshot['reports'][number];
type Section = Brief['sections'][number];

function reportHash(id: string) {
  return `#research/${encodeURIComponent(id)}`;
}

function PublishedDate({ iso, includeTime = false }: { iso: string; includeTime?: boolean }) {
  return <time dateTime={iso}>{(includeTime ? calendarTime : calendarDate).format(new Date(iso))}</time>;
}

function NumberCell({ value, units, difference = false }: { value: Figure | null; units: string; difference?: boolean }) {
  if (value === null) return <span className="brief-value-unavailable" aria-label="Unavailable">—</span>;
  if (difference && /%|\bpercent\b/i.test(units)) return <>{formatFigure(value)} pp</>;
  return <>{formatFigure(value, units)}</>;
}

function BriefFigures({ report }: { report: Brief }) {
  const hasForecasts = report.figures.some(figure => figure.consensus !== null);
  return <section className="brief-section" aria-labelledby="brief-figures">
    <h3 id="brief-figures">Key economic figures</h3>
    <div className="brief-table-scroll" role="region" tabIndex={0} aria-label="Scrollable figure table">
      <table aria-label={`${report.name} key economic figures`}>
        <thead><tr>
          <th scope="col">Indicator</th>
          <th scope="col">Actual</th>
          <th scope="col">Consensus</th>
          <th scope="col">Previous</th>
          <th scope="col">Revised</th>
          <th scope="col">Surprise</th>
        </tr></thead>
        <tbody>{report.figures.map(figure => <tr key={`${figure.label}:${figure.units}`}>
          <th scope="row">{figure.label}<small>{figure.units}</small></th>
          <td><NumberCell value={figure.actual} units={figure.units}/></td>
          <td><NumberCell value={figure.consensus} units={figure.units}/>
            {figure.forecast_source && <small><a href={figure.forecast_source}>Forecast source</a></small>}
            {figure.forecast_as_of && <small>As of <PublishedDate iso={figure.forecast_as_of} includeTime/></small>}
          </td>
          <td><NumberCell value={figure.previous} units={figure.units}/></td>
          <td><NumberCell value={figure.revised} units={figure.units}/></td>
          <td><NumberCell value={figure.surprise} units={figure.units} difference/></td>
        </tr>)}</tbody>
      </table>
    </div>
    {!hasForecasts && <p className="brief-note">Consensus forecasts and surprises are unavailable for this release.</p>}
  </section>;
}

function BriefSection({ section, historyUrl, emphasized = false }: {
  section: Section; historyUrl?: string; emphasized?: boolean;
}) {
  return <section className={emphasized ? "brief-section brief-meaning" : "brief-section"}>
    <h3>{section.title}</h3>
    {section.paragraphs.map((paragraph, index) => <p key={index}>{paragraph}</p>)}
    {section.title === 'Historical analysis' && <p><a href={historyUrl ?? "#history"}>Explore historical charts</a></p>}
  </section>;
}

function BriefArticle({ report, titleRef }: {
  report: Brief;
  titleRef: Ref<HTMLHeadingElement>;
}) {
  const summary = report.sections.find(section => section.title.toLowerCase() === 'executive summary');
  const meaning = report.sections.find(section => section.title === 'What this means');
  return <article className="brief-article card" aria-labelledby="brief-title">
    <header className="brief-article-header">
      <p className="brief-metadata">{report.agency} <span aria-hidden="true">·</span> <PublishedDate iso={report.published_date}/></p>
      <h2 id="brief-title" ref={titleRef} tabIndex={-1}>{report.title}</h2>
      <p className="brief-period">Reporting period <strong>{report.period}</strong></p>
      <div className="feed-actions">
        <a className="button" href={report.source_url}>Official bulletin</a>
        <a className="button" href={base + report.markdown_path} download>Download Markdown</a>
      </div>
    </header>
    {summary && <BriefSection section={summary}/>}
    {meaning && <BriefSection section={meaning} emphasized/>}
    <BriefFigures report={report}/>
    {report.sections.filter(section => section !== summary && section !== meaning).map(section =>
      <BriefSection section={section} historyUrl={report.history_url} key={section.title}/>)}
    {!!report.related?.length && <section className="brief-section" aria-labelledby="brief-related-list">
      <h3 id="brief-related-list">Related briefs</h3>
      <ul>{report.related.map(related =>
        <li key={related.id}><a href={reportHash(related.id)}>{related.title} · {related.period}</a></li>)}</ul>
    </section>}
    <section className="brief-section" aria-labelledby="brief-source-list">
      <h3 id="brief-source-list">Source documents</h3>
      <ul>{report.sources.map(source =>
        <li key={`${source.url}:${source.label}`}><a href={source.url}>{source.label}</a></li>)}</ul>
      {(report.scheduled_at || report.retrieved_at || report.version) && <dl className="brief-provenance">
        {report.scheduled_at && <div><dt>Scheduled release</dt>
          <dd><PublishedDate iso={report.scheduled_at} includeTime/></dd></div>}
        {report.retrieved_at && <div><dt>Bulletin retrieved</dt>
          <dd><PublishedDate iso={report.retrieved_at} includeTime/></dd></div>}
        {report.version && <div><dt>Brief version</dt><dd><code>{report.version}</code></dd></div>}
      </dl>}
      <p className="brief-note">
        {report.ai
          ? `Commentary selected by ${report.ai.model} (${report.ai.provider}) and manually approved.`
          : 'Generated from release figures and Macro Terminal’s research templates.'}
      </p>
      {report.disclaimer && <p className="brief-note">{report.disclaimer}</p>}
    </section>
  </article>;
}

export default function Research({ data, resolvedId }: { data: ResearchSnapshot; resolvedId?: string }) {
  const [query, setQuery] = useState('');
  const [indicator, setIndicator] = useState('');
  const [pageIndex, setPageIndex] = useState<number>();
  const titleRef = useRef<HTMLHeadingElement>(null);
  const focusAfterChange = useRef<string | undefined>(undefined);
  const indicators = [...new Map(data.reports.map(report => [report.indicator, report.name]))]
    .sort(([, left], [, right]) => left.localeCompare(right));
  const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const filtered = data.reports.filter(report => {
    if (indicator && report.indicator !== indicator) return false;
    if (!terms.length) return true;
    const text = [
      report.title, report.period, report.agency, report.published_date,
      ...report.figures.map(figure => figure.label),
      ...report.sections.flatMap(section => [section.title, ...section.paragraphs]),
    ].join(' ').toLowerCase();
    return terms.every(term => text.includes(term));
  });
  const lastPage = Math.max(0, Math.ceil(filtered.length / pageSize) - 1);
  const selectedIndex = filtered.findIndex(report => report.id === resolvedId);
  const initialPage = Math.max(0, Math.floor(selectedIndex / pageSize));
  const currentPage = Math.min(pageIndex ?? initialPage, lastPage);
  const start = currentPage * pageSize;
  const visible = filtered.slice(start, start + pageSize);
  const selected = resolvedId ? data.reports.find(report => report.id === resolvedId) : visible[0];

  useEffect(() => {
    if (!resolvedId || focusAfterChange.current !== resolvedId) return;
    titleRef.current?.focus();
    focusAfterChange.current = undefined;
  }, [resolvedId]);

  function resetPage() {
    setPageIndex(undefined);
    if (resolvedId) location.hash = '#research';
  }

  function selectReport(event: MouseEvent<HTMLAnchorElement>, id: string) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (resolvedId === id) titleRef.current?.focus();
    else focusAfterChange.current = id;
  }

  return <section className="research-page" aria-labelledby="research-heading">
    <header className="title-row">
      <div>
        <h1 id="research-heading">Research</h1>
        <p>Browse economic release briefs with published figures, historical comparisons, and source links.</p>
      </div>
      {resolvedId && <a className="button" href="#research" onClick={() => setPageIndex(undefined)}>Latest briefs</a>}
    </header>
    <section className="research-filters card" aria-label="Research filters">
      <label>Search briefs
        <input type="search" placeholder="Title, period, or keyword" value={query}
          onChange={event => { setQuery(event.target.value); resetPage(); }}/>
      </label>
      <label>Indicator
        <select value={indicator} onChange={event => { setIndicator(event.target.value); resetPage(); }}>
          <option value="">All indicators</option>
          {indicators.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
      </label>
    </section>
    <div className="research-layout">
      <aside className="brief-directory card" aria-labelledby="brief-directory-title">
        <header className="brief-directory-header">
          <h2 id="brief-directory-title">Release briefs</h2>
          <p aria-live="polite">{filtered.length
            ? `${start + 1}–${start + visible.length} of ${filtered.length}`
            : 'No matching briefs'}</p>
        </header>
        <ul>{visible.map(report => <li key={report.id}>
          <a href={reportHash(report.id)} aria-current={selected?.id === report.id ? 'true' : undefined}
            onClick={event => selectReport(event, report.id)}>
            <strong>{report.title}</strong>
            <span>{report.period} <span aria-hidden="true">·</span> <PublishedDate iso={report.published_date}/></span>
          </a>
        </li>)}</ul>
        {lastPage > 0 && <div className="brief-pagination">
          <button disabled={!currentPage} onClick={() => setPageIndex(currentPage - 1)}>Newer</button>
          <button disabled={currentPage >= lastPage} onClick={() => setPageIndex(currentPage + 1)}>Older</button>
        </div>}
      </aside>
      {selected ? <BriefArticle report={selected} titleRef={titleRef}/>
        : resolvedId && <p className="notice" role="status">This brief is unavailable. Choose a release from the archive.</p>}
    </div>
  </section>;
}
