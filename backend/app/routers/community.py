from fastapi import APIRouter, Body, Depends, Request, Response
from sqlalchemy import and_, delete, exists, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..community.meter import is_released, snapshot
from ..db import get_db, now
from ..deps import iso, member, never_cache, paginate, viewer
from ..errors import NotFound, PermissionDenied
from ..models import (
    VOTE_CHOICES, MeterVote, Movie, Rating, Review, ReviewLike, ReviewReport, User, WatchedEntry, WatchlistEntry,
)
from ..providers import get_provider
from ..validation import Form

router = APIRouter(tags=["community"])

LISTS = {"watched": WatchedEntry, "watchlist": WatchlistEntry}
COLLECTIONS = {**LISTS, "ratings": Rating, "reviews": Review}


def movie_for(db: Session, movie_id: int) -> Movie:
    movie = db.scalar(select(Movie).where(Movie.id == movie_id, Movie.provider == get_provider(db).name))
    if movie is None:
        raise NotFound("No Movie matches the given query.")
    return movie


def own_review(review: Review | None):
    if review is None:
        return None
    return {"text": review.text, "spoiler": review.spoiler, "id": review.id,
            "status": review.status, "updated_at": iso(review.updated_at)}


def get_or_create(db: Session, model, **values):
    db.execute(pg_insert(model).values(**values).on_conflict_do_nothing())
    db.commit()


def update_or_create(db: Session, model, keys: dict, fields: dict):
    """Django's update_or_create: insert, or update the given fields (and updated_at)."""
    stmt = pg_insert(model).values(**keys, **fields, updated_at=now())
    stmt = stmt.on_conflict_do_update(index_elements=list(keys), set_={**fields, "updated_at": now()})
    db.execute(stmt)
    db.commit()
    return db.scalar(select(model).where(*(getattr(model, k) == v for k, v in keys.items()))
                     .execution_options(populate_existing=True))


# --- Movie community summary and the signed-in viewer's own activity ------------------------

@router.get("/movies/{movie_id}/community/", dependencies=[Depends(never_cache)])
def community(movie_id: int, user=Depends(viewer), db: Session = Depends(get_db)):
    movie = movie_for(db, movie_id)
    average, count = db.execute(select(func.avg(Rating.score), func.count(Rating.id))
                                .where(Rating.movie_id == movie.id)).one()
    own = {"rating": None, "review": None, "watchlist": False, "watched": False}
    if user is not None:
        mine = {"user_id": user.id, "movie_id": movie.id}

        def find(model, column=None):
            return db.scalar(select(column if column is not None else model).filter_by(**mine))

        own.update(
            rating=find(Rating, Rating.score),
            review=own_review(find(Review)),
            watchlist=find(WatchlistEntry, WatchlistEntry.id) is not None,
            watched=find(WatchedEntry, WatchedEntry.id) is not None,
        )
    return {"average": float(average) if average is not None else None, "count": count, **own}


@router.get("/me/{collection}/", operation_id="profile_collection_list", tags=["profile"],
            dependencies=[Depends(never_cache)])
def collection(collection: str, request: Request, user=Depends(member), db: Session = Depends(get_db)):
    """Paginated watchlist, watched, ratings or reviews for the current user."""
    model = COLLECTIONS.get(collection)
    if model is None:
        raise NotFound()
    provider = get_provider(db)
    scope = (select(model).join(Movie, Movie.id == model.movie_id)
             .where(model.user_id == user.id, Movie.provider == provider.name))
    total = db.scalar(select(func.count()).select_from(scope.subquery()))
    rows, links = paginate(request, total=total, fetch=lambda offset, limit: list(db.scalars(
        scope.order_by(model.created_at.desc(), model.id.desc()).offset(offset).limit(limit))))
    films = provider.saved_movies([row.movie for row in rows])
    return {**links, "results": [{
        "movie": films[row.movie_id], "score": getattr(row, "score", None),
        "review": own_review(row) if model is Review else None, "created_at": iso(row.created_at),
    } for row in rows]}


