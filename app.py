"""UniGen Exports enquiry workspace. Run with Python 3.10 or later."""
import argparse
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from contextlib import closing
from getpass import getpass
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get("UNIGEN_DB", ROOT / "enquiries.sqlite3"))
DAY = 86400
FIELDS = ("company", "buyer", "email", "product", "quantity", "city")
DETAIL_FIELDS = (*FIELDS, "phone", "description")
USERNAME_DOMAIN = "@unigen-login.invalid"
TEAM_ACCOUNTS = {
    "bhavani" + USERNAME_DOMAIN: "Bhavani Gaddam",
    "pradeep" + USERNAME_DOMAIN: "Pradeep Kumar",
}
TEAM_LOGINS = {name.casefold(): email for email, name in TEAM_ACCOUNTS.items()}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
 salt TEXT NOT NULL, password TEXT NOT NULL, admin INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
 token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS invites (token TEXT PRIMARY KEY, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS enquiries (
 id INTEGER PRIMARY KEY, company TEXT NOT NULL, buyer TEXT NOT NULL, email TEXT NOT NULL,
 product TEXT NOT NULL, quantity TEXT NOT NULL, city TEXT NOT NULL, description TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'Active' CHECK(status IN ('Active','Closed')), updated INTEGER NOT NULL,
 phone TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS notes (
 id INTEGER PRIMARY KEY, enquiry_id INTEGER NOT NULL REFERENCES enquiries(id),
 author_id INTEGER NOT NULL REFERENCES users(id), body TEXT NOT NULL, created INTEGER NOT NULL,
 kind TEXT NOT NULL DEFAULT 'note'
);
CREATE INDEX IF NOT EXISTS notes_enquiry ON notes(enquiry_id, id);
CREATE TABLE IF NOT EXISTS indiamart_leads (
 row_number INTEGER PRIMARY KEY, enquiry_id INTEGER NOT NULL REFERENCES enquiries(id)
);
"""


def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000).hex()


def public_user(user):
    profile = {key: user[key] for key in ("id", "name", "email", "admin")}
    if profile["email"] in TEAM_ACCOUNTS:
        profile["username"] = TEAM_ACCOUNTS[profile.pop("email")]
    return profile


def set_teammate_password(db, username, *, reset):
    email = TEAM_LOGINS[username]
    name = TEAM_ACCOUNTS[email]
    account = db.execute("SELECT id,password FROM users WHERE email=?", (email,)).fetchone()
    if reset:
        if account is None:
            raise ValueError(f"Create the {name} account with --add-teammate first.")
    else:
        if not db.execute("SELECT 1 FROM users WHERE admin=1 LIMIT 1").fetchone():
            raise ValueError("Create the administrator account in the app before adding teammates.")
        if account is not None:
            raise ValueError(f"The username {name} already exists.")
    password = getpass(f"Set password for {name} (12–256 characters): ")
    if not 12 <= len(password) <= 256:
        raise ValueError("Use a password with 12–256 characters.")
    if password != getpass("Confirm password: "):
        raise ValueError("The passwords do not match.")
    salt = secrets.token_hex(16)
    hashed = password_hash(password, salt)
    with db:
        if reset:
            changed = db.execute(
                "UPDATE users SET salt=?,password=? WHERE id=? AND password=?",
                (salt, hashed, account["id"], account["password"]),
            )
            if not changed.rowcount:
                raise ValueError("This account changed while you were setting the password. Try again.")
            db.execute("DELETE FROM sessions WHERE user_id=?", (account["id"],))
        else:
            db.execute(
                "INSERT INTO users(name,email,salt,password) VALUES (?,?,?,?)",
                (name, email, salt, hashed),
            )


def field(data, name, limit=200, required=True):
    value = data.get(name, "")
    if not isinstance(value, str):
        raise ValueError("Enter valid text.")
    value = value.strip()
    if (required and not value) or len(value) > limit:
        raise ValueError(f"Check the {name} field (maximum {limit} characters).")
    return value


def email_field(data):
    email = field(data, "email", 254)
    if email.count("@") != 1 or any(ch.isspace() for ch in email) or not all(email.split("@")):
        raise ValueError("Enter a valid email address.")
    return email


def enquiry_details(data, existing=None):
    values = []
    for key in FIELDS:
        required = existing is None or bool(existing[key])
        value = field(data, key, 254 if key == "email" else 200, required=required)
        values.append(email_field(data) if key == "email" and value else value)
    return (*values, field(data, "phone", 100, required=False), field(data, "description", 5000, required=False))


def import_indiamart(db):
    leads = json.loads((ROOT / "indiamart-leads.json").read_text(encoding="utf-8"))
    now = int(time.time() * 1000)
    inserted = 0
    if not db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        raise ValueError("Create your workspace account before importing the leads.")
    import_identity = "indiamart-import" + USERNAME_DOMAIN
    db.execute(
        "INSERT INTO users(name,email,salt,password) VALUES (?,?,?,?) ON CONFLICT(email) DO NOTHING",
        ("IndiaMART import", import_identity, secrets.token_hex(16), ""),
    )
    author = db.execute("SELECT id FROM users WHERE email=?", (import_identity,)).fetchone()["id"]
    known_rows = {row["row_number"] for row in db.execute("SELECT row_number FROM indiamart_leads")}
    for lead in reversed(leads):
        if lead["row"] in known_rows:
            continue
        enquiry_id = db.execute(
            """INSERT INTO enquiries(company,buyer,email,product,quantity,city,phone,description,updated)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (*(lead[key] for key in (*FIELDS, "phone")), "", now),
        ).lastrowid
        db.execute("INSERT INTO indiamart_leads VALUES (?,?)", (lead["row"], enquiry_id))
        db.executemany(
            "INSERT INTO notes(enquiry_id,author_id,body,created) VALUES (?,?,?,?)",
            ((enquiry_id, author, note, now) for note in reversed(lead["notes"])),
        )
        inserted += 1
    return inserted, len(leads) - inserted


class RequestError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class Handler(BaseHTTPRequestHandler):
    def send_data(self, status, body, content_type, cookie=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        static = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"), "/app.js": ("app.js", "text/javascript")}
        if self.path in static:
            name, content = static[self.path]
            self.send_data(200, (ROOT / name).read_bytes(), content + "; charset=utf-8")
        else:
            self.api()

    def do_POST(self):
        self.api()

    def api(self):
        try:
            data = {}
            if self.command == "POST":
                if self.headers.get_content_type() != "application/json":
                    raise RequestError("Expected JSON.", 415)
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 65536:
                    raise RequestError("Invalid request size.", 413)
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise RequestError("Expected a JSON object.")
            raw_cookie = SimpleCookie(self.headers.get("Cookie", ""))
            token = raw_cookie.get("unigen_session")
            session = digest(token.value) if token else ""
            with closing(connect()) as db:
                with db:
                    result, cookie = self.route(db, data, session)
            status = HTTPStatus.OK
        except (RequestError, ValueError) as exc:
            status = getattr(exc, "status", 400)
            result, cookie = {"error": str(exc)}, None
        except sqlite3.IntegrityError:
            status, result, cookie = 409, {"error": "That email is already registered."}, None
        self.send_data(status, json.dumps(result).encode(), "application/json; charset=utf-8", cookie)

    def cookie(self, token, age):
        secure = "; Secure" if self.server.secure_cookie else ""
        return f"unigen_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}{secure}"

    def hosted_user(self, db):
        # The loopback proxy must overwrite this header with its verified identity.
        identities = self.headers.get_all("X-UniGen-User-Email", [])
        email = identities[0].strip().casefold() if len(identities) == 1 else ""
        if email not in self.server.team_emails:
            raise RequestError("This workspace is available to approved UniGen Exports team members.", 403)
        user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user is None:
            name = email.split("@", 1)[0][:80]
            db.execute(
                "INSERT INTO users(name,email,salt,password) VALUES (?,?,?,?) ON CONFLICT(email) DO NOTHING",
                (name, email, secrets.token_hex(16), ""),
            )
            import_indiamart(db)
            db.commit()
            user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        return user

    def route(self, db, data, session):
        now = int(time.time() * 1000)
        now_seconds = now // 1000
        path = self.path.rstrip("/").split("/")
        action = (self.command, self.path)
        hosted = self.server.team_emails is not None
        if hosted:
            user = self.hosted_user(db)
            if self.path in ("/api/setup", "/api/join", "/api/login", "/api/logout", "/api/invite"):
                raise RequestError("Access is managed by your hosting provider.", 403)
        else:
            user = db.execute("SELECT users.* FROM users JOIN sessions ON users.id=sessions.user_id WHERE token=? AND expires>?", (session, now_seconds)).fetchone()
        if action == ("GET", "/api/me"):
            setup = db.execute("SELECT NOT EXISTS(SELECT 1 FROM users)").fetchone()[0]
            return {"user": public_user(user) if user else None, "setup": bool(setup), "hosted": hosted}, None
        if self.command == "POST" and self.path in ("/api/setup", "/api/join", "/api/login"):
            password = data.get("password", "")
            if not isinstance(password, str) or len(password) > 256:
                raise RequestError("Enter a valid password.")
            if self.path == "/api/login":
                login = field(data, "email", 254).casefold()
                email = TEAM_LOGINS.get(login, login)
                user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
                salt = user["salt"] if user else "00" * 16
                candidate = password_hash(password, salt)
                if not user or not hmac.compare_digest(candidate, user["password"]):
                    raise RequestError("Username, email, or password is incorrect.", 401)
                db.execute("BEGIN IMMEDIATE")
                current = db.execute("SELECT password FROM users WHERE id=?", (user["id"],)).fetchone()
                if not current or current["password"] != user["password"]:
                    raise RequestError("The password has changed. Sign in again.", 401)
            else:
                email = email_field(data).casefold()
                if email.endswith(USERNAME_DOMAIN):
                    raise RequestError("Use your work email address.")
                name = field(data, "name", 80)
                if len(password) < 12:
                    raise RequestError("Use at least 12 characters for your password.")
                salt = secrets.token_hex(16)
                hashed = password_hash(password, salt)
                db.execute("BEGIN IMMEDIATE")
                admin = self.path == "/api/setup"
                if admin:
                    if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                        raise RequestError("The workspace has already been set up.", 409)
                else:
                    invite = digest(field(data, "invite"))
                    consumed = db.execute("DELETE FROM invites WHERE token=? AND expires>?", (invite, now_seconds))
                    if not consumed.rowcount:
                        raise RequestError("This invitation is invalid, expired, or already used.")
                new_id = db.execute("INSERT INTO users(name,email,salt,password,admin) VALUES (?,?,?,?,?)", (name, email, salt, hashed, admin)).lastrowid
                user = db.execute("SELECT * FROM users WHERE id=?", (new_id,)).fetchone()
                if admin:
                    if data.get("sample") is True:
                        seed(db, new_id, now)
                    import_indiamart(db)
            new_token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM sessions WHERE expires<=? OR token=?", (now_seconds, session))
            db.execute("INSERT INTO sessions VALUES (?,?,?)", (digest(new_token), user["id"], now_seconds + 7 * DAY))
            return {"user": public_user(user)}, self.cookie(new_token, 7 * DAY)
        if not user:
            raise RequestError("Please sign in to continue.", 401)
        if action == ("POST", "/api/logout"):
            db.execute("DELETE FROM sessions WHERE token=?", (session,))
            return {}, self.cookie("", 0)
        if action == ("POST", "/api/profile"):
            name = field(data, "name", 80)
            db.execute("UPDATE users SET name=? WHERE id=?", (name, user["id"]))
            return {"user": {**public_user(user), "name": name}}, None
        if action == ("POST", "/api/invite"):
            if not user["admin"]:
                raise RequestError("Only the workspace administrator can invite teammates.", 403)
            invite = secrets.token_urlsafe(24)
            db.execute("INSERT INTO invites VALUES (?,?)", (digest(invite), now_seconds + 7 * DAY))
            return {"invite": invite}, None
        if action == ("GET", "/api/enquiries"):
            rows = db.execute("SELECT * FROM enquiries ORDER BY id DESC")
            return {"enquiries": [dict(row) for row in rows]}, None
        if action == ("POST", "/api/enquiries"):
            new_id = db.execute("INSERT INTO enquiries(company,buyer,email,product,quantity,city,phone,description,updated) VALUES (?,?,?,?,?,?,?,?,?)", (*enquiry_details(data), now)).lastrowid
            db.execute("INSERT INTO notes(enquiry_id,author_id,body,created,kind) VALUES (?,?,?,?,?)", (new_id, user["id"], "created this enquiry.", now, "activity"))
            return {"id": new_id}, None
        if len(path) in (4, 5) and path[:3] == ["", "api", "enquiries"] and path[3].isascii() and path[3].isdigit() and len(path[3]) <= 18:
            enquiry_id = int(path[3])
            if self.command == "POST":
                db.execute("BEGIN IMMEDIATE")
            enquiry = db.execute("SELECT * FROM enquiries WHERE id=?", (enquiry_id,)).fetchone()
            if not enquiry:
                raise RequestError("Enquiry not found.", 404)
            if self.command == "GET" and len(path) == 4:
                notes = db.execute("SELECT notes.*, users.name AS author FROM notes JOIN users ON users.id=author_id WHERE enquiry_id=? ORDER BY notes.id DESC", (enquiry_id,))
                return {"enquiry": dict(enquiry), "notes": [dict(note) for note in notes]}, None
            if self.command == "POST" and len(path) == 5:
                if path[4] == "notes":
                    body, kind = field(data, "body", 5000), "note"
                elif path[4] == "details":
                    values = enquiry_details(data, existing=enquiry)
                    current = tuple(enquiry[key] for key in DETAIL_FIELDS)
                    if values == current:
                        return {}, None
                    original = data.get("original")
                    if not isinstance(original, dict) or tuple(original.get(key) for key in DETAIL_FIELDS) != current:
                        raise RequestError("A teammate changed these details. Close the form, reopen Edit details, and try again.", 409)
                    db.execute(
                        """UPDATE enquiries SET company=?,buyer=?,email=?,product=?,quantity=?,city=?,phone=?,description=?
                           WHERE id=?""",
                        (*values, enquiry_id),
                    )
                    body, kind = "updated the enquiry details.", "activity"
                elif path[4] == "status":
                    status = data.get("status")
                    if status not in ("Active", "Closed"):
                        raise RequestError("Choose Active or Closed.")
                    if enquiry["status"] == status:
                        return {}, None
                    db.execute("UPDATE enquiries SET status=? WHERE id=?", (status, enquiry_id))
                    body = "closed this enquiry." if status == "Closed" else "reopened this enquiry."
                    kind = "activity"
                else:
                    raise RequestError("Page not found.", 404)
                db.execute("UPDATE enquiries SET updated=MAX(updated,?) WHERE id=?", (now, enquiry_id))
                db.execute("INSERT INTO notes(enquiry_id,author_id,body,created,kind) VALUES (?,?,?,?,?)", (enquiry_id, user["id"], body, now, kind))
                return {}, None
        raise RequestError("Page not found.", 404)


def seed(db, user_id, now):
    rows = [
        ("Evergreen Retail Group", "Priya Sharma", "priya@example.com", "Organic Turmeric Powder", "500 kg", "Mumbai", "Buyer is sourcing export-grade organic turmeric powder for their private-label range. They need a quotation, product specification sheet and estimated lead time for 500 kg.", "Active"),
        ("Atlas Food Imports", "Omar Khalid", "omar@example.com", "Basmati Rice", "2,000 kg", "Dubai", "Requested pricing for aged basmati rice and available pack sizes.", "Active"),
        ("Northstar Ingredients", "Emma Collins", "emma@example.com", "Dehydrated Onion Flakes", "750 kg", "London", "Quotation and sample specifications were sent to the buyer.", "Closed"),
        ("Saffron Trading Co.", "Arjun Mehta", "arjun@example.com", "Whole Cumin Seeds", "300 kg", "Ahmedabad", "Buyer is checking availability for next month.", "Active"),
    ]
    for number, row in enumerate(rows):
        date = now - number * DAY * 1000
        enquiry_id = db.execute("INSERT INTO enquiries(company,buyer,email,product,quantity,city,description,status,updated) VALUES (?,?,?,?,?,?,?,?,?)", (*row, date)).lastrowid
        db.execute("INSERT INTO notes(enquiry_id,author_id,body,created,kind) VALUES (?,?,?,?,?)", (enquiry_id, user_id, "created this sample enquiry.", date - 7200000, "activity"))
        if number == 0:
            db.execute("INSERT INTO notes(enquiry_id,author_id,body,created) VALUES (?,?,?,?)", (enquiry_id, user_id, "Their preferred packaging is 25 kg bags. Confirm sample availability before sending the quotation.", date - 3600000))
            db.execute("INSERT INTO notes(enquiry_id,author_id,body,created) VALUES (?,?,?,?)", (enquiry_id, user_id, "Specification sheet is ready. Waiting for the freight estimate before sharing final pricing.", date))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--secure-cookie", action="store_true", help="Enable when served through HTTPS.")
    account_mode = parser.add_mutually_exclusive_group()
    account_mode.add_argument("--hosted-team", action="store_true", help="Use a trusted local identity proxy and UNIGEN_TEAM_EMAILS.")
    account_mode.add_argument("--add-teammate", type=str.casefold, choices=TEAM_LOGINS, help="Create a teammate's username and set their password.")
    account_mode.add_argument("--reset-teammate-password", type=str.casefold, choices=TEAM_LOGINS, help="Set a new password for an existing teammate.")
    account_mode.add_argument("--import-indiamart", action="store_true", help="Import the bundled IndiaMART leads into the existing database.")
    args = parser.parse_args()
    team_emails = None
    if args.hosted_team:
        if args.host != "127.0.0.1":
            parser.error("--hosted-team requires the loopback address 127.0.0.1.")
        try:
            entries = os.environ.get("UNIGEN_TEAM_EMAILS", "").split(",")
            team_emails = {email_field({"email": entry}).casefold() for entry in entries}
            if any(email.endswith(USERNAME_DOMAIN) for email in team_emails):
                raise ValueError("Expected work email addresses.")
        except ValueError:
            parser.error("Set UNIGEN_TEAM_EMAILS to a comma-separated list of approved work emails.")
    with closing(connect()) as database:
        database.execute("PRAGMA journal_mode=WAL")
        database.executescript(SCHEMA)
        with database:
            database.execute("BEGIN IMMEDIATE")
            if "phone" not in {column["name"] for column in database.execute("PRAGMA table_info(enquiries)")}:
                database.execute("ALTER TABLE enquiries ADD COLUMN phone TEXT NOT NULL DEFAULT ''")
            for email, name in TEAM_ACCOUNTS.items():
                database.execute(
                    "UPDATE users SET name=? WHERE email=? AND name=?",
                    (name, email, name.split()[0]),
                )
        teammate = args.add_teammate or args.reset_teammate_password
        if teammate:
            name = TEAM_ACCOUNTS[TEAM_LOGINS[teammate]]
            reset = args.reset_teammate_password is not None
            try:
                set_teammate_password(database, teammate, reset=reset)
            except ValueError as error:
                parser.exit(1, str(error) + "\n")
            except sqlite3.IntegrityError:
                parser.exit(1, f"The username {name} already exists.\n")
            print(f"Updated the password for {name}." if reset else f"Created the {name} login.")
            raise SystemExit(0)
        if args.import_indiamart or database.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            try:
                with database:
                    database.execute("BEGIN IMMEDIATE")
                    inserted, skipped = import_indiamart(database)
            except (OSError, ValueError) as error:
                parser.exit(1, f"IndiaMART import failed: {error}\n")
            print(f"IndiaMART: {inserted} newly imported, {skipped} already in the database.", flush=True)
        if args.import_indiamart:
            raise SystemExit(0)
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:
        server.secure_cookie = args.secure_cookie
        server.team_emails = team_emails
        print(f"UniGen Exports is running at http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
