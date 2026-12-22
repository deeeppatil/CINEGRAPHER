from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django_countries import countries
from rest_framework import serializers

from .models import User


class Profile(serializers.ModelSerializer):
    region = serializers.ChoiceField(choices=countries)

    class Meta:
        model = User
        fields = ("id", "username", "email", "region")
        read_only_fields = ("id", "email")


class Signup(Profile):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)

    class Meta(Profile.Meta):
        fields = (*Profile.Meta.fields, "password")

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("This email is already registered.")
        return value.lower()

    def validate(self, attrs):
        user = User(username=attrs["username"], email=attrs["email"])
        try:
            validate_password(attrs["password"], user)
        except ValidationError as exc:
            raise serializers.ValidationError({"password": exc.messages}) from exc
        return attrs

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class Login(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)


class Credentials(serializers.Serializer):
    user = Profile()
    access = serializers.CharField()


class CsrfInfo(serializers.Serializer):
    csrf = serializers.CharField()
    has_session = serializers.BooleanField()