@router.put("/me/{collection}/{movie_id}/", status_code=204, tags=["profile"])
def add_to_list(collection: str, movie_id: int, user=Depends(member), db: Session = Depends(get_db)):
    """Add a film to watchlist or watched. These lists are independent."""
    if collection not in LISTS:
        raise NotFound()
    get_or_create(db, LISTS[collection], user_id=user.id, movie_id=movie_for(db, movie_id).id)
    return Response(status_code=204)


@router.delete("/me/{collection}/{movie_id}/", status_code=204, tags=["profile"])
def remove_from_list(collection: str, movie_id: int, user=Depends(member), db: Session = Depends(get_db)):
    model = LISTS.get(collection)
    if model is None:
        raise NotFound()
    db.execute(delete(model).where(model.user_id == user.id, model.movie_id == movie_for(db, movie_id).id))
    db.commit()
    return Response(status_code=204)


def _own(db, model, user, movie_id):
    movie = movie_for(db, movie_id)
    entry = db.scalar(select(model).where(model.user_id == user.id, model.movie_id == movie.id))
    if entry is None:
        raise NotFound("No %s matches the given query." % model.__name__)
    return entry


@router.get("/movies/{movie_id}/rating/", dependencies=[Depends(never_cache)])
def get_rating(movie_id: int, user=Depends(member), db: Session = Depends(get_db)):
    return {"score": _own(db, Rating, user, movie_id).score}


@router.put("/movies/{movie_id}/rating/", dependencies=[Depends(never_cache)])
def put_rating(movie_id: int, payload=Body(None), user=Depends(member), db: Session = Depends(get_db)):
    form = Form(payload)
    form.integer("score", min_value=1, max_value=10)
    fields = form.check()
    movie = movie_for(db, movie_id)
    rating = update_or_create(db, Rating, {"user_id": user.id, "movie_id": movie.id}, fields)
    return {"score": rating.score}


@router.delete("/movies/{movie_id}/rating/", status_code=204, dependencies=[Depends(never_cache)])
def delete_rating(movie_id: int, response: Response, user=Depends(member), db: Session = Depends(get_db)):
    db.execute(delete(Rating).where(Rating.user_id == user.id, Rating.movie_id == movie_for(db, movie_id).id))
    db.commit()
    response.status_code = 204


@router.get("/movies/{movie_id}/review/", dependencies=[Depends(never_cache)])
def get_review(movie_id: int, user=Depends(member), db: Session = Depends(get_db)):
    return own_review(_own(db, Review, user, movie_id))


@router.put("/movies/{movie_id}/review/", dependencies=[Depends(never_cache)])
def put_review(movie_id: int, payload=Body(None), user=Depends(member), db: Session = Depends(get_db)):
    form = Form(payload)
    form.char("text", max_length=5000)
    form.boolean("spoiler", default=False)
    fields = form.check()
    movie = movie_for(db, movie_id)
    # Editing never changes moderation status.
    return own_review(update_or_create(db, Review, {"user_id": user.id, "movie_id": movie.id}, fields))


def delete_reviews(db: Session, *conditions):
    """Delete reviews with their likes and reports (Django's cascade)."""
    ids = select(Review.id).where(*conditions)
    db.execute(delete(ReviewLike).where(ReviewLike.review_id.in_(ids)))
    db.execute(delete(ReviewReport).where(ReviewReport.review_id.in_(ids)))
    db.execute(delete(Review).where(*conditions))


@router.delete("/movies/{movie_id}/review/", status_code=204, dependencies=[Depends(never_cache)])
def delete_review(movie_id: int, response: Response, user=Depends(member), db: Session = Depends(get_db)):
    delete_reviews(db, Review.user_id == user.id, Review.movie_id == movie_for(db, movie_id).id)
    db.commit()
    response.status_code = 204


# --- Public review feed, likes and reports -------------------------------------------------

def visible_review(db: Session, review_id: int) -> Review:
    review = db.scalar(select(Review).join(Movie, Movie.id == Review.movie_id).where(
        Review.id == review_id, Review.status == Review.VISIBLE, Movie.provider == get_provider(db).name))
    if review is None:
        raise NotFound("No Review matches the given query.")
    return review


