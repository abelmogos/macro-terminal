export type MarketSeries = {
  id: string;
  label: string;
  months: number;
  yield_pct: number | null;
  previous_pct: number | null;
  change_bp: number | null;
  history: { date: string; yield_pct: number }[];
};

export type MarketSnapshot = {
  schema_version: 1;
  observed_date: string | null;
  previous_date: string | null;
  retrieved_at: string | null;
  source_url: string;
  source_name: string;
  error: string | null;
  series: MarketSeries[];
};
