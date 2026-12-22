from datetime import date, timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.exc import IntegrityError

from app import cli
from app.admin import bulk, hide_and_resolve
from app.config import settings
from app.db import today
from app.models import (
    VOTE_CHOICES, Credit, Movie, MovieRelease, MeterVote, Person, Rating, Review, ReviewLike, ReviewReport,
    User, WatchedEntry, WatchlistEntry,
)
from app.providers.base import ProviderUnavailable
from app.providers.tmdb_client import Client
from app.security import make_password

from .conftest import create_user, make_client, sign_in, sign_out


def count(db, model, *where):
    return db.scalar(select(func.count()).select_from(model).where(*where))


def add_movie(db, external_id, provider="demo", **fields):
    movie = Movie(provider=provider, external_id=external_id, title=fields.pop("title", external_id),
                  language=fields.pop("language", "en"), **fields)
    db.add(movie)
    db.commit()
    return movie


# --- Model constraints (catalogue and activity) --------------------------------------------

def test_catalogue_constraints(db):
    movie = add_movie(db, "1", provider="test", title="North")
    for day, code in enumerate(["IN", "US"], start=1):
        db.add(MovieRelease(movie_id=movie.id, country=code, release_date=date(2026, 1, day)))
    db.commit()
    person = Person(provider="test", external_id="2", name="Sam")
    db.add(person)
    db.flush()
    for job in ("Actor", "Director"):
        db.add(Credit(movie_id=movie.id, person_id=person.id, job=job))
    db.commit()
    assert movie.runtime_minutes is None
    for bad in (
        MovieRelease(movie_id=movie.id, country="IN", release_date=date(2026, 1, 5)),
        MovieRelease(movie_id=movie.id, country="ZZ", release_date=date(2026, 1, 1)),
        Movie(provider="test", external_id="1", title="South", language="hi"),
        Credit(movie_id=movie.id, person_id=person.id, job="Actor"),
    ):
        db.add(bad)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    with pytest.raises(IntegrityError):
        db.execute(update(Movie).values(runtime_minutes=0))
    db.rollback()


def test_activity_constraints(db):
    user = create_user(db, "viewer", "viewer@example.com", region="US")
    other = create_user(db, "friend", "friend@example.com")
    movie = add_movie(db, "1", provider="test")
    for model, fields in [(Rating, {"score": 10}), (Review, {"text": "Lovely"}),
                          (MeterVote, {"choice": "timepass"}), (WatchedEntry, {}), (WatchlistEntry, {})]:
        db.add_all([model(user_id=user.id, movie_id=movie.id, **fields),
                    model(user_id=other.id, movie_id=movie.id, **fields)])
        db.commit()
        db.add(model(user_id=user.id, movie_id=movie.id, **fields))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    for statement in (update(Rating).values(score=0), update(Rating).values(score=11),
                      update(MeterVote).values(choice="maybe")):
        with pytest.raises(IntegrityError):
            db.execute(statement)
        db.rollback()


def test_demo_seed_is_repeatable_and_isolated(db):
    add_movie(db, "1", provider="test", title="North")
    for _ in range(2):
        cli.seed_demo(out=lambda *_: None)
    assert count(db, Movie, Movie.provider == "demo") == 9
    assert count(db, MovieRelease) == 18
    assert count(db, Credit) == 36
    assert db.scalar(select(Movie.title).where(Movie.provider == "test")) == "North"
    signal = db.scalar(select(Movie).where(Movie.external_id == "signal"))
    dates = {r.country: r.release_date for r in signal.releases}
    assert dates["US"] < today() < dates["IN"]


# --- Community API -------------------------------------------------------------------------

@pytest.fixture
def world(db):
    film = add_movie(db, "a", title="Film")
    owner = create_user(db, "a", "a@example.org")
    viewer = create_user(db, "b", "b@example.org", region="US")
    return film, owner, viewer, f"/api/v1/movies/{film.id}/"


def test_anonymous_read_only(client, world):
    film, owner, viewer, base = world
    for route in ("reviews/", "community/"):
        assert client.get(base + route).status_code == 200
    for route in ("rating/", "review/"):
        assert client.put(base + route, json={}).status_code == 401
    response = client.get("/api/v1/me/ratings/")
    assert (response.status_code, response.json()) == (401, {"detail": "Authentication credentials were not provided."})


