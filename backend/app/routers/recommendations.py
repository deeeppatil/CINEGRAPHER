from fastapi import APIRouter, Body, Depends, Request
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import member, never_cache, viewer
from ..providers import get_provider
from ..recommendations.engine import WEIGHTS, ContentRecommender
from ..recommendations.moods import ERAS, PROFILES, mood_picks
from ..recommendations.services import favourites, recommend, save_favourites
from ..validation import Form, positive_int, short_text

router = APIRouter(tags=["recommendations"])
engine = ContentRecommender()


@router.get("/me/favourites/", tags=["profile"], dependencies=[Depends(never_cache)])
def get_favourites(user=Depends(member), db: Session = Depends(get_db)):
    return favourites(db, user, get_provider(db))


@router.put("/me/favourites/", tags=["profile"], dependencies=[Depends(never_cache)])
def put_favourites(payload=Body(None), user=Depends(member), db: Session = Depends(get_db)):
    """Replace your favourite films and genres for the active catalogue."""
    form = Form(payload)
    form.items("movie_ids", positive_int, max_length=30)
    form.items("genre_ids", short_text(128), max_length=50)
    data = form.check()
    provider = get_provider(db)
    save_favourites(db, user, provider, **data)
    return favourites(db, user, provider)


@router.get("/recommendations/next/", dependencies=[Depends(never_cache)])
def next_watch(request: Request, user=Depends(member), db: Session = Depends(get_db)):
    """Rank unseen films using a selected film or your recent positive viewing history."""
    form = Form(request.query_params, query=True)
    form.integer("movie_id", min_value=1, required=False)
    form.choice("focus", list(WEIGHTS), default="balanced", required=False)
    form.integer("page", min_value=1, max_value=500, default=1, required=False)
    values = form.check()
    return recommend(db, user, get_provider(db), engine, values.get("movie_id"), values["focus"], values["page"])


@router.get("/recommendations/mood/", dependencies=[Depends(never_cache)])
def mood(request: Request, user=Depends(viewer), db: Session = Depends(get_db)):
    """Find films to match or change a mood. Signed-in viewers skip watched films."""
    form = Form(request.query_params, query=True)
    form.region("region", required=False)
    form.integer("page", min_value=1, max_value=500, default=1, required=False)
    form.choice("mood", list(PROFILES))
    form.choice("mode", ["match", "change"], default="match", required=False)
    form.char("language", required=False, pattern=r"^[a-z]{2}$")
    form.integer("max_minutes", min_value=1, max_value=1440, required=False)
    form.choice("era", list(ERAS), required=False)
    values = form.check()
    values.setdefault("region", user.region if user else "IN")
    return mood_picks(db, user, get_provider(db), **values)
