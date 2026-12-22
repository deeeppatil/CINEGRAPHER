from dataclasses import dataclass
from datetime import date, timedelta
from typing import Protocol

from django.utils import timezone
from rest_framework.exceptions import APIException

from movies.models import Movie


class ProviderUnavailable(APIException):
    status_code = 503
    default_detail = "The movie catalogue is temporarily unavailable."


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
        today = timezone.localdate()
        start, end = None, None
        if self.listing == "released":
            start, end = today - timedelta(days=44), today
        elif self.listing == "upcoming":
            start = today + timedelta(days=1)
        if self.year:
            start = max(start or date.min, date(self.year, 1, 1))
            end = min(end or date.max, date(self.year, 12, 31))
        return start, end


@dataclass
class Page:
    results: list[dict]
    page: int
    has_next: bool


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


class MovieProvider(Protocol):
    name: str

    def movies(self, query: Query) -> Page: ...
    def detail(self, movie_id: int, region: str) -> dict: ...
    def release_date(self, movie: Movie, region: str) -> date | None: ...
    def similar(self, movie_id: int, query: Query) -> Page: ...
    def genres(self) -> list[dict]: ...
    def languages(self) -> list[dict]: ...
    def people(self, name: str, page: int) -> Page: ...
    def saved_movies(self, movies: list[Movie]) -> dict[int, dict]: ...
    def prepare_recommendations(self, references: list[int], known: set[int],
                                focus: str, region: str) -> list[int]: ...
    def mood_candidates(self, genres: set[str], filters: MoodFilters) -> MoodCandidates: ...
