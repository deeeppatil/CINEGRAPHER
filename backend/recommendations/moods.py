"""Weighted mood matching using provider-independent names."""
import json
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from community.models import WatchedEntry
from movies.models import Movie
from movies.providers.base import MoodFilters, ProviderUnavailable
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
        names = {item.name.casefold() for item in getattr(movie, field).all()}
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
            reason = f"The theme of “{keyword}” makes this a pick for {profile['aim']}."
    else:
        hook = f"a mix of {genres[0]} and {genres[1]}" if len(genres) > 1 else genres[0]
        reason = f"For {profile['aim']}, try {hook}."
    return Suggestion(movie.pk, score, reason)


def mood_picks(user, provider, mood, mode, page, region, language="", max_minutes=None, era=None):
    target = mood if mode == "match" else PROFILES[mood]["change_to"]
    profile = PROFILES[target]
    filters = MoodFilters(region, language, max_minutes, ERAS.get(era))
    candidates = provider.mood_candidates(set(profile["genres"]), filters)
    # Provider filters only narrow discovery. Enforce them again on verified details.
    rows = Movie.objects.filter(provider=provider.name, pk__in=candidates.ids).exclude(title="")
    if user.is_authenticated:
        watched = WatchedEntry.objects.filter(user=user).values("movie_id")
        rows = rows.exclude(pk__in=watched)
    if language:
        rows = rows.filter(language=language)
    if max_minutes:
        rows = rows.filter(runtime_minutes__lte=max_minutes)
    if filters.years:
        rows = rows.filter(releases__country=region, releases__release_date__year__range=filters.years)

    movies = {m.pk: m for m in rows.prefetch_related("genres", "keywords", "releases")}
    ranked = [pick for movie in movies.values() if (pick := match_movie(movie, profile))]
    if not ranked and candidates.partial:
        raise ProviderUnavailable("We couldn’t load enough films for these choices. Please retry.")
    ranked.sort(key=lambda pick: (-pick.score, pick.movie_id))
    return {
        "mood": mood, "mode": mode, "target": target, "partial": candidates.partial,
        **suggestion_cards(provider, movies, ranked, region, page),
    }
