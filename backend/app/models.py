"""SQLAlchemy models mapped onto the tables the Django version created.

Table, column and constraint names match the existing PostgreSQL schema, so the
data stays where it is. Timestamps Django filled automatically (auto_now and
auto_now_add) are set explicitly by the code that changes a row, which keeps
Django's semantics: bulk status changes never touch updated_at.
"""
from datetime import date, datetime

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Identity, Index,
    SmallInteger, String, Table, Text, UniqueConstraint, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .countries import CODES
from .db import Base, now

_codes = ", ".join(f"'{code}'" for code in CODES)


def pk():
    return mapped_column(BigInteger, Identity(), primary_key=True)


def fk(target, **kwargs):
    return mapped_column(BigInteger, ForeignKey(target, ondelete="CASCADE"), index=True, **kwargs)


def through(name, left, right, left_col, right_col):
    return Table(
        name, Base.metadata,
        Column("id", BigInteger, Identity(), primary_key=True),
        Column(left_col, BigInteger, ForeignKey(left, ondelete="CASCADE"), nullable=False, index=True),
        Column(right_col, BigInteger, ForeignKey(right, ondelete="CASCADE"), nullable=False, index=True),
        UniqueConstraint(left_col, right_col, name=f"{name}_{left_col}_{right_col}_uniq"),
    )


# --- Catalogue -----------------------------------------------------------------------------

movie_genres = through("movies_movie_genres", "movies_movie.id", "movies_genre.id", "movie_id", "genre_id")
movie_keywords = through("movies_movie_keywords", "movies_movie.id", "movies_keyword.id", "movie_id", "keyword_id")


class _Record:
    provider: Mapped[str] = mapped_column(String(32))
    external_id: Mapped[str] = mapped_column(String(128))
    refreshed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Genre(_Record, Base):
    __tablename__ = "movies_genre"
    __table_args__ = (UniqueConstraint("provider", "external_id", name="genre_provider_identity"),)
    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(255), index=True)

    def __str__(self):
        return self.name


class Keyword(_Record, Base):
    __tablename__ = "movies_keyword"
    __table_args__ = (UniqueConstraint("provider", "external_id", name="keyword_provider_identity"),)
    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(255), index=True)

    def __str__(self):
        return self.name


class Person(_Record, Base):
    __tablename__ = "movies_person"
    __table_args__ = (UniqueConstraint("provider", "external_id", name="person_provider_identity"),)
    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(255), index=True)
    profile_path: Mapped[str] = mapped_column(String(500), default="")

    def __str__(self):
        return self.name


class Movie(_Record, Base):
    __tablename__ = "movies_movie"
    __table_args__ = (
        UniqueConstraint("provider", "external_id", name="movie_provider_identity"),
        CheckConstraint("runtime_minutes > 0", name="positive_movie_runtime"),
    )
    id: Mapped[int] = pk()
    title: Mapped[str] = mapped_column(String(500), index=True)
    synopsis: Mapped[str] = mapped_column(Text, default="")
    language: Mapped[str] = mapped_column(String(12), index=True, default="")
    runtime_minutes: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    poster_path: Mapped[str] = mapped_column(String(500), default="")
    backdrop_path: Mapped[str] = mapped_column(String(500), default="")

    genres: Mapped[list[Genre]] = relationship(secondary=movie_genres, order_by=Genre.id)
    keywords: Mapped[list[Keyword]] = relationship(secondary=movie_keywords, order_by=Keyword.id)
    releases: Mapped[list["MovieRelease"]] = relationship(
        back_populates="movie", cascade="all, delete-orphan", passive_deletes=True)
    credits: Mapped[list["Credit"]] = relationship(
        back_populates="movie", cascade="all, delete-orphan", passive_deletes=True,
        order_by="(Credit.billing_order.asc().nulls_last(), Credit.id)")
    trailers: Mapped[list["Trailer"]] = relationship(cascade="all, delete-orphan", passive_deletes=True)

    def __str__(self):
        return self.title or f"Movie {self.id}"


