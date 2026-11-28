from datetime import date
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field, FiniteFloat, HttpUrl, model_validator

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


Figure = FiniteFloat | tuple[FiniteFloat, FiniteFloat]


class ReleaseMetric(BaseModel):
    label: str = Field(min_length=1)
    units: str = Field(min_length=1)
    actual: Figure
    previous: Figure | None = None
    revised: Figure | None = None

    @model_validator(mode="after")
    def validate_figures(self):
        for value in (self.actual, self.previous, self.revised):
            if value is not None and isinstance(value, tuple) != isinstance(self.actual, tuple):
                raise ValueError("A metric's figures must have the same shape")
            if isinstance(value, tuple) and value[0] > value[1]:
                raise ValueError("A range's lower bound must precede its upper bound")
        return self


class ReleaseData(BaseModel):
    published_date: date
    period: str = Field(min_length=1)
    url: HttpUrl
    metrics: list[ReleaseMetric] = Field(min_length=1)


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
    release: ReleaseData | None = None
    release_retrieved_at: AwareDatetime | None = None
