import math
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django_countries import countries
from rest_framework.exceptions import NotFound, ValidationError

from movies.models import Credit, Genre, Keyword, Movie, MovieRelease, Person, Trailer
from .base import MoodCandidates, Page, ProviderUnavailable, Query
from .tmdb_client import Client, TemporaryFailure, TTL_SECONDS

# Bound concurrency across requests within the same application process.
lookups = ThreadPoolExecutor(max_workers=4)

GRID_PAGE_SIZE = 24  # divisible by every film-grid column count (6, 4, 3, 2)
TMDB_PAGE_SIZE = 20
TMDB_MAX_PAGE = 500


def image_url(path, size="w500"):
    if path and re.fullmatch(r"/[a-zA-Z0-9_.-]+", path):
        return f"https://image.tmdb.org/t/p/{size}{path}"
    return ""


def public_dates(payload):
    dates = {}
    for market in payload.get("results", []):
        code = market.get("iso_3166_1")
        if code not in countries.countries:
            continue
        for entry in market.get("release_dates", []):
            # Exclude festival premieres. Choose the earliest public format.
            if entry.get("type") not in (2, 3, 4, 5, 6):
                continue
            try:
                day = date.fromisoformat(entry["release_date"][:10])
            except (KeyError, ValueError, TypeError):
                continue
            dates[code] = min(day, dates.get(code, date.max))
    return dates


def video(data):
    candidates = [
        v for v in data.get("videos", {}).get("results", [])
        if v.get("site") == "YouTube" and v.get("type") == "Trailer"
        and re.fullmatch(r"[A-Za-z0-9_-]{11}", v.get("key") or "")
    ]
    return max(candidates, key=lambda v: bool(v.get("official")), default=None)


def fields(item):
    return {
        "title": item.get("title") or item.get("original_title") or "Untitled",
        "synopsis": item.get("overview") or "",
        "language": item.get("original_language") or "",
        "poster_path": item.get("poster_path") or "",
        "backdrop_path": item.get("backdrop_path") or "",
    }


def card(movie_id, item, release, genres):
    info = fields(item)
    return {
        "id": movie_id, "title": info["title"], "synopsis": info["synopsis"],
        "language": info["language"], "runtime_minutes": item.get("runtime") or None,
        "poster": image_url(info["poster_path"]),
        "backdrop": image_url(info["backdrop_path"], "w1280"),
        "genres": genres, "release_date": release,
    }


def named_records(model, items):
    records = {}
    for item in items:
        attrs = {"name": item["name"]}
        if model is Person:
            attrs["profile_path"] = item.get("profile_path") or ""
        records[item["id"]] = model(provider="tmdb", external_id=str(item["id"]), **attrs)
    columns = ["name", "refreshed_at"]
    if model is Person:
        columns.append("profile_path")
    model.objects.bulk_create(
        [records[k] for k in sorted(records)], update_conflicts=True,
        unique_fields=["provider", "external_id"], update_fields=columns,
    )
    return records


@transaction.atomic
def store_detail(movie, data, dates, cast, crew, trailer):
    # Serialize concurrent refreshes and replace removed credits and release dates.
    movie = Movie.objects.select_for_update().get(pk=movie.pk)
    for key, value in fields(data).items():
        setattr(movie, key, value)
    movie.runtime_minutes = data.get("runtime") or None
    movie.save()
    movie.genres.set(named_records(Genre, data.get("genres", [])).values())
    movie.keywords.set(named_records(Keyword, data.get("keywords", {}).get("keywords", [])).values())
    movie.releases.all().delete()
    MovieRelease.objects.bulk_create([
        MovieRelease(movie=movie, country=code, release_date=day) for code, day in dates.items()
    ])
    people = named_records(Person, cast + crew)
    movie.credits.all().delete()
    Credit.objects.bulk_create([
        Credit(movie=movie, person=people[c["id"]], job="Actor",
               character=c.get("character") or "", billing_order=c.get("order"))
        for c in cast
    ] + [
        Credit(movie=movie, person=people[c["id"]], job=c["job"]) for c in crew
    ], ignore_conflicts=True)
    movie.trailers.all().delete()
    if trailer:
        Trailer.objects.create(movie=movie, site="YouTube", video_key=trailer["key"],
                               title=trailer.get("name") or "", official=bool(trailer.get("official")))


