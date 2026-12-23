"""Reset a named teammate's Postgres password from a private terminal."""
import argparse
from getpass import getpass
import secrets

from postgres import LOCK, connect
from workspace import TEAM_LOGINS, password_hash


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", type=str.casefold, choices=TEAM_LOGINS)
    args = parser.parse_args()
    password = getpass("New password (12–256 characters): ")
    if not 12 <= len(password) <= 256:
        parser.exit(1, "Use a password with 12–256 characters.\n")
    if password != getpass("Confirm password: "):
        parser.exit(1, "The passwords do not match.\n")
    salt = secrets.token_hex(16)
    hashed = password_hash(password, salt)
    with connect() as connection:
        connection.execute(LOCK)
        user = connection.execute(
            "UPDATE users SET salt=%s,password=%s WHERE email=%s RETURNING id",
            (salt, hashed, TEAM_LOGINS[args.name]),
        ).fetchone()
        if not user:
            parser.exit(1, "That teammate account is missing from this database.\n")
        connection.execute("DELETE FROM sessions WHERE user_id=%s", (user["id"],))
    print("Password updated. Previous sessions for this account are signed out.")


if __name__ == "__main__":
    main()
