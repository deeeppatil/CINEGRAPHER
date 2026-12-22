"""Weighted mood matching using provider-independent names."""
import json
from pathlib import Path

from sqlalchemy import extract, select
from sqlalchemy.orm import Session, selectinload

from ..config import ImproperlyConfigured
from ..errors import ProviderUnavailable
from ..models import Movie, MovieRelease, WatchedEntry
from ..providers.base import MoodFilters
from .engine import Suggestion
from .services import suggestion_cards


def load_profiles(path):
    profiles = json.loads(path.read_text(encoding="utf-8"))
    required = {"happy", "sad", "excited", "relaxed", "romantic", "scared", "thoughtful"}
    if set(profiles) != required:
        raise ImproperlyConfigured("moods.json must define all seven moods.")
    for mood, profile in profiles.items():
        if profile.get("change_to") not in required - {mood} or not profile.get("aim"):
            raise ImproperlyConfigured(f"Invalid destination or aim for {mood}.")
        for field in ("genres", "keywords"):
            values = profile.get(field)
            if not isinstance(values, dict) or not values or any(
                not name or name != name.strip().casefold() or type(weight) is not int or weight < 1
                for name, weight in values.items()
            ):
                raise ImproperlyConfigured(f"Invalid {field} weights for {mood}.")
        for key, text in profile.get("reasons", {}).items():
            if key not in profile["keywords"] or not isinstance(text, str) or not text.strip():
                raise ImproperlyConfigured(f"Invalid keyword reason for {mood}.")
    return profiles


PROFILES = load_profiles(Path(__file__).with_name("moods.json"))
ERAS = {"before-1980": (1870, 1979), **{f"{y}s": (y, y + 9) for y in range(1980, 2030, 10)}}


def match_movie(movie, profile):
    score = 0
    matches = {}
    for field in ("genres", "keywords"):
        weights = profile[field]
        names = {item.name.casefold() for item in getattr(movie, field)}
        common = sorted(names.intersection(weights), key=lambda name: (-weights[name], name))
        score += sum(weights[name] for name in common)
        matches[field] = common
    if not score:
        return None

    genres, keywords = matches["genres"], matches["keywords"]
    if keywords:
        keyword = keywords[0]
        reason = profile.get("reasons", {}).get(keyword)
        if not reason:
            reason = f"The theme of \u201c{keyword}\u201d makes this a pick for {profile['aim']}."
    else:
        hook = f"a mix of {genres[0]} and {genres[1]}" if len(genres) > 1 else genres[0]
        reason = f"For {profile['aim']}, try {hook}."
    return Suggestion(movie.id, score, reason)


def mood_picks(db: Session, user, provider, mood, mode, page, region, language="", max_minutes=None, era=None):
    target = mood if mode == "match" else PROFILES[mood]["change_to"]
    profile = PROFILES[target]
    filters = MoodFilters(region, language, max_minutes, ERAS.get(era))
    candidates = provider.mood_candidates(set(profile["genres"]), filters)
    # Provider filters only narrow discovery. Enforce them again on verified details.
    stmt = select(Movie).where(Movie.provider == provider.name, Movie.id.in_(candidates.ids), Movie.title != "")
    if user is not None:
        stmt = stmt.where(Movie.id.not_in(select(WatchedEntry.movie_id).where(WatchedEntry.user_id == user.id)))
    if language:
        stmt = stmt.where(Movie.language == language)
    if max_minutes:
        stmt = stmt.where(Movie.runtime_minutes <= max_minutes)
    if filters.years:
        start, end = filters.years
        stmt = stmt.where(Movie.id.in_(select(MovieRelease.movie_id).where(
            MovieRelease.country == region, extract("year", MovieRelease.release_date).between(start, end))))

    rows = db.scalars(stmt.options(selectinload(Movie.genres), selectinload(Movie.keywords),
                                   selectinload(Movie.releases)))
    movies = {m.id: m for m in rows}
    ranked = [pick for movie in movies.values() if (pick := match_movie(movie, profile))]
    if not ranked and candidates.partial:
        raise ProviderUnavailable("We couldn\u2019t load enough films for these choices. Please retry.")
    ranked.sort(key=lambda pick: (-pick.score, pick.movie_id))
    return {
        "mood": mood, "mode": mode, "target": target, "partial": candidates.partial,
        **suggestion_cards(provider, movies, ranked, region, page),
    }
