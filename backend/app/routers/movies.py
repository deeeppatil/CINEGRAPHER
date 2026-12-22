from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..countries import COUNTRY_LIST
from ..db import get_db
from ..deps import viewer
from ..models import User
from ..providers import get_provider
from ..providers.base import Query
from ..validation import Form

router = APIRouter(tags=["movies"])


def region_params(request: Request, user: User | None, form: Form):
    form.region("region", required=False)
    if "region" not in form.values:
        form.values["region"] = user.region if user else "IN"


def page_params(form: Form):
    form.integer("page", min_value=1, max_value=500, default=1, required=False)


@router.get("/movies/", operation_id="movies_list")
def movies(request: Request, user=Depends(viewer), db: Session = Depends(get_db)):
    """Search, discover or browse a regional release window."""
    form = Form(request.query_params, query=True)
    region_params(request, user, form)
    page_params(form)
    form.choice("listing", ["discover", "trending", "released", "upcoming"], default="discover", required=False)
    form.char("q", max_length=120, required=False)
    form.char("genre", max_length=80, required=False)
    form.char("actor", max_length=80, required=False)
    form.char("language", required=False, pattern=r"^[a-z]{2}$")
    form.integer("year", min_value=1870, max_value=2200, required=False)
    query = Query(**form.check())
    return get_provider(db).movies(query).data()


@router.get("/movies/{movie_id}/")
def detail(movie_id: int, request: Request, user=Depends(viewer), db: Session = Depends(get_db)):
    """Get credits, a YouTube trailer key and the confirmed local release date."""
    form = Form(request.query_params, query=True)
    region_params(request, user, form)
    return get_provider(db).detail(movie_id, form.check()["region"])


@router.get("/movies/{movie_id}/similar/")
def similar(movie_id: int, request: Request, user=Depends(viewer), db: Session = Depends(get_db)):
    form = Form(request.query_params, query=True)
    region_params(request, user, form)
    page_params(form)
    return get_provider(db).similar(movie_id, Query(**form.check())).data()


@router.get("/people/")
def people(request: Request, user=Depends(viewer), db: Session = Depends(get_db)):
    form = Form(request.query_params, query=True)
    page_params(form)
    form.char("q", max_length=120)
    data = form.check()
    return get_provider(db).people(data["q"], data["page"]).data()


@router.get("/genres/")
def genres(user=Depends(viewer), db: Session = Depends(get_db)):
    return get_provider(db).genres()


@router.get("/languages/")
def languages(user=Depends(viewer), db: Session = Depends(get_db)):
    return get_provider(db).languages()


@router.get("/regions/")
def regions(user=Depends(viewer), db: Session = Depends(get_db)):
    return {
        "demo": get_provider(db).name == "demo",
        "regions": [{"id": code, "name": name} for code, name in COUNTRY_LIST],
    }
