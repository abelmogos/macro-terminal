# Macro Terminal

Macro Terminal is an open-source U.S. macroeconomic research platform under development. Phases 1–5 provide a Python pipeline for official schedules and release figures, SQLite storage, an interactive React calendar, historical charts, source-cited research briefs, CSV and Parquet downloads, a subscribable iCalendar feed, and a GitHub Pages deployment workflow.

## Open the calendar on a Mac

1. Double-click the downloaded ZIP in Finder. Check that the extracted folder contains `frontend` and this README.
2. Open Terminal. Type `cd` followed by a space, drag the extracted project folder from Finder into Terminal, and press Return.
3. With Node.js 24 installed, run the following command.

   ```sh
   npm ci --prefix frontend && npm run dev --prefix frontend
   ```

4. Leave Terminal open and open the URL beside **Local** in Safari or Chrome. It is usually `http://localhost:5173/`. Select a card under **Latest published figures** for its official bulletin, click **History** for charts and data downloads, or click **Research** to browse and download briefs.

The included snapshot works with no API key or Python setup. Use the developer setup below to retrieve newer releases.

## Developer setup

From the repository root with Python 3.12+ and Node.js 24:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q
python -m macro_terminal --strict
npm ci --prefix frontend
npm run dev --prefix frontend
```

On Windows, activate with `.venv\Scripts\Activate.ps1`. Use the URL Vite prints. The checked-in snapshot can also be used offline after dependencies have been installed. Run `npm run build --prefix frontend` to produce the static site in `frontend/dist`.

## Generate research briefs

After the developer setup, run:

```sh
python -m macro_terminal.research
```

The generator reads the saved calendar snapshot and writes **Research** data and Markdown in `frontend/public/calendar/research`. It performs no network requests in deterministic mode and validates figures, dates and citations before export. The ZIP already contains this archive. Use the **Research** tab or the **Research report** link inside a covered release's calendar details.

For optional AI-selected commentary, set `MACRO_RESEARCH_PROVIDER` to `openai` or `anthropic`, set `MACRO_RESEARCH_MODEL` to a model ID available to your account, and provide the corresponding `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` in your shell. `OPENAI_BASE_URL` optionally points to a compatible HTTPS provider. Choose an endpoint you trust with your credential and report input.

```sh
python -m macro_terminal.research --ai --limit 1
python -m macro_terminal.research --approve DRAFT_ID
```

Run the approval separately after reading the proposed commentary printed in Terminal. Replace `DRAFT_ID` with the printed ID. Drafts and approvals are local in `data/research`. Missing credentials, invalid provider output or rejected approvals leave the deterministic briefs available. Phase 5 generates reports locally. Automatic publication is Phase 6.

## Calendar coverage

| Indicator | Schedule source |
| --- | --- |
| Nonfarm Payrolls | [BLS Employment Situation](https://www.bls.gov/schedule/news_release/empsit.htm) |
| CPI | [BLS CPI](https://www.bls.gov/schedule/news_release/cpi.htm) |
| GDP | [BEA release schedule](https://www.bea.gov/news/schedule) |
| PCE inflation | [BEA Personal Income and Outlays](https://www.bea.gov/news/schedule) |
| FOMC decisions | [Federal Reserve meeting calendar](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm) and monthly calendars |

Use Month, Week, or Day to navigate upcoming and historical releases. The date grid and upcoming list open release details with publisher links. Subscribe using the URL copied by the calendar UI. Your calendar application controls its refresh interval.

## Deploy to GitHub Pages

1. Create an empty GitHub repository named `macro-terminal`, push this project's `main` branch, and use `main` as the repository's default branch.
2. In **Settings → Pages**, set the source to **GitHub Actions**. Ensure Actions can run and its calendar workflow can write the snapshot to the default branch. Branch protections that disallow bot commits will block this workflow.
3. In **Actions**, run **Refresh and deploy calendar**. The Pages link appears in that run's deployment job. Scheduled runs refresh every six hours, subject to GitHub Actions timing and availability. A push and manual dispatch use the same pipeline.
4. Check the publication by opening the Pages URL and downloading the ICS file. Verify the prior successful sync timestamps and source warnings before treating the calendar as current.

The calendar workflow needs no API keys. It uses the Actions-issued repository token to persist the calendar snapshot and the standard Pages deployment permissions. Branch protection and organization policies can override the workflow permissions. Vite uses relative asset URLs so the build can run under a GitHub Pages repository subpath.

## Configure and maintain

- Add an indicator to `config/indicators.yaml` with its source, title matcher, category, country, impact rating, units, and public source URL. Add an adapter in `macro_terminal/sources.py` for a new source format.
- Run `python -m macro_terminal --strict` to surface any failed source as a nonzero exit. By default, partial successes still export a snapshot and retain cached data for failed sources. The UI shows failures and flags source snapshots older than 30 hours.
- Use `python -m macro_terminal --history-only` to rebuild historical exports from a local database or the bundled snapshot. Optional attributed forecasts are described in the [analytics methodology](docs/implementation.md#quantitative-history).
- Normal refreshes look for missing bulletins from the last 45 days. Set `--release-days 730` for a longer backfill or `--release-days 0` for schedules only. Confirmed figures are preserved across refreshes. Availability depends on matching release dates and accessible official archives.
- Use `--database` and `--output` for isolated runs. The working database lives in `data/calendar.sqlite`. A fresh database can restore event identities and per-source timestamps from `frontend/public/calendar/events.json`.
- Official schedules change. Inspect unusual source changes before editing the configuration and consult [the implementation plan](docs/implementation.md) for source limitations and later phases.

Calendar data is for informational use.
