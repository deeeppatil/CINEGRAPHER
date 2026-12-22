from django.contrib import admin
from django.db import transaction

from .models import Review, ReviewReport


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("movie", "user", "status", "spoiler", "updated_at")
    list_filter = ("status", "spoiler")
    list_select_related = ("movie", "user")
    search_fields = ("movie__title", "user__username", "text")
    readonly_fields = ("movie", "user", "text", "spoiler", "created_at", "updated_at")
    actions = ("hide", "restore")

    def has_add_permission(self, request):
        return False

    @admin.action(description="Hide selected reviews", permissions=["change"])
    def hide(self, request, queryset):
        queryset.update(status=Review.Status.HIDDEN)

    @admin.action(description="Restore selected reviews", permissions=["change"])
    def restore(self, request, queryset):
        queryset.update(status=Review.Status.VISIBLE)


@admin.register(ReviewReport)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "film", "reason", "status", "created_at")
    list_filter = ("status",)
    list_select_related = ("user", "review__movie")
    readonly_fields = ("user", "review", "review_text", "reason", "created_at", "updated_at")
    actions = ("hide_and_resolve", "dismiss")

    def has_add_permission(self, request):
        return False

    def film(self, obj):
        return obj.review.movie

    def review_text(self, obj):
        return obj.review.text

    def has_moderate_permission(self, request):
        return self.has_change_permission(request) and request.user.has_perm("community.change_review")

    @admin.action(description="Hide reviews and resolve reports", permissions=["moderate"])
    @transaction.atomic
    def hide_and_resolve(self, request, queryset):
        Review.objects.filter(pk__in=queryset.values("review_id")).update(status=Review.Status.HIDDEN)
        queryset.update(status=ReviewReport.Status.RESOLVED)

    @admin.action(description="Dismiss selected reports", permissions=["change"])
    def dismiss(self, request, queryset):
        queryset.update(status=ReviewReport.Status.DISMISSED)