def test_rating_boundaries_average_update_and_ownership(client, db, world):
    film, owner, viewer, base = world
    sign_in(client, db, owner)
    path = base + "rating/"
    for score in (0, 11, 1.5):
        assert client.put(path, json={"score": score}).status_code == 400
    for score in (1, 10):
        assert client.put(path, json={"score": score}).json() == {"score": score}
    assert count(db, Rating) == 1
    sign_in(client, db, viewer)
    assert client.get(path).status_code == 404
    client.put(path, json={"score": 5, "user": owner.id})
    assert client.get(base + "community/").json()["average"] == 7.5
    assert client.get("/api/v1/me/ratings/").json()["results"][0]["score"] == 5
    assert client.delete(path).status_code == 204
    assert db.scalar(select(Rating.score)) == 10


def test_independent_lists(client, db, world):
    film, owner, viewer, base = world
    sign_in(client, db, owner)
    for name in ("watchlist", "watched"):
        url = f"/api/v1/me/{name}/"
        for _ in range(2):
            assert client.put(url + f"{film.id}/").status_code == 204
        assert client.get(url).json()["count"] == 1
    client.delete(f"/api/v1/me/watchlist/{film.id}/")
    state = client.get(base + "community/").json()
    assert state["watched"] and not state["watchlist"]
    sign_in(client, db, viewer)
    assert client.get("/api/v1/me/watched/").json()["count"] == 0


def test_private_pagination_and_provider_boundaries(client, db, world):
    film, owner, viewer, base = world
    for i in range(21):
        movie = add_movie(db, str(i))
        db.add(Rating(user_id=owner.id, movie_id=movie.id, score=5))
    other = add_movie(db, "1", provider="other")
    db.add(Rating(user_id=owner.id, movie_id=other.id, score=1))
    db.commit()
    sign_in(client, db, owner)
    first = client.get("/api/v1/me/ratings/").json()
    assert (first["count"], len(first["results"])) == (21, 20)
    assert first["next"] == "https://testserver/api/v1/me/ratings/?page=2" and first["previous"] is None
    assert len(client.get("/api/v1/me/ratings/?page=2").json()["results"]) == 1
    assert client.get("/api/v1/me/ratings/?page=9").json() == {"detail": "Invalid page."}
    assert client.get(f"/api/v1/movies/{other.id}/community/").status_code == 404


def test_review_visibility_reactions_and_moderation(client, db, world):
    film, owner, viewer, base = world
    sign_in(client, db, owner)
    path, feed = base + "review/", base + "reviews/"
    assert client.put(path, json={"text": "   "}).status_code == 400
    for body in ("Old", "New"):
        assert client.put(path, json={"text": body, "spoiler": True}).status_code == 200
    item = db.scalar(select(Review))
    assert item.text == "New"
    assert client.get(feed).json()["results"][0]["mine"]
    sign_in(client, db, viewer)
    client.delete(path)
    assert count(db, Review) == 1
    root = f"/api/v1/reviews/{item.id}/"
    for _ in range(2):
        assert client.put(root + "like/").status_code == 204
        assert client.post(root + "report/", json={"reason": "Spam"}).status_code == 204
    row = client.get(feed).json()["results"][0]
    assert row["liked"] and row["reported"] and row["spoiler"] and not row["mine"]
    assert row["like_count"] == 1 and "email" not in row
    assert count(db, ReviewReport) == 1
    client.delete(root + "like/")
    assert count(db, ReviewLike) == 0
    hide_and_resolve(list(db.scalars(select(ReviewReport.id))))
    db.expire_all()
    assert db.scalar(select(ReviewReport.status)) == "resolved"
    assert client.get(feed).json()["count"] == 0
    assert client.put(root + "like/").status_code == 404
    sign_in(client, db, owner)
    client.put(path, json={"text": "Edit", "status": "visible"})
    mine = client.get("/api/v1/me/reviews/").json()["results"][0]
    assert mine["review"]["status"] == "hidden"
    bulk(Review, list(db.scalars(select(Review.id))), status=Review.VISIBLE)
    assert client.get(feed).json()["count"] == 1
    client.delete(path)
    assert count(db, Review) == 0 and count(db, ReviewReport) == 0


# --- Admin ---------------------------------------------------------------------------------

def admin_login(db, username, **flags):
    create_user(db, username, f"{username}@example.org", password="Adm1n-Probe-Secret!", is_staff=True, **flags)
    browser = make_client()
    response = browser.post("/admin/login", data={"username": username, "password": "Adm1n-Probe-Secret!"},
                            follow_redirects=False)
    assert response.status_code == 302, response.text
    return browser


def grant(db, username, codename):
    ct = db.scalar(text("INSERT INTO django_content_type (app_label, model) VALUES ('community', :m) RETURNING id"),
                   {"m": codename.split("_", 1)[1]})
    perm = db.scalar(text("INSERT INTO auth_permission (name, content_type_id, codename) VALUES (:c, :t, :c) "
                          "RETURNING id"), {"c": codename, "t": ct})
    db.execute(text("INSERT INTO accounts_user_user_permissions (user_id, permission_id) "
                    "SELECT id, :p FROM accounts_user WHERE username = :u"), {"p": perm, "u": username})
    db.commit()


