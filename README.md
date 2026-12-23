# UniGen Exports · Enquiry Desk

**A private workspace for buyer enquiries and team follow-ups.**

UniGen Exports Enquiry Desk keeps buyer details and conversation history together. Choose an enquiry on the left to view its requirements and team notes on the right.

`PHP 8.2+` · `SQLite` · `Vanilla JavaScript` · `Hostinger Business Web Hosting`

## What the team can do

| Feature | How it works |
| --- | --- |
| **Enquiry overview** | See company, buyer, contact details, product, quantity, city, and status. New enquiries appear first. |
| **Add and edit** | Create buyer requests and update their details from the enquiry thread. |
| **Team notes** | Keep follow-ups in one thread, with the author and timestamp above each note. |
| **Active and Closed** | Change status from the enquiry header. Closed enquiries are marked in red. |
| **Search and filter** | Find enquiries by buyer, company, product, or contact details, and filter by status. |
| **Team access** | Sign in with an existing account. Password resets are handled privately from the server terminal. |

## Project layout

| Path | Purpose |
| --- | --- |
| `public_html/` | Browser interface, stylesheet, JavaScript, and PHP API. Deploy these files to the enquiry subdomain's document root. |
| `prepare/prepare_hostinger.py` | Copies the local SQLite database into a fresh deployment folder and prepares it for the PHP app. |
| `prepare/app.py` | Local Python app and database migration helpers. |
| `prepare/reset-password.php` | Server-terminal password reset script. Keep the deployed copy beside the private database. |
| `prepare/indiamart-leads.json` | Private import data supplied separately. Keep it out of Git and the public web folder. |

## Deploy on Hostinger

### 1. Prepare the existing data

Use Python 3.10 or later on the computer that holds the local database. Place the private IndiaMART import file in `prepare/`, then run this from the repository root with the actual path to your database:

```cmd
python prepare\prepare_hostinger.py "C:\path\to\enquiries.sqlite3"
```

The script creates a fresh `unigen-private/` directory, copies across existing accounts, enquiries, and notes, and imports any missing leads from the supplied data. Team members sign in again after migration. The original database stays in place. For a test migration without real leads, use an empty JSON array (`[]`) as the private import file and a test database.

### 2. Create and configure the site

1. In Hostinger hPanel, open **Websites → Add Website → Custom PHP/HTML**. Use **`enquiries.unigenexports.in`** as a separate site on the existing Business plan.
2. In that site's **PHP Configuration**, use PHP 8.2 or later and enable `pdo_sqlite` and `mbstring`. Confirm HTTPS is active.
3. Upload the contents of `public_html/`, including `.htaccess`, to the subdomain's document root.
4. Upload the generated `unigen-private/` folder beside the document root. The PHP process needs permission to write to the database and its directory.

```text
enquiries.unigenexports.in/
├── public_html/
│   ├── .htaccess
│   ├── api.php
│   ├── app.js
│   ├── index.html
│   └── style.css
└── unigen-private/
    ├── enquiries.sqlite3
    └── reset-password.php
```

### 3. Check the deployment

- Sign in with an existing account and confirm the expected enquiries and notes appear.
- Add a test enquiry and confirm it appears first. Switch it to **Closed** and check the red badge and activity history.
- Sign out and confirm that the enquiry API requires sign-in.
- Back up the hosted database privately before making future upgrades. Once the team starts using the hosted app, use its database as the source for backups.

## Keep private data out of Git

Commit the application code and documentation. Add these patterns to your repository's `.gitignore` **before** staging files:

```gitignore
*.sqlite3
*.sqlite3-*
*.db
*.db-*
unigen-private/
indiamart-leads.json
IndiaMART Leads.xlsx
.env
.env.*
__pycache__/
```

Run `git status --short` before your first commit. Review any staged archives as well, since deployment ZIPs can contain private import data.
