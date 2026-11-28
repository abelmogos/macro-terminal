import type { Figure } from './calendar';

export type ResearchFigure = {
  label: string;
  units: string;
  actual: Figure;
  previous: Figure | null;
  revised: Figure | null;
  consensus: number | null;
  surprise: number | null;
  forecast_source?: string | null;
  forecast_as_of?: string | null;
};

export type ResearchReport = {
  id: string;
  event_id: string;
  indicator: string;
  name: string;
  title: string;
  period: string;
  published_date: string;
  source_url: string;
  agency: string;
  figures: ResearchFigure[];
  sections: { title: string; paragraphs: string[] }[];
  sources: { label: string; url: string }[];
  ai: { provider: string; model: string } | null;
  markdown_path: string;
  history_url?: string;
  related?: { id: string; title: string; period: string }[];
  disclaimer: string;
  version: string;
  format_version: number;
  scheduled_at?: string | null;
  retrieved_at?: string | null;
};

export type ResearchSnapshot = {
  schema_version: 1;
  reports: ResearchReport[];
};
