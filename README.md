# Macro Terminal

Macro Terminal is an open-source U.S. macroeconomic research platform under development. Phases 1–8 provide a Python pipeline for official schedules and release figures, SQLite storage, an interactive React calendar, historical charts, source-cited research briefs, CSV and Parquet downloads, a subscribable iCalendar feed, a Federal Reserve dashboard, daily Treasury yields, and a GitHub Pages deployment workflow.

## Open the calendar on a Mac

1. Double-click the downloaded ZIP in Finder. Check that the extracted folder contains `frontend` and this README.
2. Open Terminal. Type `cd` followed by a space, drag the extracted project folder from Finder into Terminal, and press Return.
3. With Node.js 24 installed, run the following command.

   ```sh
   npm ci --prefix frontend && npm run dev --prefix frontend
   ```

4. Leave Terminal open and open the URL beside **Local** in Safari or Chrome. It is usually `http://localhost:5173/`. Start on **Overview** for the latest figures and upcoming events. Use **Markets** for Treasury yields, **Central Banks** for Fed decisions, **Data Explorer** for historical charts and data downloads, or **Research** to browse and download briefs. **Terms** explains the indicators and abbreviations in plain language.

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

## Market and Fed coverage

**Markets** shows official daily U.S. Treasury par yields, including the 2-, 10-, and 30-year maturities, curve comparisons, and 180 calendar days of available observations. The previous date is the previous published observation, so weekends and holidays are skipped. A failed refresh retains the verified snapshot with a notice. The available series support daily yield comparisons. Intraday market reactions and other asset classes require a licensed, verified feed.

**Central Banks** shows the verified federal funds target range, past decisions, announced FOMC dates, and official links to statements, minutes and projections. No estimate is shown for a future decision.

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

Run the approval separately after reading the proposed commentary printed in Terminal. Replace `DRAFT_ID` with the printed ID. Drafts and approvals are local in `data/research`. Missing credentials, invalid provider output or rejected approvals leave the deterministic briefs available. The **Publish Macro Terminal** workflow regenerates the archive with deterministic reports and carries forward reviewed selections when their underlying evidence is unchanged.

## Calendar coverage

| Indicator | Schedule source |
| --- | --- |
| Nonfarm Payrolls | [BLS Employment Situation](https://www.bls.gov/schedule/news_release/empsit.htm) |
| CPI | [BLS CPI](https://www.bls.gov/schedule/news_release/cpi.htm) |
| PPI | [BLS Producer Price Index](https://www.bls.gov/schedule/news_release/ppi.htm) |
| JOLTS job openings | [BLS Job Openings and Labor Turnover Survey](https://www.bls.gov/schedule/news_release/jolts.htm) |
| GDP | [BEA release schedule](https://www.bea.gov/news/schedule) |
| PCE inflation | [BEA Personal Income and Outlays](https://www.bea.gov/news/schedule) |
| FOMC decisions | [Federal Reserve meeting calendar](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm) and monthly calendars |

Use Month, Week, or Day to navigate upcoming and historical releases. The date grid and upcoming list open release details with publisher links. Subscribe using the URL copied by the calendar UI. Your calendar application controls its refresh interval.

## Prepare or check a publication locally

With the developer dependencies installed, run:

```sh
python -m macro_terminal.publish --check-only
python -m macro_terminal.publish
```

The first command checks a live staged build and leaves the current static bundle intact. The second installs the validated bundle in `frontend/public/calendar`. Use `--offline` to rebuild from the saved snapshot without requesting official sources. The command prints event, brief and observation counts. It makes no Git commits and does not publish to a remote.

## Deploy to GitHub Pages

1. Create an empty GitHub repository, push this project's `main` branch, and set `main` as the default branch.
2. In **Settings → Pages**, set the source to **GitHub Actions**. Enable Actions and allow the publication workflow to write to the default branch. The repository's rules must allow the Actions bot to persist validated data.
3. Open **Actions → Publish Macro Terminal → Run workflow**. Turn on **preview_only** for a staged validation without a commit or deployment. Set **release_days** to look back farther for missing bulletins.
4. Run with **preview_only** off to persist and deploy the verified calendar, history and research. The site URL appears on the **deploy** job. Test the Overview, a calendar report link and a Markdown download after the first deployment. The built site uses relative asset paths for GitHub Pages project sites.

Scheduled updates run every six hours, subject to Actions availability. The workflow uses the Actions-issued repository token and standard Pages deployment permissions. It runs without AI credentials. New or corrected research text receives a new content-addressed Markdown version. Earlier Markdown files stay available.

## Verify the release

With the developer dependencies installed, run:

```sh
python -m pytest -q
python -m macro_terminal.publish --verify-public
python -m macro_terminal.publish --offline --check-only
npm ci --prefix frontend
npm exec --prefix frontend -- playwright-core install --only-shell chromium
npm run build --prefix frontend
npm run test:browser --prefix frontend
```

`--verify-public` checks the stored data and manifest that the frontend consumes. The offline check separately exercises a clean staged rebuild. The browser test serves the production build at a GitHub Pages-style repository path and verifies routes, keyboard interactions, downloads and mobile layout. Scheduled deployment still requires a repository with Pages enabled and permission to write the publication snapshot.

## Configure and maintain

- Add an indicator to `config/indicators.yaml` with its source, title matcher, category, country, impact rating, units, and public source URL. Add an adapter in `macro_terminal/sources.py` for a new source format.
- Run `python -m macro_terminal --strict` to surface any failed source as a nonzero exit. By default, partial successes still export a snapshot and retain cached data for failed sources. The UI shows failures and flags source snapshots older than 30 hours.
- Use `python -m macro_terminal --history-only` to rebuild historical exports from a local database or the bundled snapshot. Optional attributed forecasts are described in the [analytics methodology](docs/implementation.md#quantitative-history).
- Normal refreshes look for missing bulletins from the last 45 days. Set `--release-days 730` for a longer backfill or `--release-days 0` for schedules only. Confirmed figures are preserved across refreshes. Availability depends on matching release dates and accessible official archives.
- Use `--database` and `--output` for isolated runs. The working database lives in `data/calendar.sqlite`. A fresh database can restore event identities and per-source timestamps from `frontend/public/calendar/events.json`.
- Official schedules change. Inspect unusual source changes before editing the configuration and consult [the implementation plan](docs/implementation.md) for source limitations and later phases.

Calendar data is for informational use.