class MovieRelease(Base):
    """The first public release in a country. No row means unknown."""
    __tablename__ = "movies_movierelease"
    __table_args__ = (
        UniqueConstraint("movie_id", "country", name="unique_country_release"),
        CheckConstraint(f"country IN ({_codes})", name="release_country_code"),
        Index("movies_movi_country_8a1b2b_idx", "country", "release_date"),
    )
    id: Mapped[int] = pk()
    movie_id: Mapped[int] = fk("movies_movie.id")
    country: Mapped[str] = mapped_column(String(2))
    release_date: Mapped[date] = mapped_column(Date)
    movie: Mapped[Movie] = relationship(back_populates="releases")


class Credit(Base):
    __tablename__ = "movies_credit"
    __table_args__ = (UniqueConstraint("movie_id", "person_id", "job", "character", name="unique_movie_credit"),)
    id: Mapped[int] = pk()
    movie_id: Mapped[int] = fk("movies_movie.id")
    person_id: Mapped[int] = fk("movies_person.id")
    job: Mapped[str] = mapped_column(String(128), index=True)
    character: Mapped[str] = mapped_column(String(500), default="")
    billing_order: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    movie: Mapped[Movie] = relationship(back_populates="credits")
    person: Mapped[Person] = relationship(lazy="joined")


class Trailer(Base):
    __tablename__ = "movies_trailer"
    __table_args__ = (UniqueConstraint("movie_id", "site", "video_key", name="unique_movie_trailer"),)
    id: Mapped[int] = pk()
    movie_id: Mapped[int] = fk("movies_movie.id")
    site: Mapped[str] = mapped_column(String(32))
    video_key: Mapped[str] = mapped_column(String(128))
    title: Mapped[str] = mapped_column(String(500), default="")
    official: Mapped[bool] = mapped_column(Boolean, default=False)


# --- Accounts ------------------------------------------------------------------------------

user_favourite_movies = through(
    "accounts_user_favourite_movies", "accounts_user.id", "movies_movie.id", "user_id", "movie_id")
user_favourite_genres = through(
    "accounts_user_favourite_genres", "accounts_user.id", "movies_genre.id", "user_id", "genre_id")


class User(Base):
    __tablename__ = "accounts_user"
    __table_args__ = (
        Index("user_email_case_insensitive", func.lower(text("email")), unique=True),
        CheckConstraint(f"region IN ({_codes})", name="user_region_code"),
    )
    id: Mapped[int] = pk()
    password: Mapped[str] = mapped_column(String(128))
    last_login: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_superuser: Mapped[bool] = mapped_column(Boolean, default=False)
    username: Mapped[str] = mapped_column(String(150), unique=True)
    first_name: Mapped[str] = mapped_column(String(150), default="")
    last_name: Mapped[str] = mapped_column(String(150), default="")
    is_staff: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    date_joined: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    region: Mapped[str] = mapped_column(String(2))

    favourite_movies: Mapped[list[Movie]] = relationship(secondary=user_favourite_movies, order_by=Movie.id)
    favourite_genres: Mapped[list[Genre]] = relationship(secondary=user_favourite_genres, order_by=Genre.id)

    def __str__(self):
        return self.username

    # Password helpers live in security.py; these keep call sites short.
    def set_password(self, raw):
        from .security import make_password
        self.password = make_password(raw)

    def set_unusable_password(self):
        from .security import make_password
        self.password = make_password(None)

    def check_password(self, raw):
        from .security import check_password
        return check_password(raw, self.password)

    def has_usable_password(self):
        return not self.password.startswith("!")


