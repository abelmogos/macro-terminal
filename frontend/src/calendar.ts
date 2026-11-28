import { DateTime } from 'luxon';

export type Figure = number | [number, number];
export type Metric = {
  label: string;
  units: string;
  actual: Figure;
  previous: Figure | null;
  revised: Figure | null;
};

export type Release = {
  id: string;
  name: string;
  title: string;
  indicator: string;
  source: string;
  agency: string;
  country: string;
  category: string;
  impact: string;
  units: string;
  source_url: string;
  source_date: string;
  scheduled_at: string | null;
  period: string | null;
  status: string;
  previous: number | null;
  revised: number | null;
  consensus: number | null;
  actual: number | null;
  surprise: number | null;
  report_url: string | null;
  release?: {
    published_date: string;
    period: string;
    url: string;
    metrics: Metric[];
  } | null;
  release_retrieved_at?: string | null;
};

export type Snapshot = {
  schema_version: number;
  generated_at: string;
  sources: Record<string, string>;
  errors: string[];
  release_errors?: string[];
  events: Release[];
};

export function releaseTime(row: Release, zone: string, format: string) {
  return row.scheduled_at
    ? DateTime.fromISO(row.scheduled_at).setZone(zone).toFormat(format)
    : DateTime.fromISO(row.source_date).toFormat(format);
}

export function countdown(instant: string, now: number) {
  const minutes = Math.ceil((Date.parse(instant) - now) / 60_000);
  if (minutes <= 0) return '';
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  return days ? `${days}d ${hours}h` : hours ? `${hours}h ${minutes % 60}m` : `${minutes}m`;
}

export function releaseStatus(row: Release, now: number) {
  if (row.status === 'scheduled') {
    const end = DateTime.fromISO(row.source_date, { zone: 'America/New_York' }).endOf('day');
    if ((row.scheduled_at ? Date.parse(row.scheduled_at) : end.toMillis()) <= now) {
      return 'awaiting release';
    }
  }
  return row.status === 'data_received' ? 'Figures available' : row.status.replaceAll('_', ' ');
}


export function formatFigure(value: Figure | null, units = '') {
  if (value === null) return 'Unavailable';
  const format = new Intl.NumberFormat(undefined, { maximumFractionDigits: 3 });
  const suffix = /(?:%|\bpercent\b)/i.test(units) ? '%' : '';
  return Array.isArray(value)
    ? value.map(bound => format.format(bound) + suffix).join('–')
    : format.format(value) + suffix;
}
