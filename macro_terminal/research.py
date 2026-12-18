"""Generate verified local Markdown and JSON research briefs from the saved snapshot."""

import argparse
import hashlib
import json
import logging
import re
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from .analytics import read_forecasts, summarize_history
from .models import Event, ReleaseMetric
from .reports import build_reports
from .research_ai import AIConfig, AIError, select_commentary, validate_selection
from .statistics import surprise
from .store import atomic_write

LOG = logging.getLogger(__name__)
FORMAT_VERSION = 1
DISCLAIMER = "For informational research only. This brief does not constitute investment advice."


def canonical(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def fingerprint(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def validate_reports(reports: list[dict], events: list[Event], history: dict):
    confirmed = {row.id: row for row in events if row.release}
    forecast_points = {
        (point["event_id"], series["label"], series["units"], point["forecast_source"]):
        point for series in history["series"] for point in series["points"]
        if not point.get("derived") and point.get("forecast_source") and point.get("consensus") is not None
    }
    seen_ids = set()
    seen_events = set()
    for report in reports:
        event_id = report["event_id"]
        event = confirmed.get(event_id)
        if (event is None or event_id in seen_events or report["id"] in seen_ids
                or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", report["id"])):
            raise ValueError(f"Invalid or duplicate report identity: {event_id}")
        seen_ids.add(report["id"])
        seen_events.add(event_id)
        release = event.release
        citations = {citation["url"] for citation in report["sources"]}
        if (report["published_date"] != release.published_date.isoformat()
                or report["period"] != release.period or report["source_url"] != str(release.url)
                or report["indicator"] != event.indicator or report["agency"] != event.agency
                or str(release.url) not in citations):
            raise ValueError(f"Report header or official citation disagrees with bulletin: {event_id}")
        figures = [ReleaseMetric.model_validate_json(canonical(figure), strict=True) for figure in report["figures"]]
        if figures != release.metrics:
            raise ValueError(f"Report figures disagree with verified release: {event_id}")
        for figure in report["figures"]:
            if figure["consensus"] is None:
                if figure["surprise"] is not None:
                    raise ValueError(f"Surprise without consensus: {event_id}")
                continue
            labels = [figure["label"]]
            if event.indicator == "pce" and " and " in release.period:
                labels.append(re.sub(r" \([A-Za-z]+\)$", "", labels[0]))
            source = figure.get("forecast_source")
            if source not in citations or not any(
                (point := forecast_points.get((event_id, label, figure["units"], source)))
                and point["consensus"] == figure["consensus"]
                and point["surprise"] == figure["surprise"]
                and point["forecast_as_of"] == figure.get("forecast_as_of")
                and figure["surprise"] == surprise(figure["actual"], figure["consensus"])
                for label in labels
            ):
                raise ValueError(f"Consensus, surprise or forecast citation is unsupported: {event_id}")
    if seen_events != set(confirmed):
        raise ValueError("Every verified release must have a research brief")


class Draft(BaseModel, extra="forbid"):
    report_id: str
    report_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    provider: str = Field(pattern=r"^(openai|anthropic)$")
    model: str = Field(pattern=r"^[A-Za-z0-9._:/-]{1,160}$")
    selected: list[str]


def load_draft(path: Path) -> Draft:
    draft = Draft.model_validate_json(path.read_bytes())
    if path.stem != fingerprint(draft.model_dump()):
        raise ValueError("Draft file ID does not match its contents")
    return draft


def verify_draft(draft: Draft, report: dict):
    if draft.report_id != report["id"] or draft.report_digest != fingerprint(report):
        raise ValueError("Draft refers to a different report version")
    validate_selection(draft.selected, report["ai_options"])


def request_drafts(config: AIConfig, reports: list[dict], state: Path, limit: int) -> int:
    (state / "drafts").mkdir(parents=True, exist_ok=True)
    count = 0
    eligible = [row for row in reports if row["ai_options"]]
    for report in eligible[:limit]:
        facts = {key: report[key] for key in ("name", "title", "period", "published_date", "figures", "sections")}
        try:
            selected = select_commentary(config, facts, report["ai_options"])
            draft = Draft(
                report_id=report["id"], report_digest=fingerprint(report),
                provider=config.provider, model=config.model, selected=selected,
            )
        except AIError:
            LOG.warning("AI selection unavailable for %s. Deterministic brief retained.", report["id"])
            continue
        contents = draft.model_dump()
        key = fingerprint(contents)
        atomic_write(state / "drafts" / f"{key}.json", canonical(contents) + b"\n")
        print(f"Draft {key} for {report['title']}")
        for option in draft.selected:
            print(f"  {report['ai_options'][option]}")
        count += 1
    return count


def approve_draft(state: Path, draft_id: str, reports: dict[str, dict]):
    path = state / "drafts" / f"{draft_id}.json"
    draft = load_draft(path)
    report = reports.get(draft.report_id)
    if report is None:
        raise ValueError("Draft release is absent from the current snapshot")
    verify_draft(draft, report)
    approved = state / "approved"
    approved.mkdir(parents=True, exist_ok=True)
    atomic_write(approved / f"{draft.report_id}.json", canonical(draft.model_dump()) + b"\n")


def display(value, units: str = "") -> str:
    if value is None:
        return "Unavailable"
    suffix = "%" if re.search(r"%|\bpercent\b", units, re.I) else ""
    if isinstance(value, (tuple, list)):
        return "–".join(f"{bound:g}{suffix}" for bound in value)
    return f"{value:g}{suffix}"


def _markdown_cell(text: str) -> str:
    return text.replace("\\", "\\\\").replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def render_markdown(report: dict) -> bytes:
    lines = [
        f"# {report['title']}", "",
        f"{report['agency']} · {report['period']} · Released {report['published_date']}", "",
    ]
    if report.get("scheduled_at"):
        lines.extend([f"Scheduled release time {report['scheduled_at']}", ""])
    if report.get("retrieved_at"):
        lines.extend([f"Bulletin retrieved {report['retrieved_at']}", ""])
    lines.extend([f"Report format version {report['format_version']}", ""])
    if report["ai"]:
        lines.extend([
            f"Commentary selected by {report['ai']['provider']} / {report['ai']['model']} and manually approved.", "",
        ])
    else:
        lines.extend(["Generated from official data using the deterministic report template.", ""])
    sections = report["sections"]
    figures_after = next((section for section in sections if section["title"] == "What this means"), sections[0])
    for section in sections:
        lines.extend([f"## {section['title']}", "", *[f"{text}\n" for text in section["paragraphs"]]])
        if section is figures_after:
            lines.extend([
                "## Key figures", "",
                "| Measure | Units | Actual | Previous | Revised | Consensus | Surprise |",
                "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
            ])
            for figure in report["figures"]:
                units = figure["units"]
                cells = [figure["label"], units] + [
                    display(figure[field], units) for field in ("actual", "previous", "revised", "consensus")
                ]
                delta = figure["surprise"]
                if delta is not None and re.search(r"%|\bpercent\b", units, re.I):
                    cells.append(f"{delta:g} pp")
                else:
                    cells.append(display(delta))
                lines.append("| " + " | ".join(_markdown_cell(cell) for cell in cells) + " |")
            lines.append("")
    lines.extend(["## Sources", "", *(
        f"- [{citation['label']}](<{citation['url']}>)" for citation in report["sources"]
    ), "", DISCLAIMER, ""])
    return "\n".join(lines).encode()


def export_reports(reports: list[dict], output: Path, state: Path):
    directory = output / "briefs"
    directory.mkdir(parents=True, exist_ok=True)
    previous_path = output / "reports.json"
    previous = {
        row["id"]: row for row in json.loads(previous_path.read_bytes())["reports"]
    } if previous_path.is_file() else {}
    dataset = []
    by_source = {report["source_url"]: report for report in reports}
    for report in reports:
        public = {key: value for key, value in report.items() if key != "ai_options"}
        public["related"] = [
            {key: earlier[key] for key in ("id", "title", "period")}
            for citation in report["sources"]
            if (earlier := by_source.get(citation["url"]))
            and earlier["published_date"] < report["published_date"]
        ]
        public["ai"] = None
        approved = state / "approved" / f"{report['id']}.json"
        retained = previous.get(report["id"], {}).get("approval")
        if approved.exists() or retained is not None:
            try:
                draft = (Draft.model_validate_json(approved.read_bytes()) if approved.exists()
                         else Draft.model_validate(retained))
                verify_draft(draft, report)
            except (ValueError, AIError):
                LOG.warning("Approval no longer matches report %s. Deterministic brief retained.", report["id"])
            else:
                public["ai"] = {"provider": draft.provider, "model": draft.model}
                public["approval"] = draft.model_dump()
                public["sections"] = [
                    *public["sections"],
                    {"title": "Reviewed AI-assisted commentary",
                     "paragraphs": [report["ai_options"][item] for item in draft.selected]},
                ]
        public.update({"format_version": FORMAT_VERSION, "disclaimer": DISCLAIMER})
        document = render_markdown(public)
        version = hashlib.sha256(document).hexdigest()[:16]
        filename = f"{report['id']}-{version}.md"
        target = directory / filename
        if not target.exists():
            atomic_write(target, document)
        elif target.read_bytes() != document:
            raise ValueError(f"Existing report version was modified: {filename}")
        public.update({"version": version, "markdown_path": f"calendar/research/briefs/{filename}"})
        dataset.append(public)
    atomic_write(output / "index.json", canonical({
        "schema_version": 1, "links": {row["event_id"]: row["id"] for row in dataset},
    }) + b"\n")
    atomic_write(output / "reports.json", canonical({"schema_version": 1, "reports": dataset}) + b"\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calendar", type=Path, default=Path("frontend/public/calendar"))
    parser.add_argument("--state", type=Path, default=Path("data/research"))
    parser.add_argument("--forecasts", type=Path)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--ai", action="store_true", help="Request optional commentary drafts, which require approval.")
    actions.add_argument("--approve", metavar="DRAFT_ID", help="Approve a reviewed AI draft and regenerate the archive.")
    parser.add_argument("--limit", type=int, default=5, help="Maximum releases sent for optional AI selection (1–20).")
    args = parser.parse_args()
    if not 1 <= args.limit <= 20:
        parser.error("--limit must be between 1 and 20")
    if args.approve and not re.fullmatch(r"[0-9a-f]{64}", args.approve):
        parser.error("An approval requires the 64-character draft ID shown during generation")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        snapshot = json.loads((args.calendar / "events.json").read_text())
        events = [Event.model_validate(row) for row in snapshot["events"]]
        forecasts_path = args.forecasts or Path("config/forecasts.json")
        forecasts = read_forecasts(forecasts_path) if forecasts_path.exists() or args.forecasts else []
        history = summarize_history(events, datetime.now(UTC), forecasts)
        reports = build_reports(events, history)
        reports.sort(key=lambda row: (row["published_date"], row["id"]), reverse=True)
        validate_reports(reports, events, history)
        if args.approve:
            approve_draft(args.state, args.approve, {row["id"]: row for row in reports})
        export_reports(reports, args.calendar / "research", args.state)
        if args.ai:
            print("Deterministic archive generated. Requested selections remain private until approved.")
            config = AIConfig.from_env()
            if config is None:
                raise AIError("Set MACRO_RESEARCH_PROVIDER and its model and API key to request drafts")
            if not request_drafts(config, reports, args.state, args.limit):
                raise AIError("No AI commentary drafts were generated")
        print(f"Generated {len(reports)} validated research briefs.")
    except (OSError, ValueError, AIError) as error:
        LOG.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