def test_admin_requires_staff_and_both_permissions_to_hide(db, world):
    film, owner, viewer, base = world
    review = Review(user_id=owner.id, movie_id=film.id, text="Reported")
    db.add(review)
    db.flush()
    report = ReviewReport(user_id=viewer.id, review_id=review.id, reason="Spam")
    db.add(report)
    db.commit()
    assert make_client().get("/admin/review-report/list", follow_redirects=False).status_code == 302
    create_user(db, "plain", "plain@example.org", password="Adm1n-Probe-Secret!")
    refused = make_client().post("/admin/login", data={"username": "plain", "password": "Adm1n-Probe-Secret!"})
    assert refused.status_code == 400

    browser = admin_login(db, "staff")
    action = f"/admin/review-report/action/hide-and-resolve?pks={report.id}"
    assert browser.get("/admin/review-report/list").status_code == 200
    assert browser.get("/admin/user/list").status_code in (403, 404)
    grant(db, "staff", "change_reviewreport")
    assert browser.get(action, follow_redirects=False).status_code == 403
    grant(db, "staff", "change_review")
    assert browser.get(action, follow_redirects=False).status_code == 302
    db.expire_all()
    assert (db.get(Review, review.id).status, db.get(ReviewReport, report.id).status) == ("hidden", "resolved")

    boss = admin_login(db, "boss", is_superuser=True)
    assert boss.get(f"/admin/review/action/restore?pks={review.id}", follow_redirects=False).status_code == 302
    assert boss.get("/admin/user/list").status_code == 200
    db.expire_all()
    assert db.get(Review, review.id).status == "visible"


# --- Watch-Worthy Meter --------------------------------------------------------------------

@pytest.fixture
def meter(db):
    film = add_movie(db, "test", title="North")
    db.add_all([MovieRelease(movie_id=film.id, country="IN", release_date=today()),
                MovieRelease(movie_id=film.id, country="US", release_date=today() + timedelta(days=1))])
    users = [create_user(db, f"user{i}", f"viewer{i}@example.org") for i in range(10)]
    base = f"/api/v1/movies/{film.id}/"
    return film, users, base + "meter/", base + "vote/"


def populate(db, film, users, counts):
    choices = [choice for choice, n in zip(VOTE_CHOICES, counts) for _ in range(n)]
    db.add_all([MeterVote(user_id=u.id, movie_id=film.id, choice=c) for u, c in zip(users, choices)])
    db.commit()


def test_meter_public_empty_and_requires_login(client, meter):
    film, users, url, vote = meter
    response = client.get(url)
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    data = response.json()
    assert data["released"] and not data["can_vote"] and data["my_vote"] is None
    assert (data["total_votes"], data["verdict"]) == (0, "Not enough votes yet")
    assert [row["percentage"] for row in data["choices"]] == [0, 0, 0]
    assert client.put(vote, json={"choice": "skip"}).status_code == 401
    assert client.delete(vote).status_code == 401


def test_meter_threshold_and_ties(client, db, meter):
    film, users, url, vote = meter
    populate(db, film, users, (2, 2, 0))
    assert client.get(url).json()["verdict"] == "Not enough votes yet"
    sign_in(client, db, users[4])
    result = client.put(vote, json={"choice": "timepass"}).json()
    assert (result["verdict"], result["total_votes"], result["minimum_votes"]) == ("Timepass", 5, 5)
    assert [r["percentage"] for r in result["choices"]] == [40, 60, 0]
    assert client.delete(vote).status_code == 204
    assert client.get(url).json()["verdict"] == "Not enough votes yet"


@pytest.mark.parametrize("counts,verdict,percentages", [
    ((3, 3, 1), "Mixed", None), ((2, 2, 2), "Mixed", [33.33] * 3), ((2, 2, 3), "Skip", [28.57, 28.57, 42.86]),
])
def test_meter_verdicts(client, db, meter, counts, verdict, percentages):
    film, users, url, vote = meter
    populate(db, film, users, counts)
    data = client.get(url, params={"region": "US"}).json()
    assert data["verdict"] == verdict and not data["released"]
    assert [r["count"] for r in data["choices"]] == list(counts)
    if percentages:
        assert [r["percentage"] for r in data["choices"]] == percentages


