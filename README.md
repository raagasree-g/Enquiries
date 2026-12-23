# Enquiry Desk · Vercel

This directory contains the Python web app for Vercel and a one-time migration to Postgres. Use a separate production database for durable enquiries, notes, profiles, and sessions. The live SQLite file, lead JSON, and passwords stay out of Git and out of the function bundle.

## Set up the database

1. Create a Postgres database, for example through a Vercel Marketplace integration such as Neon. Use an **empty** database and obtain its SSL-enabled connection URL. Prefer a pooled connection URL for the deployed function.
2. Get a consistent SQLite snapshot from the system that has your latest data. For a local app, stop it before copying `enquiries.sqlite3`. If your Hostinger copy has the latest enquiries, use a consistent backup of that database. Keep the snapshot outside the repository. Accounts, existing notes, and already-imported IndiaMART leads come from that snapshot. To include missing IndiaMART leads, import them with the Local-Python package before taking the snapshot.
3. In PowerShell, from this Vercel folder, install the database client and set the URL for the local migration. The prompt below hides the connection URL as you paste it.

   ```powershell
   python -m pip install "psycopg[binary]>=3.2,<4"
   $env:DATABASE_URL = python -c "from getpass import getpass; print(getpass('Postgres URL: '))"
   python migrate_sqlite.py "C:\path\to\enquiries.sqlite3"
   Remove-Item Env:DATABASE_URL
   ```

The migration copies accounts, password hashes, enquiries, notes, and import markers. Browser sessions and old invitation codes are excluded. It refuses to overwrite a database that already contains workspace data.

## Deploy to Vercel

1. Push **only the contents of this Vercel folder** to Git, including `.gitignore`, or point Vercel's Root Directory at this folder in a repository that contains only deployment-safe files.
2. In your Vercel project, set the encrypted environment variable **`DATABASE_URL`** for Production. Use the same database you migrated. If you also deploy previews, assign a separate test database or leave the database variable unset for previews.
3. Deploy the project. Open the Vercel URL over HTTPS and sign in with **Bhavani Gaddam**, **Pradeep Kumar**, or your existing administrator email and password. Add a test enquiry, post a note, change the status, and verify those changes survive a redeploy.
4. Connect a custom domain from the Vercel project only after the Vercel URL works. Use a different hostname from the active Hostinger CRM unless you intend to move that hostname to Vercel.

Account registration and password controls are disabled in the hosted UI. To reset a teammate password, set the database URL privately in a terminal and run `python reset_teammate.py "Bhavani Gaddam"` or the equivalent for Pradeep Kumar. This keeps the account and its history, and ends its previous sessions.

Hostinger uses SQLite and this Vercel version uses Postgres. The migration is a snapshot, so changes made after the cutover appear only in the system where they were entered.
