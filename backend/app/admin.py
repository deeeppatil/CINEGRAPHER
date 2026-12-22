"""Moderation admin at /admin/ (SQLAdmin), replacing the Django admin.

Staff accounts (is_staff) sign in with their username and password. Moderation
actions follow the old Django permissions: superusers may do everything; other
staff need the "change review" and/or "change review report" permissions that
were granted in the Django admin (read from the existing auth tables).
"""
from fastapi import Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from sqladmin import Admin, ModelView, action
from sqladmin.authentication import AuthenticationBackend
from sqlalchemy import select, text, update
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from .config import settings
from .db import SessionLocal, engine, now
from .models import Review, ReviewReport, User
from .security import check_password, dummy_check

SESSION_KEY = "admin_user_id"
PERMISSIONS_SQL = text("""
    SELECT p.codename FROM auth_permission p
    JOIN django_content_type c ON c.id = p.content_type_id
    WHERE c.app_label = 'community' AND (
        p.id IN (SELECT permission_id FROM accounts_user_user_permissions WHERE user_id = :uid)
        OR p.id IN (SELECT gp.permission_id FROM auth_group_permissions gp
                    JOIN accounts_user_groups ug ON ug.group_id = gp.group_id WHERE ug.user_id = :uid))
""")


def staff_user(user_id) -> User | None:
    if not user_id:
        return None
    with SessionLocal() as db:
        user = db.get(User, user_id)
        return user if user and user.is_active and user.is_staff else None


def permissions(user: User) -> set[str]:
    if user.is_superuser:
        return {"change_review", "change_reviewreport"}
    try:
        with SessionLocal() as db:
            return set(db.scalars(PERMISSIONS_SQL, {"uid": user.id}))
    except SQLAlchemyError:
        return set()


class StaffAuth(AuthenticationBackend):
    async def login(self, request: Request) -> bool:
        form = await request.form()
        username, password = str(form.get("username", "")), str(form.get("password", ""))

        def verify():
            with SessionLocal() as db:
                user = db.scalar(select(User).where(User.username == username))
            if user is None:
                dummy_check()
                return None
            ok = check_password(password, user.password) and user.is_active and user.is_staff
            return user.id if ok else None

        user_id = await run_in_threadpool(verify)
        if user_id is None:
            return False
        request.session[SESSION_KEY] = user_id
        return True

    async def logout(self, request: Request) -> bool:
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> bool:
        return await run_in_threadpool(staff_user, request.session.get(SESSION_KEY)) is not None


async def moderator(request: Request, *needed: str):
    user = await run_in_threadpool(staff_user, request.session.get(SESSION_KEY))
    if user is None:
        return False
    granted = await run_in_threadpool(permissions, user)
    return all(name in granted for name in needed)


def selected(request: Request) -> list[int]:
    return [int(pk) for pk in request.query_params.get("pks", "").split(",") if pk.isdigit()]


def bulk(model, ids, **values):
    with SessionLocal() as db:
        db.execute(update(model).where(model.id.in_(ids)).values(**values))
        db.commit()


DENIED = PlainTextResponse("You do not have permission to perform this action.", status_code=403)


class UserAdmin(ModelView, model=User):
    name, name_plural, icon = "User", "Users", "fa-solid fa-user"
    column_list = [User.id, User.username, User.email, User.region, User.is_staff, User.is_active, User.date_joined]
    column_searchable_list = [User.username, User.email]
    column_sortable_list = [User.id, User.username, User.date_joined]
    column_details_exclude_list = [User.password]
    form_columns = [User.username, User.email, User.first_name, User.last_name, User.region,
                    User.is_active, User.is_staff, User.is_superuser]
    can_create = False
    can_delete = False

    def is_accessible(self, request: Request) -> bool:
        user = staff_user(request.session.get(SESSION_KEY))
        return bool(user and user.is_superuser)

    is_visible = is_accessible


class ReviewAdmin(ModelView, model=Review):
    name, name_plural, icon = "Review", "Reviews", "fa-solid fa-comment"
    column_list = [Review.id, Review.movie, Review.user, Review.status, Review.spoiler, Review.updated_at]
    column_searchable_list = [Review.text]
    column_sortable_list = [Review.id, Review.status, Review.updated_at]
    column_default_sort = [(Review.updated_at, True)]
    form_columns = [Review.status]
    can_create = False
    can_delete = False

    async def on_model_change(self, data, model, is_created, request):
        model.updated_at = now()

    async def _set_status(self, request, status):
        if not await moderator(request, "change_review"):
            return DENIED
        await run_in_threadpool(bulk, Review, selected(request), status=status)
        return RedirectResponse(request.url_for("admin:list", identity=self.identity), status_code=302)

    @action(name="hide", label="Hide selected reviews", add_in_detail=True, add_in_list=True)
    async def hide(self, request: Request):
        return await self._set_status(request, Review.HIDDEN)

    @action(name="restore", label="Restore selected reviews", add_in_detail=True, add_in_list=True)
    async def restore(self, request: Request):
        return await self._set_status(request, Review.VISIBLE)


def hide_and_resolve(report_ids):
    with SessionLocal() as db:
        reviews = select(ReviewReport.review_id).where(ReviewReport.id.in_(report_ids))
        db.execute(update(Review).where(Review.id.in_(reviews)).values(status=Review.HIDDEN))
        db.execute(update(ReviewReport).where(ReviewReport.id.in_(report_ids)).values(status=ReviewReport.RESOLVED))
        db.commit()


class ReportAdmin(ModelView, model=ReviewReport):
    name, name_plural, icon = "Review report", "Review reports", "fa-solid fa-flag"
    column_list = [ReviewReport.id, ReviewReport.user, ReviewReport.review, ReviewReport.reason,
                   ReviewReport.status, ReviewReport.created_at]
    column_sortable_list = [ReviewReport.id, ReviewReport.status, ReviewReport.created_at]
    column_default_sort = [(ReviewReport.created_at, True)]
    column_formatters_detail = {"review": lambda m, a: m.review.text if m.review else ""}
    form_columns = [ReviewReport.status]
    can_create = False
    can_delete = False

    async def on_model_change(self, data, model, is_created, request):
        model.updated_at = now()

    @action(name="hide_and_resolve", label="Hide reviews and resolve reports", add_in_detail=True, add_in_list=True)
    async def hide_and_resolve(self, request: Request):
        if not await moderator(request, "change_review", "change_reviewreport"):
            return DENIED
        await run_in_threadpool(hide_and_resolve, selected(request))
        return RedirectResponse(request.url_for("admin:list", identity=self.identity), status_code=302)

    @action(name="dismiss", label="Dismiss selected reports", add_in_detail=True, add_in_list=True)
    async def dismiss(self, request: Request):
        if not await moderator(request, "change_reviewreport"):
            return DENIED
        await run_in_threadpool(bulk, ReviewReport, selected(request), status=ReviewReport.DISMISSED)
        return RedirectResponse(request.url_for("admin:list", identity=self.identity), status_code=302)


def mount_admin(app):
    admin = Admin(app, engine, base_url="/admin", title="Cinegrapher admin",
                  authentication_backend=StaffAuth(secret_key=settings.SECRET_KEY))
    for view in (ReviewAdmin, ReportAdmin, UserAdmin):
        admin.add_view(view)
    return admin
