import json
from copy import deepcopy
from datetime import date, timedelta
from unittest.mock import Mock, patch

import pytest
from sqlalchemy import insert, select, update

from app.config import ImproperlyConfigured, settings
from app.db import now
from app.models import (
    Genre, MeterVote, Movie, MovieRelease, Rating, WatchedEntry, WatchlistEntry, movie_genres,
    user_favourite_movies,
)
from app.providers.tmdb_client import TemporaryFailure
from app.recommendations.engine import ContentRecommender, Film, Preferences
from app.recommendations.moods import PROFILES, load_profiles, match_movie

from .conftest import create_user, make_client, sign_in

FAVOURITES = "/api/v1/me/favourites/"
NEXT = "/api/v1/recommendations/next/"
MOOD = "/api/v1/recommendations/mood/"


# --- Ranking engine (unchanged from the Django version) -------------------------------------

def rank(films, focus="balanced", **preferences):
    return ContentRecommender().rank(films, Preferences(1, **preferences), 1, focus)


@pytest.mark.parametrize("focus,expected,name", [("actors", 2, "Asha"), ("director", 3, "Lee"),
                                                 ("genre", 4, "drama")])
def test_focus_requires_shared_ids_and_explains_match(focus, expected, name):
    films = [Film(1, "First", actors={"7": "Asha"}, directors={"8": "Lee"}, genres={"9": "Drama"}),
             Film(2, "Cast", actors={"7": "Asha"}), Film(3, "Crew", directors={"8": "Lee"}),
             Film(4, "Genre", genres={"9": "Drama"}, actors={"10": "Asha"})]
    result = rank(films, focus)
    assert [r.movie_id for r in result] == [expected]
    assert name in result[0].reason


def test_style_and_feedback():
    films = [Film(1, "Source", keywords={"1": "voyage"}, actors={"7": "Asha"}, synopsis="A ship crosses the frozen sea"),
             Film(2, "Cast", actors={"7": "Asha"}), Film(3, "Setting", synopsis="Sailors brave a frozen sea"),
             Film(4, "Themes", keywords={"1": "voyage"}, synopsis="A ship crosses the frozen sea")]
    assert [r.movie_id for r in rank(films, "style")] == [4, 3]
    assert rank([Film(2, "Other")]) == []
    drama = {"1": "Drama"}
    films = [Film(1, "Source", genres=drama), Film(2, "History", actors={"7": "Asha"}),
             Film(3, "Related", genres=drama, actors={"7": "Asha"}),
             Film(4, "Alternative", genres=drama, actors={"8": "Bob"}), Film(5, "Known", genres=drama)]
    for feedback, first in [({"ratings": {2: 10}}, 3), ({"ratings": {2: 1}}, 4),
                            ({"votes": {2: "skip"}}, 4), ({"watched": {1, 2}}, 3)]:
        results = rank(films, favourites={5}, **feedback)
        assert {r.movie_id for r in results} == {3, 4} and results[0].movie_id == first


# --- Next-watch API ------------------------------------------------------------------------

@pytest.fixture
def films(db, seeded):
    return {m.external_id: m for m in db.scalars(select(Movie).where(Movie.provider == "demo"))}


@pytest.fixture
def user(db):
    return create_user(db, "viewer", "viewer@example.org")


@pytest.fixture
def member(client, db, user):
    return sign_in(client, db, user)


def test_auth_and_cold_start(member):
    response = member.get(NEXT)
    assert response.json()["needs_setup"] and "no-store" in response.headers["cache-control"]
    for path in (NEXT, FAVOURITES):
        assert make_client().get(path).status_code == 401


def test_replacing_favourites_is_provider_scoped_and_validated(member, db, films, user):
    orbit = films["orbit"]
    other = Movie(provider="tmdb", external_id="132", title="Other")
    db.add(other)
    db.flush()
    db.execute(insert(user_favourite_movies).values(user_id=user.id, movie_id=other.id))
    db.commit()

    def save(movies, genres):
        return member.put(FAVOURITES, json={"movie_ids": movies, "genre_ids": genres})

    for _ in range(2):
        result = save([orbit.id] * 2, ["adventure"] * 2).json()
        assert [m["id"] for m in result["movies"]] == [orbit.id]
        assert result["genres"] == [{"id": "adventure", "name": "Adventure"}]
    for movie_ids, genres in [([other.id], []), ([], ["nonexistent"]), ([1] * 31, [])]:
        assert save(movie_ids, genres).status_code == 400
    assert member.get(FAVOURITES).json() == result
    assert member.get(NEXT).json()["source"]["kind"] == "favourite"
    assert save([], []).json() == {"movies": [], "genres": []}
    assert list(db.scalars(select(user_favourite_movies.c.movie_id))) == [other.id]


