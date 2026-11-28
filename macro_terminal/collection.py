"""Collect official bulletin figures for elapsed calendar events."""

import json
import logging
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from functools import partial

from .bea_data import collect_bea
from .bls_data import collect_bls
from .fed_data import collect_fed
from .jolts_data import parse_jolts_release
from .ppi_data import parse_ppi_release
from .sources import EASTERN
from .store import Store, release_due

LOG = logging.getLogger("macro_terminal")
COLLECTORS = {
    "bea": collect_bea,
    "bls": partial(collect_bls, extra_parsers={
        "jolts": ("jolts", parse_jolts_release),
        "ppi": ("ppi", parse_ppi_release),
    }),
    "fed": collect_fed,
}


def collect_releases(db: Store, client, days: int) -> list[str]:
    if not days:
        return []
    now = datetime.now(UTC)
    earliest = now.astimezone(EASTERN).date() - timedelta(days=days)
    candidates = defaultdict(list)
    for row in sorted(db.read(), key=lambda row: row.source_date, reverse=True):
        if (row.source in COLLECTORS and row.release is None and row.status != "postponed"
                and row.source_date >= earliest and release_due(row, now)):
            candidates[row.source].append(row)

    errors = []
    for key, rows in candidates.items():
        try:
            releases = COLLECTORS[key](client, rows)
            saved = db.save_releases(releases, datetime.now(UTC))
            LOG.info(json.dumps({
                "source": key, "checked_releases": len(rows), "confirmed_releases": saved,
                "status": "release_collection_finished",
            }))
        except Exception:
            errors.append(key)
            LOG.exception("Bulletin collection failed for %s", key)
    return errors
