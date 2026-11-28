# Implementation plan

| Phase | Scope |
| --- | --- |
| 1. Foundation | Python 3.12 and TypeScript/React/Vite build, YAML source registry, tests, documentation, GitHub Actions and Pages workflow. |
| 2. Schedule calendar | Official schedule adapters, validated event model, SQLite reconciliation, static JSON and ICS exports, interactive calendar. |
| 3. Release collection | Collect and backfill official bulletin figures for the five initial indicators. Verify publication date, metric and reference period before linking records. |
| 4. Quantitative research | Compute growth, revisions and surprises with explicit vintage and unit semantics. Add historical charts and CSV/Parquet exports. |
| 5. Research generation | Build deterministic reports first. Add optional AI providers with structured validation, disclosures and an approval mode. |
| 6. Automated research | Add a publication workflow that retrieves and validates new releases, archives source records and publishes immutable versioned reports. |
| 7. Website expansion | Add overview, research archive, market intelligence, data explorer and central bank dashboards. |
| 8. Expansion | Validate production reliability and extend coverage. |

## Schedule data contract

The CLI downloads official documents over HTTPS with bounded timeouts and retries. Each complete source result is validated before a per-source SQLite transaction. A failed source leaves its prior records intact. JSON is the browser data feed and CI restore point. ICS reuses stable identities and changes sequence numbers when dates, times, source links or cancellation state change.

BLS and BEA records preserve publisher UIDs. Fed event identifiers use the scheduled meeting start date. If a Fed meeting moves to a new start date, the withdrawn future event remains marked postponed and the new listing gets its own identifier. Feeds that change UIDs behave similarly. Retained past entries represent the schedule last observed.

BLS ICS entries are matched by release date to reference months in the official release tables when a corresponding row exists. BEA periods come from the published titles when identifiable. Fed decision dates come from the last scheduled meeting day in the official calendar. For decisions within 92 days of the sync, the collector checks the Fed monthly calendar for exact times and retains previously observed times for unchanged dates. Remaining Fed entries use all-day ICS dates. The Fed adapter skips notation votes.

Market impact is assigned in configuration. Publication timestamps and results require separate evidence. The UI transitions elapsed schedule entries to **Awaiting release**. Matched bulletins move the event to **Figures available**. Consensus, surprise and report URL fields remain empty until later phases supply them. If a future schedule entry disappears, **Postponed** flags the withdrawal pending official confirmation.

## Bulletin data contract

BLS jobs and CPI, BEA GDP and PCE, and Federal Reserve decisions are sourced from release-specific official publications. Confirmed events retain the linked bulletin, publication date, retrieval time and ordered metric values with units. The first metric is the headline shown in **Latest published figures**. Ranges retain their two bounds. Historical figures reflect the linked bulletin vintage, including prior-period revisions when explicitly supported. A separate consensus provider and revision history are later phases.

The collector skips future and postponed entries. It validates the bulletin date before attaching data, and stores the first confirmed payload against the event ID. Normal syncs check the last 45 days for missing figures. A larger explicit backfill can include historical dates still represented in the calendar. Older bulletins can be missing, changed or outside published feed coverage.

## Credentials and provider decisions

Phases 1–3 use public official schedules and bulletins and require no source credentials. Later phases should assess BLS and BEA API registration, FRED/ALFRED API access, market redistribution terms, and licensed forecast coverage. Consensus is optional. An AI API key will be optional once deterministic research is available.
