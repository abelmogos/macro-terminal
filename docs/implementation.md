# Implementation plan

| Phase | Scope |
| --- | --- |
| 1. Foundation | Python 3.12 and TypeScript/React/Vite build, YAML source registry, tests, documentation, GitHub Actions and Pages workflow. |
| 2. Schedule calendar | Official schedule adapters, validated event model, SQLite reconciliation, static JSON and ICS exports, interactive calendar. |
| 3. Release collection | Collect and backfill official bulletin figures for the five initial indicators. Verify publication date, metric and reference period before linking records. |
| 4. Quantitative research | Compute growth, revisions and surprises with explicit vintage and unit semantics. Add historical charts and CSV/Parquet exports. |
| 5. Research generation | Build deterministic reports first. Add optional AI providers with structured validation, disclosures and an approval mode. |
| 6. Automated research | Stage official releases, historical datasets, and reports together. Validate them before updating the static bundle and deploying through GitHub Actions. |
| 7. Website expansion | Expose the calendar and research alongside the overview, Treasury market intelligence, Data Explorer and Federal Reserve dashboards. |
| 8. Expansion | Add PPI and JOLTS coverage. Verify the stored publication, staged rebuild and production app in CI. |

## Schedule data contract

The CLI downloads official documents over HTTPS with bounded timeouts and retries. Each complete source result is validated before a per-source SQLite transaction. A failed source leaves its prior records intact. JSON is the browser data feed and CI restore point. ICS reuses stable identities and changes sequence numbers when dates, times, source links or cancellation state change.

BLS and BEA records preserve publisher UIDs. Fed event identifiers use the scheduled meeting start date. If a Fed meeting moves to a new start date, the withdrawn future event remains marked postponed and the new listing gets its own identifier. Feeds that change UIDs behave similarly. Retained past entries represent the schedule last observed.

BLS ICS entries are matched by release date to reference months in the official release tables when a corresponding row exists. BEA periods come from the published titles when identifiable. Fed decision dates come from the last scheduled meeting day in the official calendar. For decisions within 92 days of the sync, the collector checks the Fed monthly calendar for exact times and retains previously observed times for unchanged dates. Remaining Fed entries use all-day ICS dates. The Fed adapter skips notation votes.

Market impact is assigned in configuration. Publication timestamps and results require separate evidence. The UI transitions elapsed schedule entries to **Awaiting release**. Matched bulletins move the event to **Figures available**. The calendar still displays its release-event fields. History computes surprise only when an attributed pre-release forecast matches the exact series and event. Research report URLs are populated in a later phase. If a future schedule entry disappears, **Postponed** flags the withdrawal pending official confirmation.

## Bulletin data contract

BLS payrolls, CPI, PPI and JOLTS, BEA GDP and PCE, and Federal Reserve decisions are sourced from release-specific official publications. Confirmed events retain the linked bulletin, publication date, retrieval time and ordered metric values with units. The first metric is the headline shown in **Latest published figures**. Ranges retain their two bounds. Historical figures reflect the linked bulletin vintage, including prior-period revisions when explicitly supported. Automated consensus and market-data providers are outside this release.

The collector skips future and postponed entries. It validates the bulletin date before attaching data, and stores the first confirmed payload against the event ID. Normal syncs check the last 45 days for missing figures. A larger explicit backfill can include historical dates still represented in the calendar. Older bulletins can be missing, changed or outside published feed coverage.

## Quantitative history

- **Series and observations.** Metric, indicator and exact units identify a comparable series. Reporting dates and publication dates are separate. The chart and comparisons choose the latest captured estimate for each reporting period, while the table and exports retain earlier estimates. Missing months or quarters are not filled.
- **Growth.** Bulletin rates retain their original frequencies and adjustments. Annualized real GDP growth converts to quarter-over-quarter via the fourth root. An estimated year-over-year GDP series compounds four contiguous quarterly rates available at each publication date and may combine rounded rates from multiple vintages. Wages use the preceding month’s level when the same bulletin supplies it and the year-ago level available at publication when supported.
- **Change and revisions.** Change is the latest observation minus the preceding available comparable observation. Previous-period revisions are revised minus previous within that bulletin. Same-period estimate changes compare consecutive estimates of the same reference period. Percentage rate differences are percentage points. Fed bounds are tracked and summarized individually.
- **Distribution.** Average, minimum, maximum and sample standard deviation use the last 12 available observations or the full shorter history. The latest percentile uses prior comparable observations, with half-weight for ties. Pearson correlations use latest-estimate scalar pairs of the same cadence with at least six overlapping reporting periods and variation in both series.
- **Surprises.** Actual minus consensus uses the exact release and units. A standardized surprise uses the mean and sample standard deviation of at least three strictly earlier surprises for the same series and estimate stage. Missing forecasts and inadequate samples remain empty.
- **Files.** `frontend/public/calendar/analytics` contains `history.json`, `history.csv`, and `history.parquet`. Every observation includes its source URL, reference period and publication date. The original and derived series identify their units and calculation. No API key is needed to open the included snapshot.

