from sqlalchemy import case, select
from sqlalchemy.orm import Session, selectinload

from ..errors import NotFound
from ..models import Credit, Genre, Movie, MovieRelease, Person, movie_genres
from .base import MoodCandidates, Page, Query


def page_of(rows, page, transform, size=24):
    # 24 fills the last row of the 6/4/3/2-column film grid.
    offset = (page - 1) * size
    batch = list(rows[offset:offset + size + 1])
    return Page([transform(row) for row in batch[:size]], page, len(batch) > size)


def card(movie, region):
    return {
        "id": movie.id, "title": movie.title, "synopsis": movie.synopsis,
        "language": movie.language, "runtime_minutes": movie.runtime_minutes,
        "genres": sorted(g.name for g in movie.genres),
        "poster": movie.poster_path, "backdrop": movie.backdrop_path,
        "release_date": next((r.release_date for r in movie.releases if r.country == region), None),
    }


class DemoProvider:
    name = "demo"

    def __init__(self, db: Session):
        self.db = db

    def _catalogue(self):
        return (select(Movie).where(Movie.provider == self.name)
                .options(selectinload(Movie.genres), selectinload(Movie.releases)))

    def catalogue(self):
        return list(self.db.scalars(self._catalogue()))

    def prepare_recommendations(self, references, known, focus, region):
        return list(self.db.scalars(select(Movie.id).where(Movie.provider == self.name).order_by(Movie.id)))

    def mood_candidates(self, genres, filters):
        return MoodCandidates(list(self.db.scalars(select(Movie.id).where(Movie.provider == self.name))))

    def saved_movies(self, movies):
        return {m.id: {"id": m.id, "title": m.title, "poster": m.poster_path} for m in movies}

    def release_date(self, movie, region):
        return self.db.scalar(select(MovieRelease.release_date).where(
            MovieRelease.movie_id == movie.id, MovieRelease.country == region))

    def movies(self, query: Query):
        ids = select(Movie.id).where(Movie.provider == self.name)
        if query.q:
            ids = ids.where(Movie.title.icontains(query.q, autoescape=True))
        if query.language:
            ids = ids.where(Movie.language == query.language)
        if query.genre:
            ids = ids.where(Movie.id.in_(
                select(movie_genres.c.movie_id).join(Genre, Genre.id == movie_genres.c.genre_id)
                .where(Genre.external_id == query.genre)))
        if query.actor:
            ids = ids.where(Movie.id.in_(
                select(Credit.movie_id).join(Person, Person.id == Credit.person_id)
                .where(Credit.job == "Actor", Person.external_id == query.actor)))
        start, end = query.window()
        dated = query.listing in ("released", "upcoming") or start or end
        stmt = self._catalogue().where(Movie.id.in_(ids))
        if dated:
            release = (select(MovieRelease.movie_id, MovieRelease.release_date)
                       .where(MovieRelease.country == query.region))
            if start:
                release = release.where(MovieRelease.release_date >= start)
            if end:
                release = release.where(MovieRelease.release_date <= end)
            release = release.subquery()
            stmt = stmt.join(release, release.c.movie_id == Movie.id)
        if query.listing in ("released", "upcoming"):
            day = release.c.release_date
            stmt = stmt.order_by(day.asc() if query.listing == "upcoming" else day.desc(), Movie.id)
        else:
            stmt = stmt.order_by(case((Movie.external_id == "signal", 0), else_=1), Movie.id)
        return page_of(list(self.db.scalars(stmt)), query.page, lambda m: card(m, query.region))

    def detail(self, movie_id, region):
        movie = self.db.scalar(self._catalogue().where(Movie.id == movie_id))
        if movie is None:
            raise NotFound("No Movie matches the given query.")
        credits = movie.credits
        return {
            **card(movie, region),
            "directors": [c.person.name for c in credits if c.job == "Director"],
            "cast": [{"id": c.person.external_id, "name": c.person.name,
                      "character": c.character, "photo": c.person.profile_path}
                     for c in credits if c.job == "Actor"],
            "trailer": None,
        }

    def similar(self, movie_id, query):
        movie = self.db.scalar(self._catalogue().where(Movie.id == movie_id))
        if movie is None:
            raise NotFound("No Movie matches the given query.")
        shared = select(movie_genres.c.movie_id).where(
            movie_genres.c.genre_id.in_([g.id for g in movie.genres]))
        rows = self.db.scalars(self._catalogue().where(Movie.id != movie.id, Movie.id.in_(shared))
                               .order_by(Movie.id))
        return page_of(list(rows), query.page, lambda m: card(m, query.region))

    def genres(self):
        return [{"id": g.external_id, "name": g.name} for g in self.db.scalars(
            select(Genre).where(Genre.provider == self.name).order_by(Genre.name))]

    def languages(self):
        codes = self.db.scalars(select(Movie.language).where(Movie.provider == self.name)
                                .distinct().order_by(Movie.language))
        return [{"id": code, "name": code} for code in codes]

    def people(self, name, page):
        actors = select(Credit.person_id).where(Credit.job == "Actor")
        rows = self.db.scalars(select(Person).where(
            Person.provider == self.name, Person.name.icontains(name, autoescape=True),
            Person.id.in_(actors)).order_by(Person.name))
        return page_of(list(rows), page, lambda p: {"id": p.external_id, "name": p.name}, size=20)
