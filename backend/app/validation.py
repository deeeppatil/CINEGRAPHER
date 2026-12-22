"""Field validation with Django REST Framework's rules and messages.

Each request body or query string is checked field by field; all field errors
are collected and returned together as {"field": ["message", ...]} with 400,
exactly as the DRF serializers did. Unknown fields are ignored.
"""
import re
from collections.abc import Mapping
from typing import Any

from .countries import COUNTRIES
from .errors import ValidationError

_EMPTY = object()
EMAIL = re.compile(
    r"^[-!#$%&'*+/=?^_`{}|~0-9A-Za-z]+(\.[-!#$%&'*+/=?^_`{}|~0-9A-Za-z]+)*"
    r"@((?=[A-Za-z0-9-]{1,63}\.)[A-Za-z0-9]+(-[A-Za-z0-9]+)*\.)+[A-Za-z]{2,63}$"
)
USERNAME = re.compile(r"^[\w.@+-]+\Z")


class Form:
    def __init__(self, data: Any, *, query=False):
        # Query strings behave like DRF's HTML input: an empty optional value counts as missing.
        self.query = query
        if data is None:
            data = {}
        if not isinstance(data, Mapping):
            raise ValidationError({"non_field_errors": "Invalid data. Expected a dictionary, but got "
                                                       f"{type(data).__name__}."})
        self.data = data
        self.errors: dict[str, list[str]] = {}
        self.values: dict[str, Any] = {}

    # Each method stores the cleaned value (or records an error) and returns it.

    def _get(self, name, required, default):
        value = self.data.get(name, _EMPTY)
        if value is _EMPTY or (value == "" and not required and self.query):
            if required:
                self.fail(name, "This field is required.")
            elif default is not _EMPTY:
                self.values[name] = default
            return _EMPTY
        if value is None:
            self.fail(name, "This field may not be null.")
            return _EMPTY
        return value

    def fail(self, name, message):
        self.errors.setdefault(name, []).append(message)

    def char(self, name, *, max_length=None, min_length=None, required=True, default=_EMPTY,
             trim=True, allow_blank=False, pattern=None, pattern_message=None):
        value = self._get(name, required, default)
        if value is _EMPTY:
            return self.values.get(name)
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            self.fail(name, "Not a valid string.")
            return None
        value = str(value)
        if trim:
            value = value.strip()
        if not value and not allow_blank:
            self.fail(name, "This field may not be blank.")
            return None
        if max_length is not None and len(value) > max_length:
            self.fail(name, f"Ensure this field has no more than {max_length} characters.")
        if min_length is not None and len(value) < min_length:
            self.fail(name, f"Ensure this field has at least {min_length} characters.")
        if pattern is not None and not re.search(pattern, value):
            self.fail(name, pattern_message or "This value does not match the required pattern.")
        if name not in self.errors:
            self.values[name] = value
        return value

    def email(self, name, *, max_length=254, required=True):
        value = self.char(name, max_length=max_length, required=required)
        if value and name not in self.errors and not EMAIL.match(value):
            self.fail(name, "Enter a valid email address.")
            self.values.pop(name, None)
        return value

    def choice(self, name, choices, *, required=True, default=_EMPTY):
        value = self._get(name, required, default)
        if value is _EMPTY:
            return self.values.get(name)
        if str(value) not in choices:
            self.fail(name, f'"{value}" is not a valid choice.')
            return None
        self.values[name] = str(value)
        return str(value)

    def region(self, name, *, required=True):
        """movies RegionParams: a two-letter code, case-insensitive."""
        value = self.char(name, min_length=2, max_length=2, required=required)
        if value and name not in self.errors:
            if value.upper() not in COUNTRIES:
                self.fail(name, "Unknown region.")
                self.values.pop(name, None)
            else:
                self.values[name] = value.upper()
        return self.values.get(name)

    def integer(self, name, *, min_value=None, max_value=None, required=True, default=_EMPTY):
        value = self._get(name, required, default)
        if value is _EMPTY:
            return self.values.get(name)
        if isinstance(value, bool):
            self.fail(name, "A valid integer is required.")
            return None
        try:
            if isinstance(value, float):
                if not value.is_integer():
                    raise ValueError
                number = int(value)
            else:
                number = int(str(value).strip())
        except ValueError:
            self.fail(name, "A valid integer is required.")
            return None
        if min_value is not None and number < min_value:
            self.fail(name, f"Ensure this value is greater than or equal to {min_value}.")
        if max_value is not None and number > max_value:
            self.fail(name, f"Ensure this value is less than or equal to {max_value}.")
        if name not in self.errors:
            self.values[name] = number
        return number

    def boolean(self, name, *, default=False):
        value = self.data.get(name, _EMPTY)
        if value is _EMPTY:
            self.values[name] = default
            return default
        truthy = {True, 1, "1", "true", "True", "TRUE", "on", "yes", "y", "t"}
        falsy = {False, 0, "0", "false", "False", "FALSE", "off", "no", "n", "f"}
        if value in truthy:
            self.values[name] = True
        elif value in falsy:
            self.values[name] = False
        else:
            self.fail(name, "Must be a valid boolean.")
        return self.values.get(name)

    def items(self, name, child, *, max_length=None):
        """A required list whose children are validated by `child(value) -> (value, error)`."""
        value = self._get(name, True, _EMPTY)
        if value is _EMPTY:
            return None
        if not isinstance(value, list):
            self.fail(name, f'Expected a list of items but got type "{type(value).__name__}".')
            return None
        if max_length is not None and len(value) > max_length:
            self.fail(name, f"Ensure this field has no more than {max_length} elements.")
            return None
        cleaned = []
        for item in value:
            result, error = child(item)
            if error:
                self.fail(name, error)
                return None
            cleaned.append(result)
        self.values[name] = cleaned
        return cleaned

    def check(self):
        if self.errors:
            raise ValidationError(self.errors)
        return self.values


def positive_int(item):
    if isinstance(item, bool):
        return None, "A valid integer is required."
    try:
        number = int(item) if not isinstance(item, float) or item.is_integer() else None
        if number is None:
            raise ValueError
    except (TypeError, ValueError):
        return None, "A valid integer is required."
    if number < 1:
        return None, "Ensure this value is greater than or equal to 1."
    return number, None


def short_text(max_length):
    def child(item):
        if isinstance(item, bool) or not isinstance(item, (str, int, float)):
            return None, "Not a valid string."
        text = str(item).strip()
        if not text:
            return None, "This field may not be blank."
        if len(text) > max_length:
            return None, f"Ensure this field has no more than {max_length} characters."
        return text, None
    return child
