"""API errors with the response shapes Django REST Framework produced.

The frontend reads the first key of an error body and shows its message, so
validation errors are {"field": ["message"]} with status 400 and everything
else is {"detail": "message"}.
"""
from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class APIError(Exception):
    status_code = 500
    default_detail = "A server error occurred."

    def __init__(self, detail=None, headers=None):
        self.detail = self.default_detail if detail is None else detail
        self.headers = headers or {}

    def body(self):
        if isinstance(self.detail, (dict, list)):
            return self.detail
        return {"detail": self.detail}


class ValidationError(APIError):
    status_code = 400
    default_detail = "Invalid input."

    def body(self):
        if isinstance(self.detail, dict):
            return {k: v if isinstance(v, list) else [v] for k, v in self.detail.items()}
        if isinstance(self.detail, list):
            return self.detail
        return [self.detail]


class NotAuthenticated(APIError):
    status_code = 401
    default_detail = "Authentication credentials were not provided."

    def __init__(self, detail=None):
        super().__init__(detail, {"WWW-Authenticate": 'Bearer realm="api"'})


class AuthenticationFailed(NotAuthenticated):
    default_detail = "Incorrect authentication credentials."


class PermissionDenied(APIError):
    status_code = 403
    default_detail = "You do not have permission to perform this action."


class NotFound(APIError):
    status_code = 404
    default_detail = "Not found."


class Throttled(APIError):
    status_code = 429

    def __init__(self, wait):
        wait = max(1, int(wait + 0.999))
        super().__init__(f"Request was throttled. Expected available in {wait} second"
                         f"{'' if wait == 1 else 's'}.", {"Retry-After": str(wait)})


class ProviderUnavailable(APIError):
    status_code = 503
    default_detail = "The movie catalogue is temporarily unavailable."


async def api_error_handler(request: Request, exc: APIError):
    return JSONResponse(jsonable_encoder(exc.body()), status_code=exc.status_code, headers=exc.headers)


def _message(error: dict) -> str:
    kind, ctx = error["type"], error.get("ctx", {})
    messages = {
        "missing": "This field is required.",
        "string_type": "Not a valid string.",
        "int_type": "A valid integer is required.",
        "int_parsing": "A valid integer is required.",
        "int_from_float": "A valid integer is required.",
        "bool_type": "Must be a valid boolean.",
        "bool_parsing": "Must be a valid boolean.",
        "list_type": 'Expected a list of items but got type "{}".'.format(type(error.get("input")).__name__),
        "string_pattern_mismatch": "This value does not match the required pattern.",
        "dict_type": "Invalid data. Expected a dictionary.",
        "model_attributes_type": "Invalid data. Expected a dictionary.",
        "json_invalid": "JSON parse error.",
    }
    if kind == "string_too_short":
        return ("This field may not be blank." if ctx.get("min_length") == 1
                else f"Ensure this field has at least {ctx.get('min_length')} characters.")
    if kind == "string_too_long":
        return f"Ensure this field has no more than {ctx.get('max_length')} characters."
    if kind == "too_long":
        return f"Ensure this field has no more than {ctx.get('max_length')} elements."
    if kind in ("greater_than_equal", "greater_than"):
        return f"Ensure this value is greater than or equal to {ctx.get('ge', ctx.get('gt'))}."
    if kind in ("less_than_equal", "less_than"):
        return f"Ensure this value is less than or equal to {ctx.get('le', ctx.get('lt'))}."
    if kind in ("literal_error", "enum"):
        return f'"{error.get("input")}" is not a valid choice.'
    if kind == "value_error":
        return str(ctx.get("error", error.get("msg")))
    return messages.get(kind, error.get("msg", "Invalid value."))


async def validation_error_handler(request: Request, exc: RequestValidationError):
    # A malformed id in the URL did not match a Django route: that was a 404.
    if any(error.get("loc", ("",))[0] == "path" for error in exc.errors()):
        return JSONResponse({"detail": "Not found."}, status_code=404)
    body: dict[str, list[str]] = {}
    for error in exc.errors():
        loc = [str(part) for part in error.get("loc", ()) if part not in ("body", "query", "path")]
        key = loc[0] if loc else "non_field_errors"
        body.setdefault(key, []).append(_message(error))
    return JSONResponse(body, status_code=400)


async def http_error_handler(request: Request, exc: StarletteHTTPException):
    detail = {404: "Not found.", 405: f'Method "{request.method}" not allowed.'}.get(exc.status_code, exc.detail)
    return JSONResponse({"detail": detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))