def test_meter_release_today_and_idempotent_replacement(client, db, meter, monkeypatch):
    monkeypatch.setattr(settings, "METER_MIN_VOTES", 1)
    film, users, url, vote = meter
    sign_in(client, db, users[0])
    for _ in range(2):
        data = client.put(vote, json={"choice": "must_watch"}).json()
        assert data["verdict"] == "Must Watch" and data["can_vote"]
    data = client.put(vote, json={"choice": "skip"}).json()
    assert (data["total_votes"], data["my_vote"], data["choices"][2]["percentage"]) == (1, "skip", 100)
    assert count(db, MeterVote) == 1


def test_meter_user_boundaries_and_movie_isolation(client, db, meter):
    film, users, url, vote = meter
    populate(db, film, users, (1, 0, 0))
    other = add_movie(db, "other", title="East")
    db.add(MeterVote(movie_id=other.id, user_id=users[0].id, choice="skip"))
    db.commit()
    sign_in(client, db, users[1])
    assert client.get(url).json()["my_vote"] is None
    assert client.put(vote, json={"choice": "timepass", "user": users[0].id}).json()["total_votes"] == 2
    for _ in range(2):
        assert client.delete(vote).status_code == 204
    assert count(db, MeterVote, MeterVote.user_id == users[0].id) == 2
    assert client.get(url).json()["total_votes"] == 1


def test_meter_unreleased_and_unknown_cannot_be_overridden(client, db, meter):
    film, users, url, vote = meter
    user = users[0]
    for region in ("US", "DE"):
        db.execute(update(User).where(User.id == user.id).values(region=region))
        db.commit()
        sign_in(client, db, user)
        data = client.get(url, params={"region": "IN"}).json()
        assert data["region"] == region and not data["released"] and not data["can_vote"]
        result = client.put(vote + "?region=IN", json={"choice": "skip", "region": "IN"})
        assert result.json() == {"detail": "Voting requires a confirmed release in your country."}
    assert count(db, MeterVote) == 0


def test_meter_change_of_region_allows_withdrawal_only(client, db, meter):
    film, users, url, vote = meter
    populate(db, film, users, (1, 0, 0))
    db.execute(update(User).where(User.id == users[0].id).values(region="US"))
    db.commit()
    sign_in(client, db, users[0])
    assert client.put(vote, json={"choice": "skip"}).status_code == 403
    assert db.scalar(select(MeterVote.choice)) == "must_watch"
    assert client.delete(vote).status_code == 204
    assert count(db, MeterVote) == 0


def test_meter_invalid_options_and_movies(client, db, meter):
    film, users, url, vote = meter
    sign_in(client, db, users[0])
    for payload in ({}, {"choice": "mixed"}, {"choice": "watch"}, {"choice": None}):
        assert client.put(vote, json=payload).status_code == 400
    assert client.get(url + "?region=ZZ").status_code == 400
    assert client.get("/api/v1/movies/9999999/meter/").status_code == 404
    assert client.get("/api/v1/movies/abc/meter/").status_code == 404
    assert count(db, MeterVote) == 0


def test_meter_postponed_release_and_provider_failure(client, db, meter, monkeypatch):
    monkeypatch.setattr(settings, "MOVIE_PROVIDER", "tmdb")
    monkeypatch.setattr(settings, "TMDB_READ_ACCESS_TOKEN", "test")
    film, users, url, vote = meter
    db.execute(update(Movie).where(Movie.id == film.id).values(provider="tmdb", external_id="42"))
    db.commit()
    sign_in(client, db, users[0])
    with patch.object(Client, "get") as get:
        get.return_value = {"id": 42, "release_dates": {"results": [
            {"iso_3166_1": "IN", "release_dates": [
                {"type": 1, "release_date": today().isoformat()},
                {"type": 3, "release_date": (today() + timedelta(days=7)).isoformat()},
            ]},
        ]}}
        assert client.put(vote, json={"choice": "skip"}).status_code == 403
        get.side_effect = ProviderUnavailable()
        assert client.put(vote, json={"choice": "skip"}).status_code == 503
    assert count(db, MeterVote) == 0


def test_demo_meter_examples_are_repeatable_and_released(db):
    cli.seed_demo(out=lambda *_: None)
    for _ in range(2):
        cli.seed_meter(out=lambda *_: None)
    assert count(db, MeterVote) == 42
    for vote, user in db.execute(select(MeterVote, User).join(User, User.id == MeterVote.user_id)):
        assert not user.is_active and not user.has_usable_password()
        assert db.scalar(select(func.count()).select_from(MovieRelease).where(
            MovieRelease.movie_id == vote.movie_id, MovieRelease.country == user.region,
            MovieRelease.release_date <= today())) == 1
