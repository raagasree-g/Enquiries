"""One-time copy of a local or Hostinger SQLite snapshot to an empty Postgres database."""
import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from postgres import LOCK, connect, setup_schema
from workspace import TEAM_ACCOUNTS


TABLES = {
    "users": ("id", "name", "email", "salt", "password", "admin"),
    "enquiries": ("id", "company", "buyer", "email", "product", "quantity", "city",
                  "description", "status", "updated", "phone"),
    "notes": ("id", "enquiry_id", "author_id", "body", "created", "kind"),
    "indiamart_leads": ("row_number", "enquiry_id"),
}


def read_snapshot(path):
    if not path.is_file():
        raise ValueError("The SQLite snapshot does not exist.")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as source:
        source.row_factory = sqlite3.Row
        source.execute("BEGIN")
        existing = {row["name"] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        records = {}
        for table, columns in TABLES.items():
            if table not in existing and table == "indiamart_leads":
                records[table] = []
                continue
            rows = source.execute(f"SELECT * FROM {table}")
            records[table] = [tuple(row[key] if key in row.keys() else "" for key in columns) for row in rows]
        if not any(row[4] for row in records["users"]):
            raise ValueError("The snapshot has no password-enabled accounts. Set up your accounts in the local app first.")
        return records


def transfer(connection, records):
    connection.execute(LOCK)
    setup_schema(connection)
    for table in TABLES:
        if connection.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
            raise ValueError("The destination already contains workspace data. Use a new empty Postgres database.")
    with connection.cursor() as cursor:
        for table, columns in TABLES.items():
            fields = ",".join(columns)
            placeholders = ",".join(["%s"] * len(columns))
            cursor.executemany(f"INSERT INTO {table} ({fields}) VALUES ({placeholders})", records[table])
        for table in ("users", "enquiries", "notes"):
            cursor.execute(f"""SELECT setval(pg_get_serial_sequence(%s,'id'),
                COALESCE(MAX(id),1), COUNT(*) > 0) FROM {table}""", (table,))
        for email, name in TEAM_ACCOUNTS.items():
            cursor.execute("UPDATE users SET name=%s WHERE email=%s AND name=%s", (name, email, name.split()[0]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    records = read_snapshot(args.snapshot)
    with connect() as connection:
        transfer(connection, records)
    for table, rows in records.items():
        print(f"{table}: {len(rows)} migrated")


if __name__ == "__main__":
    main()
