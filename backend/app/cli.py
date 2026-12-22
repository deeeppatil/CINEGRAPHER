"""Management commands (replacing `python manage.py ...`).

    python -m app.cli migrate            create any missing tables (existing data is untouched)
    python -m app.cli expire_catalogue   strip provider metadata older than a day
    python -m app.cli expire_sessions    remove expired login sessions
    python -m app.cli seed_demo          create or refresh the nine fictional films
    python -m app.cli seed_meter         add sample meter votes to the fictional films
    python -m app.cli createsuperuser    create a staff superuser for /admin/
    python -m app.cli check              load the app and validate settings and moods.json
"""
import argparse
import getpass
import os
import sys
from datetime import timedelta

from sqlalchemy import delete, func, insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from .config import settings
from .countries import COUNTRIES
from .db import Base, SessionLocal, engine, now, today
from .models import (
    VOTE_CHOICES, Credit, Genre, Keyword, LoginSession, MeterVote, Movie, MovieRelease, Person, User,
    movie_genres, movie_keywords,
)
from .security import make_password, validate_password


class CommandError(Exception):
    pass


def migrate():
    Base.metadata.create_all(engine)
    print("Database tables are ready.")


def expire_catalogue():
    from .providers import expire_catalogues
    with SessionLocal() as db:
        expire_catalogues(db)


def expire_sessions():
    with SessionLocal() as db:
        db.execute(delete(LoginSession).where(LoginSession.expires_at <= now()))
        db.commit()


# Keys remain stable if a user saves a demo film. Artwork uses the order below.
FILMS = [
    ("signal", "A Signal in the Rain", "en", 116, "Mystery|Thriller", "radio",
     "During a monsoon blackout, a late-night radio host picks up a broadcast from tomorrow. "
     "The next name on the missing persons list is her own.", 7, -3),
    ("last-ferry", "The Last Ferry", "hi", 104, "Drama|Music", "homecoming",
     "A musician returns to her island on the final ferry of the season. On deck, she hears "
     "a stranger playing an unfinished song she left behind years ago.", -30, -10),
    ("june", "Borrowed June", "ta", 92, "Comedy|Adventure", "road trip",
     "Two friends borrow a bus for a wedding and lose the map. Every wrong turn adds "
     "another passenger to their improbable procession.", 28, 42),
    ("orbit", "Orbit Zero", "en", 135, "Science Fiction|Adventure", "isolation",
     "A stranded astronaut has one orbit left to repair her ship. Then a voice on the radio "
     "offers a shortcut through the storm.", -4, -8),
    ("night", "Night Run", "ja", 108, "Action|Thriller", "chase",
     "A courier races through Tokyo with a single roll of film, a broken watch and a city "
     "full of people who want to stop him.", -13, 8),
    ("petals", "Petals", "hi", 122, "Romance|Drama", "homecoming",
     "Two childhood friends meet again at a flower market on the last day of spring. "
     "One is about to leave the city for good.", -1, -15),
    ("hollow", "The Hollow", "en", 98, "Horror|Mystery", "isolation",
     "A surveyor finds a cabin in the woods that appears on no map. Inside, someone "
     "has set a place for her at the table.", 16, 30),
    ("tide", "High Tide", "pt", 89, "Adventure|Drama", "ocean",
     "After a long absence, a competitive surfer returns to the coast to face the wave "
     "that ended his career.", -22, -11),
    ("hours", "After Hours", "fr", 111, "Music|Drama", "jazz",
     "A trumpet player spends one final night in a Paris jazz club, searching for "
     "the friend who taught him to improvise.", 3, -12),
]
CAST = [
    ("Mira Shah", "Anya"), ("Dev Rao", "Jay"), ("Nina Bell", "Eva"),
    ("Ren Ito", "Haruto"), ("Sara Iyer", "Leela"), ("Leo Cruz", "Alex"),
]


def _upsert(db, model, constraint, keys, values):
    stmt = pg_insert(model).values(**keys, **values, refreshed_at=now())
    stmt = stmt.on_conflict_do_update(constraint=constraint, set_={**values, "refreshed_at": now()})
    return db.scalar(stmt.returning(model.id))


def _named(db, model, name):
    return _upsert(db, model, f"{model.__name__.lower()}_provider_identity",
                   {"provider": "demo", "external_id": name.lower().replace(" ", "-")}, {"name": name})


