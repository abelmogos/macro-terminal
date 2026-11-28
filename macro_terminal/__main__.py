"""Refresh official release calendars and collect published figures. Run from the repository root."""

import argparse
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import requests
import yaml

from .analytics import export_history, read_forecasts, summarize_history
from .collection import collect_releases
from .models import Indicator, Source
from .sources import EASTERN, PARSERS, bls_periods, enrich_fed_times, session
from .store import Store

LOG = logging.getLogger("macro_terminal")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("data/calendar.sqlite"))
    parser.add_argument("--output", type=Path, default=Path("frontend/public/calendar"))
    parser.add_argument("--strict", action="store_true", help="Exit nonzero if any official source fails.")
    parser.add_argument("--release-days", type=int, default=45,
                        help="Collect missing bulletins from this many days back. Zero refreshes schedules only.")
    parser.add_argument("--history-only", action="store_true",
                        help="Rebuild historical analytics from the local database or saved calendar snapshot.")
    parser.add_argument("--forecasts", type=Path,
                        help="Optional JSON of attributed, timestamped manual consensus forecasts.")
    args = parser.parse_args()
    if not 0 <= args.release_days <= 3650:
        parser.error("--release-days must be between 0 and 3650")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    forecasts_path = args.forecasts or Path("config/forecasts.json")
    forecasts = read_forecasts(forecasts_path) if args.forecasts or forecasts_path.exists() else []
    if args.history_only:
        with Store(args.database) as db:
            db.restore(args.output / "events.json")
            rows = db.read()
            if not rows:
                parser.error("No local calendar snapshot or database to analyze")
            export_history(args.output / "analytics", summarize_history(rows, datetime.now(UTC), forecasts))
        return 0
    sources = {key: Source.model_validate(value) for key, value in
               yaml.safe_load(Path("config/sources.yaml").read_text()).items()}
    indicators = [Indicator.model_validate(value) for value in
                  yaml.safe_load(Path("config/indicators.yaml").read_text())]
    if any(row.source not in sources for row in indicators) or len({row.id for row in indicators}) != len(indicators):
        parser.error("Check indicator source references and unique identifiers.")
    errors = []
    with Store(args.database) as db, session() as client:
        db.restore(args.output / "events.json")
        for key, source in sources.items():
            enabled = [row for row in indicators if row.source == key]
            if not enabled:
                continue
            try:
                response = client.get(str(source.feed), timeout=(10, 30))
                response.raise_for_status()
                rows = PARSERS[key](response.content, enabled, source)
                if key == "bls":
                    for indicator in enabled:
                        try:
                            details = client.get(str(indicator.url), timeout=(10, 20))
                            details.raise_for_status()
                            periods = bls_periods(details.content)
                        except (ValueError, KeyError, requests.RequestException):
                            LOG.warning("BLS reporting periods unavailable for %s", indicator.id, exc_info=True)
                            continue
                        rows = [
                            row.model_copy(update={"period": periods.get(row.source_date)})
                            if row.indicator == indicator.id else row for row in rows
                        ]
                if key == "fed":
                    try:
                        rows = enrich_fed_times(client, rows, datetime.now(EASTERN).date())
                    except (ValueError, AttributeError, requests.RequestException):
                        LOG.warning("Fed monthly calendar lookup failed; retaining available meeting dates", exc_info=True)
                missing = {row.id for row in enabled} - {row.indicator for row in rows}
                if missing:
                    raise ValueError(f"Missing configured indicators: {', '.join(sorted(missing))}")
                db.merge(key, rows, datetime.now(UTC))
                LOG.info(json.dumps({"source": key, "events": len(rows), "status": "synced"}))
            except Exception:
                errors.append(key)
                LOG.exception("Schedule sync failed for %s", key)
        release_errors = collect_releases(db, client, args.release_days)
        now = datetime.now(UTC)
        history = summarize_history(db.read(), now, forecasts)
        db.export(args.output, now, errors, release_errors)
        export_history(args.output / "analytics", history)
    return int(len(errors) == len(sources) or (args.strict and bool(errors or release_errors)))


if __name__ == "__main__":
    raise SystemExit(main())