@transaction.atomic
def expire_metadata():
    """Retain identity keys referenced by users, but strip catalogue data."""
    cutoff = timezone.now() - timedelta(days=1)
    stale = {"provider": "tmdb", "refreshed_at__lt": cutoff}
    films = Movie.objects.filter(**stale).exclude(title="")
    ids = list(films.select_for_update().values_list("pk", flat=True))
    for model in (Credit, Trailer, MovieRelease, Movie.genres.through, Movie.keywords.through):
        model.objects.filter(movie_id__in=ids).delete()
    films.update(title="", synopsis="", language="", poster_path="", backdrop_path="",
                 runtime_minutes=None)
    Genre.objects.filter(**stale).exclude(name="").update(name="")
    Person.objects.filter(**stale, credits__isnull=True).delete()
    Keyword.objects.filter(**stale, movies__isnull=True).delete()


class TMDBProvider:
    name = "tmdb"

    def __init__(self, token):
        self.client = Client(token)

    def _hydrate(self, ids):
        # Keep network work off the database connection. Only the request thread
        # writes normalized detail records, and only when the cache lacks them.
        missing = list(Movie.objects.filter(
            provider=self.name, pk__in=ids, genres__isnull=True
        ).order_by("pk"))

        # One slow or failed title must not discard other completed lookups.
        pending = {lookups.submit(self._detail_data, movie): movie for movie in missing}
        failed = set()
        try:
            for future in as_completed(pending, timeout=13):
                movie = pending.pop(future)
                try:
                    data = future.result()
                except NotFound:
                    continue
                except ProviderUnavailable:
                    failed.add(movie.pk)
                    continue
                self._store(movie, data)
        except TimeoutError:
            failed.update(movie.pk for movie in pending.values())
        finally:
            for future in pending:
                future.cancel()
        return failed

    def prepare_recommendations(self, references, known, focus, region):
        failed = self._hydrate(references[:6])
        if references[0] in failed:
            raise ProviderUnavailable()
        source = self.local_movie(references[0])
        params = {}
        if focus in ("actors", "director"):
            job = "Actor" if focus == "actors" else "Director"
            people = source.credits.filter(job=job).order_by("billing_order", "id")
            ids = list(people.values_list("person__external_id", flat=True)[:5])
            if ids:
                params["with_cast" if focus == "actors" else "with_crew"] = "|".join(ids)
        elif focus == "genre":
            ids = source.genres.values_list("external_id", flat=True)
            if ids:
                params["with_genres"] = "|".join(ids)

        query = Query(region=region)
        if params:
            page = self._movie_page(self.client.get(
                "discover/movie", include_adult="false", include_video="false", **params
            ), query)
        else:
            page = self.similar(source.pk, query)
        candidates = [item["id"] for item in page.results if item["id"] not in known][:12]
        if not candidates:
            trending = self.movies(Query(region=region, listing="trending"))
            candidates = [item["id"] for item in trending.results if item["id"] not in known][:12]
        failed.update(self._hydrate(candidates))
        recent = Movie.objects.filter(provider=self.name, genres__isnull=False).order_by(
            "-refreshed_at", "pk"
        ).values_list("pk", flat=True).distinct()[:180]
        return [pk for pk in dict.fromkeys([*references, *candidates, *recent]) if pk not in failed]

    def mood_candidates(self, genres, filters):
        try:
            candidates = self._discover_mood(genres, filters)
        except TemporaryFailure:
            # Reuse only recently hydrated TMDB records. The ranker still
            # checks mood, watched history, runtime, language and regional era.
            recent = Movie.objects.filter(
                provider=self.name, genres__isnull=False,
                refreshed_at__gte=timezone.now() - timedelta(seconds=TTL_SECONDS),
            ).order_by("-refreshed_at", "pk").values_list("pk", flat=True).distinct()[:180]
            return MoodCandidates(list(recent), partial=True)
        failed = self._hydrate(candidates)
        return MoodCandidates([pk for pk in candidates if pk not in failed], partial=bool(failed))

    def _discover_mood(self, genres, filters):
        # Map names to live catalogue IDs here, keeping the mood weights portable.
        options = self.genres()
        ids = [g["id"] for g in options if g["name"].casefold() in genres]
        params = {"include_adult": "false", "include_video": "false"}
        if ids:
            params["with_genres"] = "|".join(ids)
        if filters.language:
            params["with_original_language"] = filters.language
        if filters.max_minutes:
            params["with_runtime.lte"] = filters.max_minutes
        if filters.years:
            start, end = filters.years
            params.update(region=filters.region, with_release_type="2|3|4|5|6")
            params["release_date.gte"] = f"{start}-01-01"
            params["release_date.lte"] = f"{end}-12-31"
        response = self.client.get("discover/movie", **params)
        page = self._movie_page(response, Query(region=filters.region), genre_options=options)
        return [item["id"] for item in page.results[:20]]

    def _summary(self, movie):
        try:
            item = self.client.get(f"movie/{movie.external_id}")
        except (ProviderUnavailable, NotFound):
            return None
        return fields(item) if not item.get("adult") else None

    def saved_movies(self, movies):
        expired = [movie for movie in movies if not movie.title]
        for movie, info in zip(expired, lookups.map(self._summary, expired)):
            if info:
                Movie.objects.filter(pk=movie.pk, title="").update(**info, refreshed_at=timezone.now())
                movie.title, movie.poster_path = info["title"], info["poster_path"]
        return {m.pk: {"id": m.pk, "title": m.title or "Unavailable film",
                       "poster": image_url(m.poster_path)} for m in movies}

    def genres(self):
        result = self.client.get("genre/movie/list")
        return [{"id": str(g["id"]), "name": g["name"]} for g in result["genres"]]

    def languages(self):
        rows = self.client.get("configuration/languages")
        return sorted([{"id": row["iso_639_1"], "name": row["english_name"]} for row in rows],
                      key=lambda lang: lang["name"])

    def people(self, name, page):
        result = self.client.get("search/person", query=name, page=page, include_adult="false")
        return Page([{"id": str(p["id"]), "name": p["name"]} for p in result["results"]
                     if not p.get("adult")], page, page < min(result["total_pages"], 500))

    def _dates(self, item):
        try:
            return public_dates(self.client.get(f"movie/{item['id']}/release_dates"))
        except NotFound:
            return {}

    def _movie_page(self, response, query, check_actor=False, genre_options=None):
        start, end = query.window()
        rows = [
            row for row in response["results"]
            if not row.get("adult") and not row.get("video")
            and (not query.language or row.get("original_language") == query.language)
            and (not query.genre or int(query.genre) in row.get("genre_ids", []))
        ]
        if check_actor and query.actor:
            cast = self.client.get(f"person/{query.actor}/movie_credits")["cast"]
            ids = {m["id"] for m in cast}
            rows = [m for m in rows if m["id"] in ids]

        # Search and trending can silently substitute a worldwide date.
        # Only show verified country dates. Undated lists fetch them on the film page.
        dates = {}
        if start or end:
            for row, markets in zip(rows, lookups.map(self._dates, rows)):
                day = markets.get(query.region)
                if day and (not start or day >= start) and (not end or day <= end):
                    dates[row["id"]] = day
            rows = [row for row in rows if row["id"] in dates]

        more = query.page < min(500, response["total_pages"])
        if not rows:
            return Page([], query.page, more)
        if genre_options is None:
            genre_options = self.genres()
        labels = {int(g["id"]): g["name"] for g in genre_options}
        # Keep local foreign keys stable. A summary must never overwrite full details.
        Movie.objects.bulk_create([
            Movie(provider=self.name, external_id=str(m["id"]), **fields(m))
            for m in sorted(rows, key=lambda row: row["id"])
        ], ignore_conflicts=True)
        movies = Movie.objects.filter(provider=self.name, external_id__in=[str(m["id"]) for m in rows])
        local = {int(m.external_id): m.pk for m in movies}
        result = [
            card(local[m["id"]], m, dates.get(m["id"]),
                 [labels[g] for g in m.get("genre_ids", []) if g in labels])
            for m in rows
        ]
        return Page(result, query.page, more)

    def _grid_page(self, path, page, **params):
        """Return one page of GRID_PAGE_SIZE results stitched from TMDB's 20-item pages.

        24 fills the last row of the 6/4/3/2-column film grid. Page N starts at raw
        item 24(N-1). Duplicates (TMDB lists can shift between pages) and items the
        grid never shows (adult, video) are dropped first, then the page is topped up
        from the following items so it still holds 24 where enough exist.
        """
        first = (page - 1) * GRID_PAGE_SIZE
        tmdb_page, offset = first // TMDB_PAGE_SIZE + 1, first % TMDB_PAGE_SIZE
        if tmdb_page > TMDB_MAX_PAGE:
            return {"results": [], "total_pages": 0}
        response = self.client.get(path, page=tmdb_page, **params)
        tmdb_total = min(TMDB_MAX_PAGE, response.get("total_pages", 0))
        rows, last = list(response.get("results", [])), response.get("results", [])
        picked, seen = [], set()

        def pick():
            picked.clear(); seen.clear()
            for row in rows[offset:]:
                if row.get("id") not in seen and not row.get("adult") and not row.get("video"):
                    seen.add(row.get("id")); picked.append(row)

        pick()
        # A short TMDB page is the last one; only a full page can have a successor.
        while (len(picked) < GRID_PAGE_SIZE and len(last) >= TMDB_PAGE_SIZE
               and tmdb_page < tmdb_total and len(rows) < offset + GRID_PAGE_SIZE + TMDB_PAGE_SIZE):
            tmdb_page += 1
            last = self.client.get(path, page=tmdb_page, **params).get("results", [])
            rows += last
            pick()
        total = response.get("total_results", tmdb_total * TMDB_PAGE_SIZE)
        total = min(total, tmdb_total * TMDB_PAGE_SIZE)
        return {"results": picked[:GRID_PAGE_SIZE], "total_pages": math.ceil(total / GRID_PAGE_SIZE)}

    def movies(self, query: Query):
        for value in (query.actor, query.genre):
            if value and not re.fullmatch(r"[1-9][0-9]{0,9}", value):
                raise ValidationError("Choose a valid actor and genre.")
        start, end = query.window()
        if start and end and start > end:
            return Page([], query.page, False)
        params = {}
        if query.q:
            path = "search/movie"
            params.update(query=query.q, include_adult="false", region=query.region)
        elif query.listing == "trending":
            path = "trending/movie/week"
        else:
            path = "discover/movie"
            params.update(include_adult="false", include_video="false")
            if start or end:
                params.update(region=query.region, with_release_type="2|3|4|5|6")
                if start:
                    params["release_date.gte"] = start.isoformat()
                if end:
                    params["release_date.lte"] = end.isoformat()
            for key, value in (("with_genres", query.genre), ("with_cast", query.actor),
                               ("with_original_language", query.language)):
                if value:
                    params[key] = value
        return self._movie_page(self._grid_page(path, query.page, **params), query, path != "discover/movie")

    def local_movie(self, movie_id):
        return get_object_or_404(Movie, pk=movie_id, provider=self.name)

    def similar(self, movie_id, query):
        movie = self.local_movie(movie_id)
        response = self._grid_page(f"movie/{movie.external_id}/similar", query.page)
        return self._movie_page(response, query)

    def _detail_data(self, movie):
        data = self.client.get(f"movie/{movie.external_id}",
                               append_to_response="credits,release_dates,videos,keywords")
        if str(data.get("id")) != movie.external_id:
            raise ProviderUnavailable()
        if data.get("adult"):
            raise NotFound("Film not found.")
        return data

    def release_date(self, movie, region):
        # Reuse the same short-lived provider response as the movie page. A
        # postponed release must not be authorized by an old database snapshot.
        data = self._detail_data(movie)
        return public_dates(data.get("release_dates", {})).get(region)

    def _store(self, movie, data):
        dates = public_dates(data.get("release_dates", {}))
        credits = data.get("credits", {})
        cast = credits.get("cast", [])
        crew = credits.get("crew", [])
        trailer = video(data)
        store_detail(movie, data, dates, cast, crew, trailer)
        return dates, cast, crew, trailer

    def detail(self, movie_id, region):
        movie = self.local_movie(movie_id)
        data = self._detail_data(movie)
        dates, cast, crew, trailer = self._store(movie, data)
        return {
            **card(movie.pk, data, dates.get(region), [g["name"] for g in data.get("genres", [])]),
            "directors": [c["name"] for c in crew if c["job"] == "Director"],
            "cast": [{"id": str(c["id"]), "name": c["name"], "character": c.get("character") or "",
                      "photo": image_url(c.get("profile_path"), "w185")} for c in cast],
            "trailer": trailer["key"] if trailer else None,
        }