def seed_demo(out=print):
    day = today()
    with SessionLocal() as db:
        for i, film in enumerate(FILMS):
            key, title, language, minutes, genres, keyword, synopsis, india, usa = film
            movie_id = _upsert(db, Movie, "movie_provider_identity", {"provider": "demo", "external_id": key}, {
                "title": title, "language": language, "runtime_minutes": minutes, "synopsis": synopsis,
                "poster_path": f"demo:{i}", "backdrop_path": f"demo:{key}" if i in (0, 1, 3) else "",
            })
            for table, model, names, column in ((movie_genres, Genre, genres.split("|"), "genre_id"),
                                                (movie_keywords, Keyword, [keyword], "keyword_id")):
                db.execute(delete(table).where(table.c.movie_id == movie_id))
                db.execute(insert(table), [{"movie_id": movie_id, column: _named(db, model, n)} for n in names])
            db.execute(delete(Credit).where(Credit.movie_id == movie_id))
            director = ("Riya Vale", "Theo Park", "Elena Dias")[i % 3]
            db.add(Credit(movie_id=movie_id, person_id=_named(db, Person, director), job="Director", character=""))
            for order in range(3):
                actor, role = CAST[(i + order) % len(CAST)]
                db.add(Credit(movie_id=movie_id, person_id=_named(db, Person, actor), job="Actor",
                              character=role, billing_order=order))
            for country, offset in (("IN", india), ("US", usa)):
                stmt = pg_insert(MovieRelease).values(movie_id=movie_id, country=country,
                                                      release_date=day + timedelta(days=offset))
                db.execute(stmt.on_conflict_do_update(constraint="unique_country_release",
                                                      set_={"release_date": stmt.excluded.release_date}))
        db.commit()
    out(f"Prepared {len(FILMS)} demo movies.")


# Film key, voter country, votes in Must Watch / Timepass / Skip order.
EXAMPLES = (
    ("signal", "US", (5, 2, 1)),
    ("last-ferry", "US", (3, 3, 0)),
    ("orbit", "US", (7, 2, 1)),
    ("petals", "US", (2, 1, 1)),
    ("tide", "US", (1, 2, 4)),
    ("night", "IN", (2, 4, 1)),
)


def seed_meter(out=print):
    from .community.meter import is_released
    from .providers.demo import DemoProvider

    with SessionLocal() as db:
        provider = DemoProvider(db)
        movies = {m.external_id: m for m in provider.catalogue()}
        if not movies:
            raise CommandError("Run seed_demo first.")
        created = 0
        for key, region, counts in EXAMPLES:
            movie = movies.get(key)
            if not movie or not is_released(provider.release_date(movie, region)):
                continue
            choices = [choice for choice, count in zip(VOTE_CHOICES, counts) for _ in range(count)]
            for index, choice in enumerate(choices, start=1):
                name = f"demo_meter_{region.lower()}_{index}"
                email = name + "@example.invalid"
                user = db.scalar(select(User).where(User.username == name))
                if user is None:
                    user = User(username=name, email=email, region=region, is_active=False,
                                password=make_password(None))
                    db.add(user)
                    db.flush()
                elif (user.is_active or user.has_usable_password() or user.email != email
                      or user.region != region or user.is_staff or user.is_superuser):
                    raise CommandError(f"Demo account name {name} is in use.")
                result = db.execute(pg_insert(MeterVote).values(user_id=user.id, movie_id=movie.id, choice=choice,
                                                                updated_at=now()).on_conflict_do_nothing())
                created += result.rowcount
        db.commit()
    out(f"Added {created} demo votes.")


def createsuperuser(username=None, email=None, region=None, password=None):
    username = username or input("Username: ").strip()
    email = (email or input("Email address: ").strip()).lower()
    region = (region or input("Country code (e.g. IN): ").strip()).upper()
    if region not in COUNTRIES:
        raise CommandError("Enter a valid two-letter country code.")
    password = password or os.getenv("ADMIN_PASSWORD") or getpass.getpass()
    problems = validate_password(password, {"username": username, "email": email})
    if problems:
        raise CommandError(" ".join(problems))
    with SessionLocal() as db:
        taken = db.scalar(select(User.id).where((User.username == username) | (func.lower(User.email) == email)))
        if taken:
            raise CommandError("That username or email is already registered.")
        db.add(User(username=username, email=email, region=region, password=make_password(password),
                    is_staff=True, is_superuser=True))
        db.commit()
    print(f"Superuser {username} created.")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("migrate", "expire_catalogue", "expire_sessions", "seed_demo", "seed_meter", "check"):
        sub.add_parser(name)
    su = sub.add_parser("createsuperuser")
    for flag in ("--username", "--email", "--region"):
        su.add_argument(flag)
    args = parser.parse_args(argv)
    try:
        if args.command == "createsuperuser":
            createsuperuser(args.username, args.email, args.region)
        elif args.command == "check":
            # Importing the app validates moods.json, and the production settings when APP_ENV=production.
            from . import main as _  # noqa: F401
            print("Production settings are valid." if settings.PRODUCTION else "Configuration is valid.")
        else:
            globals()[args.command]()
    except CommandError as exc:
        sys.exit(f"Error: {exc}")


if __name__ == "__main__":
    main()
