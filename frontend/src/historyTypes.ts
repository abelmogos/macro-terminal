import type { Figure } from './calendar';

export type HistorySummary = {
  change: number | null;
  average: number | null;
  stdev: number | null;
  percentile: number | null;
  min: number | null;
  max: number | null;
  count: number;
  trend: 'rising' | 'falling' | 'flat' | null;
};

export type HistoryPoint = {
  observation_date: string;
  period: string;
  published_date: string;
  event_id: string;
  url: string;
  actual: Figure;
  previous: Figure | null;
  revised: Figure | null;
  estimate: string | null;
  derived: string | null;
  consensus: number | null;
  surprise: number | null;
  surprise_z: number | null;
  revision: number | null;
  vintage_change: number | null;
  forecast_source: string | null;
  forecast_as_of: string | null;
};

export type HistorySeries = {
  id: string;
  indicator: string;
  name: string;
  label: string;
  units: string;
  cadence: 'monthly' | 'quarterly' | 'meeting';
  points: HistoryPoint[];
  stats: { scalar: HistorySummary | null; lower: HistorySummary | null; upper: HistorySummary | null };
};

export type HistorySnapshot = {
  schema_version: 1;
  generated_at: string;
  series: HistorySeries[];
  correlations: { left: string; right: string; value: number; count: number }[];
};