def test_history_is_private_and_request_is_validated(member, db, films):
    other = create_user(db, "other", "other@example.org", region="US")
    db.add(WatchedEntry(user_id=other.id, movie_id=films["orbit"].id))
    db.commit()
    assert member.get(NEXT).json()["needs_setup"]
    for params in [{"movie_id": films["orbit"].id}, {"focus": "unknown"}, {"page": 0}]:
        assert member.get(NEXT, params=params).status_code == 400


def test_recent_watch_director_matches_and_country_dates(member, db, films, user):
    orbit = films["orbit"]
    for entry in (WatchedEntry(user_id=user.id, movie_id=films["tide"].id),
                  WatchedEntry(user_id=user.id, movie_id=orbit.id, created_at=now() + timedelta(seconds=1)),
                  WatchlistEntry(user_id=user.id, movie_id=films["signal"].id)):
        db.add(entry)
        db.commit()
    data = member.get(NEXT, params={"focus": "director"}).json()
    assert data["source"] == {"id": orbit.id, "title": "Orbit Zero", "kind": "watched"}
    assert sorted(m["id"] for m in data["results"]) == sorted(films[n].id for n in ("signal", "hollow"))
    for item in data["results"]:
        assert "Riya Vale" in item["reason"]
        release = db.scalar(select(MovieRelease.release_date).where(
            MovieRelease.movie_id == item["id"], MovieRelease.country == "IN"))
        assert item["release_date"] == release.isoformat()
    data = member.get(NEXT, params={"movie_id": films["tide"].id}).json()
    assert data["source"]["id"] == films["tide"].id
    assert orbit.id not in [m["id"] for m in data["results"]]


def test_positive_feedback_seeds_and_negative_feedback_excludes(member, db, films, user):
    db.add(MeterVote(user_id=user.id, movie_id=films["hollow"].id, choice="skip"))
    db.commit()
    assert member.get(NEXT).json()["needs_setup"]
    db.add(Rating(user_id=user.id, movie_id=films["orbit"].id, score=9))
    db.commit()
    data = member.get(NEXT, params={"focus": "director"}).json()
    assert data["source"]["kind"] == "rated"
    assert [m["id"] for m in data["results"]] == [films["signal"].id]
    db.add(MeterVote(user_id=user.id, movie_id=films["signal"].id, choice="must_watch",
                     created_at=now() + timedelta(seconds=1), updated_at=now() + timedelta(seconds=1)))
    db.commit()
    assert member.get(NEXT).json()["source"]["kind"] == "voted"
    assert member.get(NEXT, params={"movie_id": films["orbit"].id, "focus": "director"}).json()["results"] == []


def test_pagination_and_long_history(member, db, films, user):
    orbit = films["orbit"]
    db.execute(insert(user_favourite_movies).values(user_id=user.id, movie_id=orbit.id))
    genre = next(g for g in orbit.genres if g.external_id == "adventure")
    for i in range(56):
        film = Movie(provider="demo", external_id=f"extra{i}", title=f"Extra {i}")
        db.add(film)
        db.flush()
        db.execute(insert(movie_genres).values(movie_id=film.id, genre_id=genre.id))
        if i < 41:
            db.add(WatchedEntry(user_id=user.id, movie_id=film.id))
    db.commit()
    pages = [member.get(NEXT, params={"focus": "genre", "page": p}).json() for p in (1, 2)]
    assert len(pages[0]["sources"]) == 40
    assert orbit.id in [s["id"] for s in pages[0]["sources"]]
    assert len(pages[0]["results"]) == 12 and pages[0]["has_next"] and not pages[1]["has_next"]
    found = [m["id"] for page in pages for m in page["results"]]
    assert len(found) == len(set(found)) == 17
    watched = set(db.scalars(select(WatchedEntry.movie_id)))
    assert not watched.intersection(found)


