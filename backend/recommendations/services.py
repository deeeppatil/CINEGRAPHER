from django.db import transaction
from django.db.models import Prefetch
from rest_framework.exceptions import ValidationError

from accounts.models import User
from community.models import MeterVote, Rating, WatchedEntry
from movies.models import Credit, Genre, Movie
from .engine import Film, Preferences, Recommender


def favourites(user, provider):
    films = list(user.favourite_movies.filter(provider=provider.name).order_by("pk"))
    genres = user.favourite_genres.filter(provider=provider.name)
    labels = {g.external_id: g.name for g in genres}
    if not all(labels.values()):
        options = {g["id"]: g["name"] for g in provider.genres()}
        labels = {key: options.get(key, name) for key, name in labels.items()}
    return {
        "movies": list(provider.saved_movies(films).values()),
        "genres": [{"id": key, "name": labels[key]} for key in sorted(labels)],
    }


def save_favourites(user, provider, movie_ids, genre_ids):
    movies = list(Movie.objects.filter(provider=provider.name, pk__in=movie_ids))
    options = {item["id"]: item["name"] for item in provider.genres()} if genre_ids else {}
    if len(movies) != len(set(movie_ids)):
        raise ValidationError({"movie_ids": "Choose films from the current catalogue."})
    if not set(genre_ids).issubset(options):
        raise ValidationError({"genre_ids": "Choose valid genres for this catalogue."})

    with transaction.atomic():
        account = User.objects.select_for_update().get(pk=user.pk)
        genres = [
            Genre.objects.update_or_create(
                provider=provider.name, external_id=key, defaults={"name": options[key]}
            )[0] for key in sorted(set(genre_ids))
        ]
        # A switch between the live and demo providers must not erase the other list.
        for relation, records in ((account.favourite_movies, movies), (account.favourite_genres, genres)):
            previous = relation.filter(provider=provider.name).values_list("pk", flat=True)
            relation.remove(*previous)
            relation.add(*records)


def viewer_history(user, provider):
    scope = {"user": user, "movie__provider": provider.name}
    watched = list(WatchedEntry.objects.filter(**scope).order_by(
        "-created_at", "-pk").values_list("movie_id", flat=True))
    favourites = list(user.favourite_movies.filter(provider=provider.name).order_by(
        "pk").values_list("pk", flat=True))
    preferences = Preferences(
        user_id=user.pk, watched=set(watched), favourites=set(favourites),
        genres=set(user.favourite_genres.filter(provider=provider.name).values_list("external_id", flat=True)),
        ratings=dict(Rating.objects.filter(**scope).values_list("movie_id", "score")),
        votes=dict(MeterVote.objects.filter(**scope).values_list("movie_id", "choice")),
    )
    feedback = sorted(preferences.known, key=lambda pk: (-preferences.affinity(pk), pk))
    ordered = list(dict.fromkeys([*watched, *favourites, *feedback]))
    return preferences, ordered


def as_film(movie):
    actors, directors = {}, {}
    for credit in movie.credits.all():
        people = actors if credit.job == "Actor" else directors
        people[credit.person.external_id] = credit.person.name
    return Film(
        id=movie.pk, title=movie.title, synopsis=movie.synopsis,
        genres={g.external_id: g.name for g in movie.genres.all()},
        keywords={k.external_id: k.name for k in movie.keywords.all()},
        actors=actors, directors=directors,
    )


def source_info(movie_id, title, preferences):
    if movie_id in preferences.watched:
        kind = "watched"
    elif movie_id in preferences.favourites:
        kind = "favourite"
    elif movie_id in preferences.ratings:
        kind = "rated"
    else:
        kind = "voted"
    return {"id": movie_id, "title": title, "kind": kind}


def recommend(user, provider, engine: Recommender, movie_id, focus, page):
    prefs, ordered = viewer_history(user, provider)
    known = prefs.known
    if movie_id is not None and movie_id not in known:
        raise ValidationError({"movie_id": "Pick a film from your favourites or history."})
    seed = movie_id or next((pk for pk in ordered if prefs.affinity(pk) > 0), None)
    if seed is None:
        return {"needs_setup": True, "source": None, "sources": [], "results": [],
                "page": page, "has_next": False}

    # Mix recent watches with strong feedback, even for viewers with a long history.
    # Retain the full exclusion set independently of the similarity matrix size.
    strong = sorted(ordered, key=lambda pk: -abs(prefs.affinity(pk)))
    refs = [seed]
    for recent, influential in zip(ordered, strong):
        for pk in (recent, influential):
            if pk not in refs and len(refs) < 40:
                refs.append(pk)
        if len(refs) == 40:
            break
    ids = provider.prepare_recommendations(refs, known, focus, user.region.code)
    credits = Credit.objects.filter(job__in=["Actor", "Director"]).select_related(
        "person").order_by("billing_order", "pk")
    rows = Movie.objects.filter(provider=provider.name, pk__in=ids).exclude(title="").prefetch_related(
        "genres", "keywords", "releases", Prefetch("credits", queryset=credits)
    ).order_by("pk")
    movies = {movie.pk: movie for movie in rows if movie.pk not in known or movie.pk in refs}
    if seed not in movies:
        raise ValidationError("This title is unavailable. Choose another film or update your favourites.")
    features = [as_film(movie) for movie in movies.values()]
    ranked = engine.rank(features, prefs, seed, focus)
    return {
        "needs_setup": False,
        "source": source_info(seed, movies[seed].title, prefs),
        "sources": [source_info(pk, movies[pk].title, prefs) for pk in refs if pk in movies],
        **suggestion_cards(provider, movies, ranked, user.region.code, page),
    }


def suggestion_cards(provider, movies, ranked, region, page):
    limit = 12
    offset = (page - 1) * limit
    items = ranked[offset:offset + limit]
    cards = provider.saved_movies([movies[item.movie_id] for item in items])
    results = []
    for item in items:
        movie = movies[item.movie_id]
        date = next((r.release_date for r in movie.releases.all()
                     if r.country.code == region), None)
        results.append({
            **cards[item.movie_id], "reason": item.reason,
            "genres": sorted(g.name for g in movie.genres.all()),
            "runtime_minutes": movie.runtime_minutes, "language": movie.language,
            "release_date": date,
        })

    return {"results": results, "page": page, "has_next": offset + limit < len(ranked)}
