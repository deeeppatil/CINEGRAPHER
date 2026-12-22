"""Check production startup in a disposable Compose container against the local database."""
import json
import os
import re
import secrets
import subprocess
import time
from http.client import HTTPConnection
from http.cookies import SimpleCookie


HOST = "cinegrapher-api.example.org"
FRONTEND = "https://cinegrapher.example.org"


def request(path, status=200, *, secure=True, payload=None, **headers):
    connection = HTTPConnection("127.0.0.1", 8081, timeout=10)
    headers["Host"] = HOST
    if secure:
        headers["X-Forwarded-Proto"] = "https"
    if payload is None:
        connection.request("GET", path, headers=headers)
    else:
        headers["Content-Type"] = "application/json"
        connection.request("POST", path, json.dumps(payload), headers=headers)
    response = connection.getresponse()
    body = response.read()
    connection.close()
    if response.status != status:
        raise RuntimeError(f"{path} expected {status}, got {response.status}")
    return response.headers, body


def verify():
    headers, _ = request("/api/v1/health/", 301, secure=False)
    assert headers["Location"] == f"https://{HOST}/api/v1/health/"
    headers, body = request("/api/v1/health/")
    assert "max-age=" in headers["Strict-Transport-Security"]
    assert json.loads(body) == {"status": "ok"}
    _, login = request("/admin/login/")
    stylesheet = re.search(rb'/static/admin/css/base\.[0-9a-f]+\.css', login)
    assert stylesheet, "Missing hashed admin CSS"
    headers, content = request(stylesheet[0].decode())
    assert headers["Content-Type"].startswith("text/css") and content
    request("/api/v1/docs/")
    _, schema = request("/api/v1/schema/?format=json")
    assert "/api/v1/recommendations/mood/" in json.loads(schema)["paths"]
    headers, data = request("/api/v1/auth/csrf/")
    cookie = SimpleCookie(headers["Set-Cookie"])["csrftoken"]
    assert cookie["secure"] and cookie["httponly"]
    auth = {"Cookie": f"csrftoken={cookie.value}", "X-CSRFToken": json.loads(data)["csrf"]}
    # Empty credentials reach validation only from the trusted frontend.
    request("/api/v1/auth/login/", 400, payload={}, Origin=FRONTEND, **auth)
    request("/api/v1/auth/login/", 403, payload={}, Origin="https://untrusted.example.org", **auth)
    request("/api/v1/movies/?region=IN&listing=trending")
    request("/api/v1/recommendations/mood/?mood=happy")
    print("HTTPS, database, admin assets, OpenAPI, CSRF, catalogue and mood checks passed.")


def main():
    env = dict(os.environ, DJANGO_SETTINGS_MODULE="config.production", PORT="8081",
               DJANGO_DEBUG="false", RENDER_EXTERNAL_HOSTNAME=HOST, DJANGO_ALLOWED_HOSTS="",
               DJANGO_SECRET_KEY=secrets.token_urlsafe(48), JWT_SIGNING_KEY=secrets.token_urlsafe(48),
               CSRF_TRUSTED_ORIGINS=FRONTEND, MOVIE_PROVIDER="demo", TMDB_READ_ACCESS_TOKEN="")
    subprocess.run(["python", "manage.py", "migrate", "--check"], env=env, check=True)
    server = subprocess.Popen(["sh", "start.sh"], env=env)
    try:
        for _ in range(90):
            if server.poll() is not None:
                raise RuntimeError("Production server exited during startup.")
            try:
                request("/api/v1/health/")
                break
            except ConnectionRefusedError:
                time.sleep(1)
        verify()
    finally:
        server.terminate()
        server.wait(timeout=40)


if __name__ == "__main__":
    main()