@router.get("/movies/{movie_id}/reviews/", operation_id="movie_reviews_list", dependencies=[Depends(never_cache)])
def reviews(movie_id: int, request: Request, user=Depends(viewer), db: Session = Depends(get_db)):
    movie = movie_for(db, movie_id)
    uid = user.id if user else None
    likes = select(func.count(ReviewLike.id)).where(ReviewLike.review_id == Review.id).scalar_subquery()
    liked = exists().where(ReviewLike.review_id == Review.id, ReviewLike.user_id == uid)
    reported = exists().where(ReviewReport.review_id == Review.id, ReviewReport.user_id == uid)
    scope = and_(Review.movie_id == movie.id, Review.status == Review.VISIBLE)
    total = db.scalar(select(func.count(Review.id)).where(scope))
    rows, links = paginate(request, total=total, fetch=lambda offset, limit: db.execute(
        select(Review, User.username, likes, liked, reported).join(User, User.id == Review.user_id)
        .where(scope).order_by(Review.created_at.desc(), Review.id.desc()).offset(offset).limit(limit)).all())
    return {**links, "results": [{
        **own_review(review), "author": author, "mine": review.user_id == uid,
        "like_count": like_count, "liked": bool(is_liked), "reported": bool(is_reported),
    } for review, author, like_count, is_liked, is_reported in rows]}


@router.put("/reviews/{review_id}/like/", status_code=204)
def like(review_id: int, user=Depends(member), db: Session = Depends(get_db)):
    review = visible_review(db, review_id)
    get_or_create(db, ReviewLike, user_id=user.id, review_id=review.id)
    return Response(status_code=204)


@router.delete("/reviews/{review_id}/like/", status_code=204)
def unlike(review_id: int, user=Depends(member), db: Session = Depends(get_db)):
    db.execute(delete(ReviewLike).where(ReviewLike.user_id == user.id, ReviewLike.review_id == review_id))
    db.commit()
    return Response(status_code=204)


@router.post("/reviews/{review_id}/report/", status_code=204)
def report(review_id: int, payload=Body(None), user=Depends(member), db: Session = Depends(get_db)):
    form = Form(payload)
    form.char("reason", max_length=1000)
    fields = form.check()
    review = visible_review(db, review_id)
    get_or_create(db, ReviewReport, user_id=user.id, review_id=review.id, **fields)
    return Response(status_code=204)


# --- Watch-Worthy Meter --------------------------------------------------------------------

def local_release(db: Session, movie_id, region):
    provider = get_provider(db)
    movie = db.scalar(select(Movie).where(Movie.id == movie_id, Movie.provider == provider.name))
    if movie is None:
        raise NotFound("No Movie matches the given query.")
    return movie, provider.release_date(movie, region)


@router.get("/movies/{movie_id}/meter/", tags=["meter"], dependencies=[Depends(never_cache)])
def meter(movie_id: int, request: Request, user=Depends(viewer), db: Session = Depends(get_db)):
    """Global vote shares and verdict. Only guests use the region query parameter."""
    form = Form(request.query_params, query=True)
    form.region("region", required=False)
    params = form.check()
    region = user.region if user else params.get("region", "IN")
    movie, day = local_release(db, movie_id, region)
    return snapshot(db, movie, user, region, day)


@router.put("/movies/{movie_id}/vote/", tags=["meter"], dependencies=[Depends(never_cache)])
def vote(movie_id: int, payload=Body(None), user=Depends(member), db: Session = Depends(get_db)):
    """Cast or replace your vote after release in your account's country."""
    form = Form(payload)
    form.choice("choice", VOTE_CHOICES)
    data = form.check()
    region = user.region
    movie, day = local_release(db, movie_id, region)
    if not is_released(day):
        raise PermissionDenied("Voting requires a confirmed release in your country.")
    update_or_create(db, MeterVote, {"movie_id": movie.id, "user_id": user.id}, data)
    return snapshot(db, movie, user, region, day)


@router.delete("/movies/{movie_id}/vote/", status_code=204, tags=["meter"], dependencies=[Depends(never_cache)])
def withdraw(movie_id: int, response: Response, user=Depends(member), db: Session = Depends(get_db)):
    """Withdraw your own vote, even if your release region has changed."""
    movie = movie_for(db, movie_id)
    db.execute(delete(MeterVote).where(MeterVote.movie_id == movie.id, MeterVote.user_id == user.id))
    db.commit()
    response.status_code = 204