To supply manually attributed consensus, pass `--forecasts PATH` or create `config/forecasts.json` when its contents can be shared with the project. The JSON is an array of objects with `event_id`, `series_id`, `consensus` (number in the series' exact units), `source_url`, and `as_of` (ISO timestamp with an explicit offset, earlier than the scheduled release time). The CSV gives exact IDs. A forecast is ignored for periods still awaiting figures and validated against a scalar series once figures exist. Use `--history-only` to regenerate the files with no network requests.

## Research briefs

The Phase 5 command reads `events.json` and builds one deterministic brief per verified release. It uses official figures and strictly earlier publication dates for historical context. Multiple GDP estimates remain separate reports. Tables distinguish prior-period revisions, sourced consensus and calculated surprises. The history link opens the interactive archive. Observed market reactions remain unavailable until verified market prices are integrated. Policy implications and scenarios are conditional.

A second validation step requires an exact match to the bulletin date, period, metrics and official citation. Any consensus and surprise must match a pre-release forecast and its provenance. Markdown filenames contain a content hash. Generating a new version leaves earlier Markdown files intact. JSON and Markdown are static artifacts and can be viewed with no credential.

Optional AI providers receive the structured report evidence and fixed candidate commentary. Only a strict, short list of approved IDs is accepted. Numerical fields or free-form model text cannot alter a brief. The generator prints pending selections for review and writes them outside the public folder. Explicit approval attaches a selection to the exact generated report version. If the evidence changes, approval must be repeated. Live provider access requires user credentials.

## Automated publication

`python -m macro_terminal.publish` is the single scheduled entry point. A fresh working SQLite database is seeded from the previous normalized release snapshot. Schedule polling and bulletin retrieval use existing HTTP timeouts and retries. A confirmed bulletin drives report generation. Elapsed scheduled events without verified figures stay awaiting release and get no report link.

The publisher verifies the JSON calendar, ICS, historical JSON/CSV/Parquet, research index, public briefs and Markdown before replacing the generated directory. It carries over prior verified release payloads and Markdown versions. A partial source outage retains the affected source's cached data and shows a source warning. If all schedule providers fail, validation fails or installation is interrupted, the prior bundle is retained or restored. The published directory contains normalized bulletin figures, publisher URLs and retrieval metadata. Raw HTML, private drafts and SQLite files remain outside the static site.

GitHub Actions serializes scheduled, push and manual runs. It builds the Vite site before advancing the repository and deploys only after the validated data is persisted. A default branch change blocks a competing write. The `preview_only` input performs validation without persisting or deploying. `release_days` controls the historical window for missing bulletins, and a later run retries eligible releases whose figures remain unavailable. A template correction can be generated by updating the template and running publication again. Historical release vintages remain tied to their original evidence.

Scheduled reports are deterministic. If a brief already contains reviewed commentary, the generator can reconstruct it from its approved option IDs, provider and model only when its current evidence digest matches. Private proposals and credentials are never part of the deploy artifact. Treasury daily yields are refreshed during publication. Live AI drafting stays outside this workflow.

## Public dashboard and market coverage

The static site uses fragment navigation with relative data and asset URLs. The overview shows the latest verified release from each indicator, linked research, upcoming scheduled releases, and daily Treasury figures. The Data Explorer retains the historical series, comparisons and exports. Central Banks combines published FOMC ranges and linked statements with official meeting dates and Fed document archives.

Market Intelligence reads official Treasury par yield CSVs. The included snapshot shows daily observations, using the preceding published business-day observation for basis-point comparisons and leaving unavailable maturities blank. The publisher validates the data before replacement, retains the last valid Treasury snapshot on retrieval failure and marks it cached. These data cannot measure intraday market reactions or attribute a daily move to an economic release. Equity, commodity, currency, volatility and futures feeds require separate verified redistribution sources.

## Release verification and expanded indicators

PPI uses published final-demand monthly and annual changes and preserves the distinct index excluding food, energy and trade services. JOLTS uses the published seasonally adjusted national vacancy and turnover tables. The headline level is in thousands of openings. Counts are separate from their rates, and openings are a month-end stock while hires, quits and layoffs are monthly flows. Only exact, supported prior-month revisions appear as revisions. A cancelled or missing bulletin remains absent.

The PR workflow validates both the actual stored public artifacts and a separate offline staged rebuild. It runs Chromium against the production site under a repository subpath. Tests cover history exports, schedule and bulletin date integrity, report links and downloads, keyboard and mobile interactions, and preservation of prior reports after a failed publication. The validator checks recorded bulletin retrieval times against their release date, known schedule and snapshot creation time.

## Credentials and provider decisions

Deterministic Phases 1–8 use public official schedules and bulletins and require no source credentials. Later phases should assess BLS and BEA API registration, FRED/ALFRED API access, market redistribution terms, and licensed forecast coverage. Consensus is optional. AI API keys are optional and used only for explicit commentary requests.
