from datetime import date
from typing import Literal

from pydantic import AwareDatetime, BaseModel, HttpUrl

Impact = Literal["high", "medium", "low"]
Status = Literal[
    "scheduled", "awaiting_release", "data_received", "analyzing",
    "published", "archived", "postponed", "unavailable", "failed",
]


class Source(BaseModel):
    agency: str
    feed: HttpUrl


class Indicator(BaseModel):
    id: str
    name: str
    source: str
    pattern: str
    category: str
    country: str
    impact: Impact
    units: str
    url: HttpUrl


class Event(BaseModel):
    id: str
    indicator: str
    name: str
    title: str
    source: str
    agency: str
    country: str
    category: str
    impact: Impact
    units: str
    source_url: HttpUrl
    source_date: date
    scheduled_at: AwareDatetime | None = None
    period: str | None = None
    sequence: int = 0
    status: Status = "scheduled"
    previous: float | None = None
    revised: float | None = None
    consensus: float | None = None
    actual: float | None = None
    surprise: float | None = None
    report_url: str | None = None
