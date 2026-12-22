"""Django-compatible password hashing and validation.

Stored hashes use Django's "pbkdf2_sha256$<iterations>$<salt>$<hash>" format, so
accounts created by the Django version keep their passwords, and hashes made
here stay readable by Django. Unusable passwords (Google sign-in, demo voters)
start with "!" exactly as Django writes them.
"""
import base64
import gzip
import hashlib
import hmac
import re
import secrets
import string
from difflib import SequenceMatcher
from pathlib import Path

ALGORITHM = "pbkdf2_sha256"
ITERATIONS = 1_000_000  # Django 5.2 default
UNUSABLE_PREFIX = "!"
_SALT_CHARS = string.ascii_letters + string.digits


def _pbkdf2(password: str, salt: str, iterations: int) -> str:
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations)
    return base64.b64encode(digest).decode("ascii").strip()


def make_password(password: str | None) -> str:
    if password is None:
        return UNUSABLE_PREFIX + "".join(secrets.choice(_SALT_CHARS) for _ in range(40))
    salt = "".join(secrets.choice(_SALT_CHARS) for _ in range(22))
    return f"{ALGORITHM}${ITERATIONS}${salt}${_pbkdf2(password, salt, ITERATIONS)}"


def check_password(password: str | None, encoded: str | None) -> bool:
    if password is None or not encoded or encoded.startswith(UNUSABLE_PREFIX):
        return False
    try:
        algorithm, iterations, salt, expected = encoded.split("$", 3)
    except ValueError:
        return False
    if algorithm != ALGORITHM:
        return False
    return hmac.compare_digest(_pbkdf2(password, salt, int(iterations)), expected)


def dummy_check():
    """Spend the same time as a real check so missing usernames are not revealed by timing."""
    _pbkdf2("unused", "unusedsaltvalue0000000", ITERATIONS)


# --- Validation (Django's four default validators, with Django's messages) --------------------

_common: set[str] | None = None


def _common_passwords() -> set[str]:
    global _common
    if _common is None:
        path = Path(__file__).parent / "data" / "common-passwords.txt.gz"
        with gzip.open(path, "rt", encoding="utf-8") as f:
            _common = {line.strip() for line in f}
    return _common


_VERBOSE = {"username": "username", "first_name": "first name", "last_name": "last name",
            "email": "email"}  # the custom User.email field has no verbose name


def _too_long_to_compare(password, max_similarity, value):
    length_bound = max_similarity / 2 * len(password)
    return len(password) >= 10 * len(value) and len(value) < length_bound


def validate_password(password: str, attributes: dict[str, str]) -> list[str]:
    errors = []
    lowered = password.lower()
    for name in ("username", "first_name", "last_name", "email"):
        value = attributes.get(name)
        if not value or not isinstance(value, str):
            continue
        value = value.lower()
        if any(not _too_long_to_compare(lowered, 0.7, part)
               and SequenceMatcher(a=lowered, b=part).quick_ratio() >= 0.7
               for part in re.split(r"\W+", value) + [value]):
            errors.append(f"The password is too similar to the {_VERBOSE[name]}.")
            break
    if len(password) < 8:
        errors.append("This password is too short. It must contain at least 8 characters.")
    if password.lower().strip() in _common_passwords():
        errors.append("This password is too common.")
    if password.isdigit():
        errors.append("This password is entirely numeric.")
    return errors
