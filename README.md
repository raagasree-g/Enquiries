# UniGen Exports Enquiries

A shared enquiry tracker with an overview on the left and the selected buyer requirement and team notes on the right. On narrow screens, use **Overview** to return from a thread to the list.

## Run locally

1. Extract the archive and open a terminal in the `unigen-enquiries` folder.
2. Run `python app.py` with Python 3.10 or newer. On systems where Python 3 is named `python3`, use `python3 app.py`.
3. Open [http://127.0.0.1:8000](http://127.0.0.1:8000) and create the first administrator account. Use the optional sample data checkbox if you want to explore the layout with example enquiries.

No packages need to be installed. The app stores accounts, enquiries and notes in `enquiries.sqlite3` beside the Python file by default. Keep that directory private and writable, or set `UNIGEN_DB` to a writable database path. Back up the database with SQLite’s backup facility or copy it after the server has stopped.

## Use the workspace

- **Add enquiry** opens a form for the company, buyer, email, product, quantity, city and buyer requirement. Saving opens the new enquiry and marks it Active.
- Search the overview or use the Active and Closed filters. Open an enquiry to see its notes. Use the Enquiry status menu next to the company name to switch between Active and Closed.
- The overview shows newly added enquiries first. Posting notes, editing details, and changing status leave that order in place.
- Open an enquiry and choose **Edit details** to change the overview fields or buyer requirement. The changes appear in the overview and the thread records who made the update.
- **Post note** saves the current account as the author and records the server time. The browser displays the weekday, date, year, time and time zone. Open views refresh approximately every eight seconds.
- Open your profile to change your display name. Existing notes linked to your profile display your current name.
- The administrator can generate an invitation code from their profile. Each teammate opens the same workspace URL, chooses **Join the workspace**, and enters their code. Codes expire after seven days and can be used once.

## Create fixed logins for Bhavani Gaddam and Pradeep Kumar

Keep `enquiries.sqlite3` beside the updated app. Set up the first administrator account before creating these accounts. Run the following in your `unigen-enquiries` folder using Windows Command Prompt:

```cmd
py app.py --add-teammate "Bhavani Gaddam"
py app.py --add-teammate "Pradeep Kumar"
```

Each command prompts you to enter and confirm a password of at least 12 characters. Give each teammate their own password privately. The usernames are `Bhavani Gaddam` and `Pradeep Kumar`. If the shorter usernames were already created, use the full names with the existing passwords. The app records notes under their respective profiles, and existing administrator and email accounts keep working.

Start with `py app.py` for local access. For hosted access with these app logins, use an HTTPS reverse proxy and run `py app.py --secure-cookie` behind it. Keep the backend port private. The hosting mode in the next section uses organization identity independently of these app usernames.

## Host for your team without the app login

Use the `--hosted-team` option for the hosted copy. The app then uses your hosting gateway's verified identity and checks each request against your approved email list. The login, invitation, and sign-out screens inside the app are disabled in this mode.

1. Configure an HTTPS identity gateway or reverse proxy on the same machine. Require your team's existing organization sign-in and forward requests to `http://127.0.0.1:8000`.
2. Configure the gateway to discard any incoming `X-UniGen-User-Email` header and set it from the authenticated user's verified email. Do not allow clients to supply that value. Keep port 8000 private and use the HTTPS gateway URL for team access.
3. Set `UNIGEN_TEAM_EMAILS` to the comma-separated work emails that can access the app. For example, in Windows Command Prompt:

   ```cmd
   set UNIGEN_TEAM_EMAILS=raaga@example.com,teammate@example.com
   py app.py --hosted-team
   ```

   On Linux or macOS:

   ```sh
   UNIGEN_TEAM_EMAILS=raaga@example.com,teammate@example.com python3 app.py --hosted-team
   ```

4. Open the gateway URL with an approved account. Check that an unapproved account is refused before sharing the URL. Update the email list and restart the app when team membership changes.

Keep your existing `enquiries.sqlite3` when upgrading. An approved email already in the database keeps its profile and note history. A new teammate gets a profile automatically and can set their display name in the profile menu. Use the gateway or your organization account to sign out. Run one application instance against the persistent database.

## Reset a teammate password from the terminal

Use the terminal on the computer that holds the active database. Run only the command for the account you want to change:

```cmd
python app.py --reset-teammate-password "Bhavani Gaddam"
python app.py --reset-teammate-password "Pradeep Kumar"
```

Enter and confirm the new password at the hidden prompts. The reset signs out that account's existing sessions. On the VPS described below, run the command as the service user from the app directory. For example:

```sh
cd /opt/unigen-enquiries
sudo -u unigen python3 app.py --reset-teammate-password "Bhavani Gaddam"
```

## Deploy these app logins on Hostinger VPS

This Python app uses a Hostinger VPS. Choose an Ubuntu VPS with Python 3.10 or later. The commands below assume Ubuntu 24.04, SSH access, and a domain or subdomain you control.

1. Stop the Windows app before moving its database. Upload the extracted app files and your existing `enquiries.sqlite3` over SSH to the VPS. Create the administrator and both teammate accounts locally first if you are starting without a database. Create a dedicated service user and install the files in a private directory. Run these on the VPS, replacing the source directory with the location of your uploaded files:

   ```sh
   sudo apt update
   sudo apt install python3 nginx certbot python3-certbot-nginx
   sudo useradd --system --no-create-home --shell /usr/sbin/nologin unigen
   sudo install -d -m 0750 -o unigen -g unigen /opt/unigen-enquiries
   sudo install -m 0640 -o unigen -g unigen /path/to/uploaded/unigen-enquiries/{app.py,app.js,index.html,style.css,indiamart-leads.json,enquiries.sqlite3} /opt/unigen-enquiries/
   ```

2. Create `/etc/systemd/system/unigen-enquiries.service` on the VPS:

   ```ini
   [Unit]
   Description=UniGen Exports Enquiries
   After=network.target

   [Service]
   User=unigen
   Group=unigen
   WorkingDirectory=/opt/unigen-enquiries
   ExecStart=/usr/bin/python3 /opt/unigen-enquiries/app.py --secure-cookie
   Restart=on-failure
   UMask=0077
   NoNewPrivileges=true

   [Install]
   WantedBy=multi-user.target
   ```

   Enable it with `sudo systemctl daemon-reload` followed by `sudo systemctl enable --now unigen-enquiries`.

3. Point your subdomain's DNS A record to the VPS public IP. Keep port 8000 private. Allow HTTP and HTTPS to reach Nginx, and retain your SSH access. Replace `enquiries.example.com` with your subdomain in `/etc/nginx/sites-available/unigen-enquiries`:

   ```nginx
   limit_req_zone $binary_remote_addr zone=unigen_auth:10m rate=6r/m;

   server {
       listen 80;
       server_name enquiries.example.com;
       client_max_body_size 64k;

       location = /api/login {
           limit_req zone=unigen_auth burst=8 nodelay;
           limit_req_status 429;
           proxy_pass http://127.0.0.1:8000;
       }

       location / {
           proxy_pass http://127.0.0.1:8000;
       }
   }
   ```

4. Enable the Nginx site and issue its certificate. Share the workspace URL after HTTPS is working:

   ```sh
   sudo ln -s /etc/nginx/sites-available/unigen-enquiries /etc/nginx/sites-enabled/
   sudo nginx -t
   sudo systemctl reload nginx
   sudo certbot --nginx --redirect -d enquiries.example.com
   ```

5. Open the HTTPS URL in a private browser window. Verify the enquiry API requires login and both teammates can sign in. Keep a private backup of `enquiries.sqlite3`. Any newer data entered on the VPS lives in its database, so preserve that copy during upgrades.

## IndiaMART leads

Keep your existing `enquiries.sqlite3` and update the app files, including the bundled `indiamart-leads.json`. The JSON contains buyer contact details. Keep it in the app directory and out of any public web folder.

Restart with `python app.py`. The app automatically adds any missing rows from the IndiaMART bundle to your existing database. On a new installation, it imports after you create your workspace account. The terminal shows how many leads were newly added and how many were already imported. Use **All** in the overview to show every enquiry. Open a lead to see its imported follow-ups.

The workbook contains 18 leads and 36 follow-up notes. Missing values stay blank. Imported enquiries start Active because the sheet has no dedicated status column. Imported notes are labeled **IndiaMART import** and show the import time because the sheet has no note dates or authors. Restarting preserves previous imports, lead edits, and existing enquiries, including any sample enquiries with notes.

On your VPS, upload the updated files beside the active database and restart with `sudo systemctl restart unigen-enquiries`. To run the import explicitly on Windows, use `python app.py --import-indiamart` from the app folder.