class LoginSession(Base):
    __tablename__ = "accounts_loginsession"
    id: Mapped[int] = pk()
    user_id: Mapped[int] = fk("accounts_user.id")
    refresh_jti: Mapped[str] = mapped_column(String(32), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


# --- Community -----------------------------------------------------------------------------

class _Activity:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


def _activity_args(name, *extra):
    return (UniqueConstraint("user_id", "movie_id", name=f"unique_user_{name}"), *extra)


class WatchlistEntry(_Activity, Base):
    __tablename__ = "community_watchlistentry"
    __table_args__ = _activity_args("watchlistentry")
    id: Mapped[int] = pk()
    user_id: Mapped[int] = fk("accounts_user.id")
    movie_id: Mapped[int] = fk("movies_movie.id")
    movie: Mapped[Movie] = relationship()


class WatchedEntry(_Activity, Base):
    __tablename__ = "community_watchedentry"
    __table_args__ = _activity_args("watchedentry")
    id: Mapped[int] = pk()
    user_id: Mapped[int] = fk("accounts_user.id")
    movie_id: Mapped[int] = fk("movies_movie.id")
    movie: Mapped[Movie] = relationship()


class Rating(_Activity, Base):
    __tablename__ = "community_rating"
    __table_args__ = _activity_args(
        "rating", CheckConstraint("score >= 1 AND score <= 10", name="rating_1_to_10"))
    id: Mapped[int] = pk()
    user_id: Mapped[int] = fk("accounts_user.id")
    movie_id: Mapped[int] = fk("movies_movie.id")
    score: Mapped[int] = mapped_column(SmallInteger)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    movie: Mapped[Movie] = relationship()


class Review(_Activity, Base):
    __tablename__ = "community_review"
    __table_args__ = _activity_args(
        "review",
        CheckConstraint("NOT (text = '')", name="nonempty_review"),
        CheckConstraint("status IN ('visible', 'hidden')", name="valid_review_status"),
    )
    VISIBLE, HIDDEN = "visible", "hidden"
    id: Mapped[int] = pk()
    user_id: Mapped[int] = fk("accounts_user.id")
    movie_id: Mapped[int] = fk("movies_movie.id")
    text: Mapped[str] = mapped_column(Text)
    spoiler: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(10), default="visible")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    movie: Mapped[Movie] = relationship()
    user: Mapped[User] = relationship()

    def __str__(self):
        return f"Review {self.id}"


VOTE_CHOICES = {"must_watch": "Must Watch", "timepass": "Timepass", "skip": "Skip"}


class MeterVote(_Activity, Base):
    __tablename__ = "community_metervote"
    __table_args__ = _activity_args(
        "metervote", CheckConstraint("choice IN ('must_watch', 'timepass', 'skip')", name="valid_meter_choice"))
    id: Mapped[int] = pk()
    user_id: Mapped[int] = fk("accounts_user.id")
    movie_id: Mapped[int] = fk("movies_movie.id")
    choice: Mapped[str] = mapped_column(String(10))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ReviewLike(Base):
    __tablename__ = "community_reviewlike"
    __table_args__ = (UniqueConstraint("user_id", "review_id", name="unique_user_reviewlike"),)
    id: Mapped[int] = pk()
    user_id: Mapped[int] = fk("accounts_user.id")
    review_id: Mapped[int] = fk("community_review.id")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ReviewReport(Base):
    __tablename__ = "community_reviewreport"
    __table_args__ = (
        UniqueConstraint("user_id", "review_id", name="unique_user_reviewreport"),
        CheckConstraint("NOT (reason = '')", name="nonempty_report_reason"),
        CheckConstraint("status IN ('open', 'resolved', 'dismissed')", name="valid_report_status"),
    )
    OPEN, RESOLVED, DISMISSED = "open", "resolved", "dismissed"
    id: Mapped[int] = pk()
    user_id: Mapped[int] = fk("accounts_user.id")
    review_id: Mapped[int] = fk("community_review.id")
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    user: Mapped[User] = relationship()
    review: Mapped[Review] = relationship()

    def __str__(self):
        return f"Report {self.id}"
