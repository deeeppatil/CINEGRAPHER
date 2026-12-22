from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class CinegrapherUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("Cinema", {"fields": ("region", "favourite_movies", "favourite_genres")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Profile", {"fields": ("email", "region")}),
    )
    filter_horizontal = (*UserAdmin.filter_horizontal, "favourite_movies", "favourite_genres")
