from django.db.models import Case, IntegerField, Value, When
from django.shortcuts import get_object_or_404

from movies.models import Genre, Movie, Person
from .base import MoodCandidates, Page, Query


def page_of(rows, page, transform, size=24):
    # 24 fills the last row of the 6/4/3/2-column film grid.
    offset = (page - 1) * size
    batch = list(rows[offset:offset + size + 1])
    return Page([transform(row) for row in batch[:size]], page, len(batch) > size)


def card(movie, region):
    return {
        "id": movie.pk, "title": movie.title, "synopsis": movie.synopsis,
        "language": movie.language, "runtime_minutes": movie.runtime_minutes,
        "genres": sorted(g.name for g in movie.genres.all()),
        "poster": movie.poster_path, "backdrop": movie.backdrop_path,
        "release_date": next((r.release_date for r in movie.releases.all()
                              if r.country.code == region), None),
    }


class DemoProvider:
    name = "demo"

    def prepare_recommendations(self, references, known, focus, region):
        return list(self.catalogue().order_by("pk").values_list("pk", flat=True))

    def mood_candidates(self, genres, filters):
        return MoodCandidates(list(self.catalogue().values_list("pk", flat=True)))

    def saved_movies(self, movies):
        return {m.pk: {"id": m.pk, "title": m.title, "poster": m.poster_path} for m in movies}

    def catalogue(self):
        return Movie.objects.filter(provider=self.name).prefetch_related("genres", "releases")

    def release_date(self, movie, region):
        return movie.releases.filter(country=region).values_list("release_date", flat=True).first()

    def movies(self, query: Query):
        rows = self.catalogue()
        if query.q:
            rows = rows.filter(title__icontains=query.q)
        if query.language:
            rows = rows.filter(language=query.language)
        if query.genre:
            rows = rows.filter(genres__external_id=query.genre)
        if query.actor:
            rows = rows.filter(credits__job="Actor", credits__person__external_id=query.actor)
        start, end = query.window()
        if start or end:
            dates = {"releases__country": query.region}
            if start:
                dates["releases__release_date__gte"] = start
            if end:
                dates["releases__release_date__lte"] = end
            rows = rows.filter(**dates)
        if query.listing in ("released", "upcoming"):
            field = "releases__release_date"
            rows = rows.order_by(field if query.listing == "upcoming" else "-" + field, "pk")
        else:
            rows = rows.order_by(Case(When(external_id="signal", then=Value(0)),
                                      default=Value(1), output_field=IntegerField()), "pk")
        return page_of(rows.distinct(), query.page, lambda m: card(m, query.region))

    def detail(self, movie_id, region):
        movie = get_object_or_404(self.catalogue(), pk=movie_id)
        credits = list(movie.credits.select_related("person").order_by("billing_order", "pk"))
        return {
            **card(movie, region),
            "directors": [c.person.name for c in credits if c.job == "Director"],
            "cast": [{"id": c.person.external_id, "name": c.person.name,
                      "character": c.character, "photo": c.person.profile_path}
                     for c in credits if c.job == "Actor"],
            "trailer": None,
        }

    def similar(self, movie_id, query):
        movie = get_object_or_404(self.catalogue(), pk=movie_id)
        rows = self.catalogue().exclude(pk=movie.pk).filter(
            genres__in=movie.genres.all()
        ).distinct().order_by("pk")
        return page_of(rows, query.page, lambda m: card(m, query.region))

    def genres(self):
        return [{"id": g.external_id, "name": g.name}
                for g in Genre.objects.filter(provider=self.name).order_by("name")]

    def languages(self):
        return [{"id": code, "name": code} for code in self.catalogue().order_by(
            "language").values_list("language", flat=True).distinct()]

    def people(self, name, page):
        rows = Person.objects.filter(provider=self.name, name__icontains=name,
                                     credits__job="Actor").distinct().order_by("name")
        return page_of(rows, page, lambda p: {"id": p.external_id, "name": p.name}, size=20)
