from dataclasses import dataclass
from datetime import date, timedelta

from ..db import today
from ..errors import ProviderUnavailable  # noqa: F401  (re-exported for providers)


@dataclass(frozen=True)
class Query:
    region: str
    page: int = 1
    listing: str = "discover"
    q: str = ""
    language: str = ""
    year: int | None = None
    genre: str = ""
    actor: str = ""

    def window(self) -> tuple[date | None, date | None]:
        now = today()
        start, end = None, None
        if self.listing == "released":
            start, end = now - timedelta(days=44), now
        elif self.listing == "upcoming":
            start = now + timedelta(days=1)
        if self.year:
            start = max(start or date.min, date(self.year, 1, 1))
            end = min(end or date.max, date(self.year, 12, 31))
        return start, end


@dataclass
class Page:
    results: list[dict]
    page: int
    has_next: bool

    def data(self):
        return {"results": self.results, "page": self.page, "has_next": self.has_next}


@dataclass(frozen=True)
class MoodFilters:
    region: str
    language: str = ""
    max_minutes: int | None = None
    years: tuple[int, int] | None = None


@dataclass(frozen=True)
class MoodCandidates:
    ids: list[int]
    partial: bool = False
