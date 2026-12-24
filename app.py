"""Vercel WSGI entry point. The database is provisioned out of band."""
import json
import logging
import time
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from types import SimpleNamespace

import psycopg

from postgres import LOCK, WorkspaceDB, connect
from workspace import RequestError, WorkspaceRoutes, digest


ROOT = Path(__file__).resolve().parent
HEADERS = [
    ("Cache-Control", "no-store"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "same-origin"),
    ("X-Frame-Options", "DENY"),
    ("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; "
     "img-src 'self' data:; frame-ancestors 'none'; form-action 'self'"),
]
STATIC = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
          "/app.js": ("app.js", "text/javascript")}
BLOCKED_ROUTES = {"/api/setup", "/api/join", "/api/invite", "/api/password"}


def reply(start_response, status, payload, content_type, cookie=None):
    headers = [("Content-Type", content_type + "; charset=utf-8"), *HEADERS]
    if cookie:
        headers.append(("Set-Cookie", cookie))
    start_response(f"{status} {HTTPStatus(status).phrase}", headers)
    return [payload]


def read_json(environ):
    if environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower() != "application/json":
        raise RequestError("Expected JSON.", 415)
    size = int(environ.get("CONTENT_LENGTH") or "0")
    if not 0 < size <= 65536:
        raise RequestError("Invalid request size.", 413)
    data = json.loads(environ["wsgi.input"].read(size))
    if not isinstance(data, dict):
        raise RequestError("Expected a JSON object.")
    return data


def track_login(environ):
    # Vercel sets x-vercel-forwarded-for to the connecting client's IP.
    client = environ.get("HTTP_X_VERCEL_FORWARDED_FOR") or environ.get("REMOTE_ADDR", "")
    window_start = int(time.time())
    with connect() as connection:
        connection.execute(LOCK)
        connection.execute("DELETE FROM web_login_limits WHERE expires <= %s", (window_start,))
        attempts = connection.execute(
            "SELECT attempts FROM web_login_limits WHERE client=%s", (digest(client),)
        ).fetchone()
        if attempts and attempts["attempts"] >= 12:
            raise RequestError("Too many sign-in attempts. Try again in a few minutes.", 429)
        connection.execute(
            """INSERT INTO web_login_limits VALUES (%s,1,%s) ON CONFLICT(client)
               DO UPDATE SET attempts=web_login_limits.attempts+1""",
            (digest(client), window_start + 300),
        )


def app(environ, start_response):
    path = environ.get("PATH_INFO", "/")
    method = environ.get("REQUEST_METHOD", "GET")
    if method == "GET" and path in STATIC:
        name, content_type = STATIC[path]
        return reply(start_response, 200, (ROOT / name).read_bytes(), content_type)
    cookie = None
    status = 200
    try:
        if path in BLOCKED_ROUTES:
            raise RequestError("Accounts are managed outside the web app.", 403)
        if not path.startswith("/api/") or method not in ("GET", "POST"):
            raise RequestError("Page not found.", 404)
        data = read_json(environ) if method == "POST" else {}
        token = SimpleCookie(environ.get("HTTP_COOKIE", "")).get("unigen_session")
        session = digest(token.value) if token else ""
        if method == "POST" and path == "/api/login":
            track_login(environ)
        routes = WorkspaceRoutes()
        routes.command, routes.path = method, path
        routes.server = SimpleNamespace(secure_cookie=True, team_emails=None)
        with connect() as connection:
            result, cookie = routes.route(WorkspaceDB(connection), data, session)
        if path == "/api/me":
            result["setup"] = False
            result["fixedAccounts"] = True
    except (RequestError, ValueError, CookieError) as error:
        status = getattr(error, "status", 400)
        result = {"error": str(error)}
    except psycopg.IntegrityError:
        status, result = 409, {"error": "The change conflicts with existing workspace data."}
    except (KeyError, psycopg.Error):
        logging.exception("Workspace database request failed")
        status, result = 503, {"error": "Could not reach the workspace database. Check Vercel's database configuration."}
    return reply(start_response, status, json.dumps(result).encode(), "application/json", cookie)