def test_provider_fetches_missing_metadata_and_matches_by_cast(member, db, user, monkeypatch):
    monkeypatch.setattr(settings, "MOVIE_PROVIDER", "tmdb")
    monkeypatch.setattr(settings, "TMDB_READ_ACCESS_TOKEN", "test-token")
    seed = Movie(provider="tmdb", external_id="1", title="First")
    db.add(seed)
    db.flush()
    db.add(WatchedEntry(user_id=user.id, movie_id=seed.id))
    db.commit()
    genre = {"id": 9, "name": "Drama"}
    detail = {"original_language": "en", "genres": [genre], "credits": {"cast": [{"id": 25, "name": "Mira", "order": 0}]},
              "keywords": {"keywords": [{"id": 5, "name": "voyage"}]}}
    responses = {
        "movie/1": dict(detail, id=1, title="First"), "movie/2": dict(detail, id=2, title="Second"),
        "genre/movie/list": {"genres": [genre]},
        "discover/movie": {"results": [{"id": 2, "title": "Second", "genre_ids": [9], "original_language": "en"}],
                           "total_pages": 1},
    }
    with patch("app.providers.tmdb_client.Client.get", side_effect=lambda path, **_: responses[path]) as get:
        data = member.get(NEXT, params={"focus": "actors"}).json()
        get.assert_any_call("discover/movie", include_adult="false", include_video="false", with_cast="25")
    assert [m["title"] for m in data["results"]] == ["Second"]
    assert "Mira" in data["results"][0]["reason"]
    db.expire_all()
    assert [k.name for k in db.get(Movie, seed.id).keywords] == ["voyage"]


# --- Mood picks ----------------------------------------------------------------------------

def picks(client, mood="happy", **params):
    response = client.get(MOOD, params={"mood": mood, **params})
    assert response.status_code == 200, response.text
    assert "no-store" in response.headers["cache-control"]
    return response.json()


def test_all_moods_return_explanations_and_change(client, films):
    for mood, profile in PROFILES.items():
        same = picks(client, mood)
        assert (same["target"], same["mode"]) == (mood, "match")
        assert same["results"] and all(r["reason"].strip() for r in same["results"])
        changed = picks(client, mood, mode="change")
        assert changed["target"] == profile["change_to"] != mood
        assert changed["results"] == picks(client, profile["change_to"])["results"]


def test_weights_and_keyword_explanations(films):
    profile = {"genres": {"adventure": 3, "comedy": 5}, "keywords": {"road trip": 4}, "aim": "fun"}
    result = match_movie(films["june"], profile)
    assert result.score == 12 and "road trip" in result.reason
    assert match_movie(films["night"], profile) is None
    profile["genres"] = {}
    assert match_movie(films["june"], profile).score == 4


@pytest.mark.parametrize("change", [{"genres": {"drama": -1}}, {"keywords": {}}, {"change_to": "happy"},
                                    {"change_to": "unknown"}, {"reasons": {"unknown": "Invalid"}}])
def test_invalid_profiles_fail_early(change):
    profiles = deepcopy(PROFILES)
    profiles["happy"].update(change)
    file = Mock()
    file.read_text.return_value = json.dumps(profiles)
    with pytest.raises(ImproperlyConfigured):
        load_profiles(file)


def test_specific_matches_follow_mood_and_mode(client, films):
    happy = picks(client, "sad", mode="change")["results"]
    assert happy[0]["title"] == "Borrowed June" and "road trip" in happy[0]["reason"]
    assert "Orbit Zero" not in [r["title"] for r in happy]
    assert picks(client, "scared")["results"][0]["title"] == "The Hollow"
    assert picks(client, "excited")["results"][0]["title"] == "Night Run"


def test_language_and_time_limits(client, db, films):
    assert [r["title"] for r in picks(client, "excited", language="ja", max_minutes=108)["results"]] == ["Night Run"]
    assert picks(client, "excited", language="ja", max_minutes=107)["results"] == []
    db.execute(update(Movie).where(Movie.id == films["night"].id).values(runtime_minutes=None))
    db.commit()
    assert picks(client, "excited", language="ja", max_minutes=108)["results"] == []


def test_era_uses_local_release(client, db, films):
    june = films["june"].id
    for country, day in (("IN", date(1999, 12, 31)), ("US", date(2000, 1, 1))):
        db.execute(update(MovieRelease).where(MovieRelease.movie_id == june, MovieRelease.country == country)
                   .values(release_date=day))
    db.commit()
    for region, era, expected in [("IN", "1990s", 1), ("US", "1990s", 0), ("US", "2000s", 1), ("GB", "2000s", 0)]:
        assert len(picks(client, language="ta", era=era, region=region)["results"]) == expected


def test_personal_exclusions_and_account_region(client, db, films):
    account = create_user(db, "viewer", "viewer@example.org", region="US")
    db.add(WatchedEntry(user_id=account.id, movie_id=films["june"].id))
    db.commit()
    assert picks(client, language="ta")["results"]
    sign_in(client, db, account)
    assert not picks(client, language="ta")["results"]
    release = next(r.release_date for r in films["night"].releases if r.country == "US")
    assert picks(client, "excited", language="ja")["results"][0]["release_date"] == release.isoformat()


def test_rejects_invalid_params(client, films):
    assert client.get(MOOD).status_code == 400
    for key, value in [("mood", "unknown"), ("mode", "anything"), ("era", "yesterday"), ("max_minutes", 0),
                       ("max_minutes", 1441), ("language", "eng"), ("page", -1), ("region", "XX")]:
        assert client.get(MOOD, params={"mood": "happy", key: value}).status_code == 400, key


