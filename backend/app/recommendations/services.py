from sqlalchemy import delete, insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload

from ..db import now
from ..errors import ValidationError
from ..models import (
    Credit, Genre, MeterVote, Movie, Rating, User, WatchedEntry, user_favourite_genres, user_favourite_movies,
)
from .engine import Film, Preferences, Recommender


def favourite_movies(db: Session, user, provider_name):
    return list(db.scalars(select(Movie).join(user_favourite_movies, user_favourite_movies.c.movie_id == Movie.id)
                           .where(user_favourite_movies.c.user_id == user.id, Movie.provider == provider_name)
                           .order_by(Movie.id)))


def favourite_genres(db: Session, user, provider_name):
    return list(db.scalars(select(Genre).join(user_favourite_genres, user_favourite_genres.c.genre_id == Genre.id)
                           .where(user_favourite_genres.c.user_id == user.id, Genre.provider == provider_name)))


def favourites(db: Session, user, provider):
    films = favourite_movies(db, user, provider.name)
    labels = {g.external_id: g.name for g in favourite_genres(db, user, provider.name)}
    if not all(labels.values()):
        options = {g["id"]: g["name"] for g in provider.genres()}
        labels = {key: options.get(key, name) for key, name in labels.items()}
    return {
        "movies": list(provider.saved_movies(films).values()),
        "genres": [{"id": key, "name": labels[key]} for key in sorted(labels)],
    }


def save_favourites(db: Session, user, provider, movie_ids, genre_ids):
    movies = list(db.scalars(select(Movie).where(Movie.provider == provider.name, Movie.id.in_(movie_ids))))
    options = {item["id"]: item["name"] for item in provider.genres()} if genre_ids else {}
    if len(movies) != len(set(movie_ids)):
        raise ValidationError({"movie_ids": "Choose films from the current catalogue."})
    if not set(genre_ids).issubset(options):
        raise ValidationError({"genre_ids": "Choose valid genres for this catalogue."})

    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    genres = []
    for key in sorted(set(genre_ids)):
        stmt = pg_insert(Genre).values(provider=provider.name, external_id=key, name=options[key], refreshed_at=now())
        stmt = stmt.on_conflict_do_update(constraint="genre_provider_identity",
                                          set_={"name": stmt.excluded.name, "refreshed_at": stmt.excluded.refreshed_at})
        genres.append(db.scalar(stmt.returning(Genre.id)))
    # A switch between the live and demo providers must not erase the other list.
    for table, column, model, ids in (
        (user_favourite_movies, "movie_id", Movie, [m.id for m in movies]),
        (user_favourite_genres, "genre_id", Genre, genres),
    ):
        scoped = select(model.id).where(model.provider == provider.name)
        db.execute(delete(table).where(table.c.user_id == user.id, table.c[column].in_(scoped)))
        if ids:
            db.execute(insert(table), [{"user_id": user.id, column: pk} for pk in dict.fromkeys(ids)])
    db.commit()


def viewer_history(db: Session, user, provider):
    def scoped(model, *columns):
        return (select(*columns).join(Movie, Movie.id == model.movie_id)
                .where(model.user_id == user.id, Movie.provider == provider.name))

    watched = list(db.scalars(scoped(WatchedEntry, WatchedEntry.movie_id)
                              .order_by(WatchedEntry.created_at.desc(), WatchedEntry.id.desc())))
    favourites_ = [m.id for m in favourite_movies(db, user, provider.name)]
    preferences = Preferences(
        user_id=user.id, watched=set(watched), favourites=set(favourites_),
        genres={g.external_id for g in favourite_genres(db, user, provider.name)},
        ratings=dict(db.execute(scoped(Rating, Rating.movie_id, Rating.score)).all()),
        votes=dict(db.execute(scoped(MeterVote, MeterVote.movie_id, MeterVote.choice)).all()),
    )
    feedback = sorted(preferences.known, key=lambda pk: (-preferences.affinity(pk), pk))
    ordered = list(dict.fromkeys([*watched, *favourites_, *feedback]))
    return preferences, ordered


def as_film(movie):
    actors, directors = {}, {}
    for credit in movie.credits:
        if credit.job not in ("Actor", "Director"):
            continue
        people = actors if credit.job == "Actor" else directors
        people[credit.person.external_id] = credit.person.name
    return Film(
        id=movie.id, title=movie.title, synopsis=movie.synopsis,
        genres={g.external_id: g.name for g in movie.genres},
        keywords={k.external_id: k.name for k in movie.keywords},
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


def recommend(db: Session, user, provider, engine: Recommender, movie_id, focus, page):
    prefs, ordered = viewer_history(db, user, provider)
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
    ids = provider.prepare_recommendations(refs, known, focus, user.region)
    rows = db.scalars(select(Movie).where(Movie.provider == provider.name, Movie.id.in_(ids), Movie.title != "")
                      .options(selectinload(Movie.genres), selectinload(Movie.keywords),
                               selectinload(Movie.releases), selectinload(Movie.credits).joinedload(Credit.person))
                      .order_by(Movie.id))
    movies = {movie.id: movie for movie in rows if movie.id not in known or movie.id in refs}
    if seed not in movies:
        raise ValidationError("This title is unavailable. Choose another film or update your favourites.")
    features = [as_film(movie) for movie in movies.values()]
    ranked = engine.rank(features, prefs, seed, focus)
    return {
        "needs_setup": False,
        "source": source_info(seed, movies[seed].title, prefs),
        "sources": [source_info(pk, movies[pk].title, prefs) for pk in refs if pk in movies],
        **suggestion_cards(provider, movies, ranked, user.region, page),
    }


def suggestion_cards(provider, movies, ranked, region, page):
    limit = 12
    offset = (page - 1) * limit
    items = ranked[offset:offset + limit]
    cards = provider.saved_movies([movies[item.movie_id] for item in items])
    results = []
    for item in items:
        movie = movies[item.movie_id]
        date = next((r.release_date for r in movie.releases if r.country == region), None)
        results.append({
            **cards[item.movie_id], "reason": item.reason,
            "genres": sorted(g.name for g in movie.genres),
            "runtime_minutes": movie.runtime_minutes, "language": movie.language,
            "release_date": date,
        })

    return {"results": results, "page": page, "has_next": offset + limit < len(ranked)}
