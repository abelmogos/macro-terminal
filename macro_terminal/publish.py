"""Prepare and validate a complete static publication from official releases."""

import argparse
import hashlib
import json
import logging
import os
import shutil
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from filelock import FileLock, Timeout

from .__main__ import refresh_calendar
from .analytics import Forecast, export_history, read_forecasts, summarize_history
from .markets import MarketSnapshot, read_markets, refresh_markets
from .models import Event
from .publication_validation import validate_publication
from .research import build_reports, canonical, export_reports, validate_reports
from .store import atomic_write

LOG = logging.getLogger(__name__)


def read_snapshot(directory: Path) -> tuple[dict, list[Event]]:
    snapshot = json.loads((directory / "events.json").read_text())
    if snapshot.get("schema_version") != 1 or not isinstance(snapshot.get("events"), list):
        raise ValueError("Unsupported or missing calendar snapshot")
    return snapshot, [Event.model_validate(row) for row in snapshot["events"]]


def copy_seed(source: Path, staged: Path):
    """Carry the normalized calendar and immutable brief versions into staging."""
    if not source.exists():
        return
    for name in ("events.json", "macro-terminal.ics", "markets.json"):
        if (source / name).is_file():
            shutil.copy2(source / name, staged / name)
    old_archive = source / "research"
    if old_archive.is_dir():
        new_archive = staged / "research"
        new_archive.mkdir()
        old_briefs = old_archive / "briefs"
        if old_briefs.is_dir():
            new_briefs = new_archive / "briefs"
            new_briefs.mkdir()
            for document in sorted(old_briefs.glob("*.md")):
                if document.is_symlink() or not document.is_file():
                    raise ValueError(f"Unsafe retained Markdown path: {document.name}")
                shutil.copy2(document, new_briefs / document.name)
        if (old_archive / "reports.json").is_file():
            shutil.copy2(old_archive / "reports.json", new_archive / "reports.json")


def restore_interrupted_swap(output: Path, backup: Path):
    if not backup.exists():
        return
    if output.exists():
        shutil.rmtree(backup)
    else:
        os.replace(backup, output)


def promote(staged: Path, output: Path, backup: Path):
    """Keep the old output recoverable until the validated tree is installed."""
    if output.exists():
        os.replace(output, backup)
    try:
        os.replace(staged, output)
    except BaseException:
        restore_interrupted_swap(output, backup)
        raise
    if backup.exists():
        shutil.rmtree(backup)


def publication_manifest(snapshot: dict, markets: MarketSnapshot, counts: dict[str, int]) -> dict:
    return {
        "schema_version": 1, "snapshot_at": snapshot["generated_at"],
        "schedule_errors": snapshot.get("errors", []),
        "release_errors": snapshot.get("release_errors", []),
        "market_observation_date": markets.observed_date.isoformat() if markets.observed_date else None,
        "market_error": markets.error,
        **counts,
    }


def verify_publication(output: Path, forecasts: list[Forecast]) -> dict:
    """Check the exact public files consumed by the frontend build."""
    snapshot, _ = read_snapshot(output)
    counts = validate_publication(output, forecasts=forecasts)
    expected = publication_manifest(snapshot, read_markets(output / "markets.json"), counts)
    actual = json.loads((output / "publication.json").read_bytes())
    if actual != expected:
        raise ValueError("Publication manifest disagrees with the public data")
    return expected


def prepare_publication(
    output: Path, state: Path, forecasts: list[Forecast], release_days: int,
    *, offline: bool = False, check_only: bool = False,
) -> dict:
    output = output.absolute()
    if output.is_symlink():
        raise ValueError("The publication output must be a real directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    # Keep working files outside the static asset root used by Vite.
    private = output.parent.parent if output.parent.name == "public" else output.parent
    identity = hashlib.sha256(os.fsencode(output.resolve())).hexdigest()[:12]
    prefix = f".{output.name}-{identity}.publish"
    lock_path = private / f"{prefix}.lock"
    backup = private / f"{prefix}-backup"
    with FileLock(lock_path, timeout=15):
        restore_interrupted_swap(output, backup)
        with TemporaryDirectory(prefix=f"{prefix}-stage-", dir=private) as work:
            workspace = Path(work)
            staged = workspace / "calendar"
            staged.mkdir()
            copy_seed(output, staged)
            if not offline:
                seed = staged / "events.json"
                prior_stamps = json.loads(seed.read_bytes())["sources"] if seed.is_file() else {}
                LOG.info("Refreshing official schedules and release bulletins")
                schedule_errors, _ = refresh_calendar(
                    workspace / "calendar.sqlite", staged, release_days, forecasts,
                )
            snapshot, events = read_snapshot(staged)
            if not offline and not any(
                source not in schedule_errors and timestamp != prior_stamps.get(source)
                for source, timestamp in snapshot["sources"].items()
            ):
                raise ValueError("No official schedule source refreshed. Previous publication retained.")
            if not events:
                raise ValueError("Calendar contains no events. Previous publication retained.")

            # Keep report context and all exports on the same dated calendar snapshot.
            snapshot_at = datetime.fromisoformat(snapshot["generated_at"])
            markets = refresh_markets(staged, snapshot_at, offline=offline)
            history = summarize_history(events, snapshot_at, forecasts)
            if offline:
                export_history(staged / "analytics", history)
            reports = build_reports(events, history)
            reports.sort(key=lambda row: (row["published_date"], row["id"]), reverse=True)
            validate_reports(reports, events, history)
            export_reports(reports, staged / "research", state)

            report_ids = {row["event_id"]: row["id"] for row in reports}
            for row in snapshot["events"]:
                if report_id := report_ids.get(row["id"]):
                    row.update(status="published", report_url=f"#research/{report_id}")
            atomic_write(staged / "events.json", (json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n").encode())
            counts = validate_publication(staged, previous=output if output.is_dir() else None, forecasts=forecasts)
            manifest = publication_manifest(snapshot, markets, counts)
            atomic_write(staged / "publication.json", canonical(manifest) + b"\n")
            if not check_only:
                promote(staged, output, backup)
            return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calendar", type=Path, default=Path("frontend/public/calendar"))
    parser.add_argument("--state", type=Path, default=Path("data/research"))
    parser.add_argument("--forecasts", type=Path)
    parser.add_argument("--release-days", type=int, default=45, help="Days of missing official bulletins to check (0–3650).")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify-public", action="store_true", help="Verify the existing public files and manifest without rebuilding.")
    mode.add_argument("--check-only", action="store_true", help="Validate a staged build without replacing public files.")
    parser.add_argument("--offline", action="store_true", help="Rebuild from the existing calendar snapshot without network requests.")
    args = parser.parse_args()
    if not 0 <= args.release_days <= 3650:
        parser.error("--release-days must be between 0 and 3650")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    path = args.forecasts or Path("config/forecasts.json")
    try:
        forecasts = read_forecasts(path) if path.exists() or args.forecasts else []
        if args.verify_public:
            manifest = verify_publication(args.calendar, forecasts)
            result = "verified"
        else:
            manifest = prepare_publication(
                args.calendar, args.state, forecasts, args.release_days,
                offline=args.offline, check_only=args.check_only,
            )
            result = "validated" if args.check_only else "prepared"
    except (OSError, ValueError, Timeout) as error:
        LOG.error("Publication stopped: %s", error)
        return 1
    print(json.dumps({"result": result, **manifest}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