def test_mood_pagination_is_stable(client, db, films):
    comedy = next(g for g in films["june"].genres if g.name == "Comedy")
    for n in range(13):
        movie = Movie(provider="demo", external_id=f"fun{n}", title=f"Fun {n}", language="de")
        db.add(movie)
        db.flush()
        db.execute(insert(movie_genres).values(movie_id=movie.id, genre_id=comedy.id))
    db.commit()
    first, last = [picks(client, language="de", page=p) for p in (1, 2)]
    assert first["has_next"] and not last["has_next"] and len(first["results"]) == 12
    assert last["results"][0]["title"] == "Fun 12"
    assert len({r["id"] for r in first["results"] + last["results"]}) == 13


@pytest.fixture
def tmdb_moods(monkeypatch, films):
    monkeypatch.setattr(settings, "MOVIE_PROVIDER", "tmdb")
    monkeypatch.setattr(settings, "TMDB_READ_ACCESS_TOKEN", "fixture")


def test_one_dropped_detail_keeps_other_matches(client, tmdb_moods):
    genre = {"id": 35, "name": "Comedy"}
    rows = [{"id": n, "title": f"Comedy {n}", "genre_ids": [35]} for n in (1, 2)]
    offline = {"movie/1"}

    def fetch(path, **kwargs):
        if path == "genre/movie/list":
            return {"genres": [genre]}
        if path == "discover/movie":
            return {"results": rows, "total_pages": 1}
        if path in offline:
            raise TemporaryFailure()
        return {**rows[int(path[-1]) - 1], "genres": [genre]}

    with patch("app.providers.tmdb_client.Client.get", side_effect=fetch) as get:
        first = picks(client)
        assert first["partial"] and [m["title"] for m in first["results"]] == ["Comedy 2"]
        offline.clear()
        second = picks(client)
        assert not second["partial"]
        assert sorted(m["title"] for m in second["results"]) == ["Comedy 1", "Comedy 2"]
        assert sum(c.args[0] == "movie/2" for c in get.call_args_list) == 1


def test_discovery_outage_uses_only_recent_live_records(client, db, tmdb_moods):
    movie = Movie(provider="tmdb", external_id="4", title="Live title", language="hi", runtime_minutes=90)
    genre = Genre(provider="tmdb", external_id="35", name="Comedy")
    movie.genres.append(genre)
    db.add(movie)
    db.commit()
    with patch("app.providers.tmdb_client.Client.get", side_effect=TemporaryFailure):
        result = picks(client, language="hi", max_minutes=90)
        assert result["partial"] and [m["title"] for m in result["results"]] == ["Live title"]
        for filters in [{"language": "fr"}, {"max_minutes": 80}, {"era": "1990s"}]:
            assert client.get(MOOD, params={"mood": "happy", **filters}).status_code == 503
        db.execute(update(Movie).where(Movie.id == movie.id).values(refreshed_at=now() - timedelta(hours=1)))
        db.commit()
        assert client.get(MOOD, params={"mood": "happy"}).status_code == 503


def test_tmdb_narrows_discovery_and_checks_details(client, tmdb_moods):
    genres = [{"id": 35, "name": "Comedy"}, {"id": 80, "name": "Crime"}]
    rows = [{"id": i, "title": f"Film {i}", "original_language": "fr", "genre_ids": [35]} for i in (1, 2)]

    def fetch(path, **kwargs):
        if path == "genre/movie/list":
            return {"genres": genres}
        if path == "discover/movie":
            return {"results": rows, "total_pages": 1}
        row = rows[int(path[-1]) - 1]
        return {**row, "genres": genres[:1], "runtime": 90 if row["id"] == 1 else 105,
                "keywords": {"keywords": [{"id": 8, "name": "Road Trip"}]},
                "release_dates": {"results": [{"iso_3166_1": "FR", "release_dates": [
                    {"type": 3, "release_date": "1995-10-15"}]}]}}

    with patch("app.providers.tmdb_client.Client.get", side_effect=fetch) as get:
        data = picks(client, region="FR", language="fr", max_minutes=90, era="1990s")
        get.assert_any_call("discover/movie", include_adult="false", include_video="false",
                            with_genres="35", with_original_language="fr", region="FR",
                            with_release_type="2|3|4|5|6", **{"with_runtime.lte": 90,
                            "release_date.gte": "1990-01-01", "release_date.lte": "1999-12-31"})
    assert [row["title"] for row in data["results"]] == ["Film 1"]
    assert "road trip" in data["results"][0]["reason"]
