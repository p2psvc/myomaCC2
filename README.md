# Patient History (development prototype)

A small, server-rendered Django app for patient registration, visit histories,
prescriptions, and longitudinal lab results. Use fictional data only while
developing.

## Run on Windows

1. Install Python 3.12 or later.
2. In PowerShell, change to this folder and create a virtual environment:

   ```powershell
   cd D:\myo2
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   Copy-Item .env.example .env
   # Edit .env: use a private random key and replace the sample LAN IP,
   # or remove the LAN IP entries if serving only this computer.
   python manage.py migrate
   python manage.py createsuperuser
   python manage.py runserver
   ```

3. Sign in at http://127.0.0.1:8000/accounts/login/ with the account created
   above. The admin is at http://127.0.0.1:8000/admin/. In admin, add a
   separate user account for each doctor or staff member, then add a
   **Staff profile** linked to that account. Set doctors to the Doctor role;
   visits only allow active doctor profiles.

## Create ordinary staff logins

1. Sign in to `/admin/` with the superuser created by `createsuperuser`.
2. Under **Users**, choose **Add user** and create an account with its own
   username and password.
3. Open that user's details and leave **Staff status** and **Superuser status**
   unchecked. A user with `is_staff=False` can sign in to the clinic app but
   cannot sign in to Django admin.
4. Under **Staff profiles**, add a profile linked to that user. Choose Doctor
   for clinicians; choose Clinic staff for registration/reception staff.
5. Give each person their own password and ask them not to share accounts.

Currently every authenticated app user can read, register, and edit all patient
records; the staff profile selects which doctors can be attributed to visits
but does not restrict record access. This is a deliberately simple workflow,
not fine-grained authorization. Keep it on a trusted network with users you
trust; add and test permissions before expanding access or using sensitive
records.

To stop the development server, return to its PowerShell window and press
**Ctrl+C**. Closing the window also stops it.

## Try from tablets on a private LAN

The app can run on an Apple silicon Mac or Windows computer; use the same
Python/Django code. On the host computer, create a virtual environment, install
`requirements.txt`, migrate, and create an administrator as above. Set the
clinic's actual LAN IP in `.env` under both `DJANGO_ALLOWED_HOSTS` and
`DJANGO_CSRF_TRUSTED_ORIGINS` (including the `http://` scheme and port for the
CSRF origin). On macOS, find the current Wi-Fi address with
`ipconfig getifaddr en0`. Start a **development/demo-only** LAN server with:

```sh
python manage.py runserver 0.0.0.0:8000
```

On tablets on the same trusted Wi-Fi network, open
`http://HOST-LAN-IP:8000/` (replace `HOST-LAN-IP` with the host's address).
Allow incoming connections to port 8000 only on the private network in the
host firewall; do not enable router port forwarding. The development server
is not hardened, traffic is not encrypted, and `DEBUG=True` is not safe for a
production or untrusted network. Use fictional data only for this LAN demo.
Real multi-user deployment needs HTTPS, `DEBUG=False`, a production server,
PostgreSQL, private protected file storage, role-based authorization, tested
backups, and a security/privacy review. The SQLite default is suitable for
local development, not the recommended shared multi-user clinic database.

## Ubuntu desktop server

An 8th-generation Core i7, 32 GB RAM, and NVMe storage should be more than
adequate for a few thousand patient records and a small clinic team. The M3 Air
is a newer, efficient laptop CPU and may be faster for some individual tasks;
actual request speed depends more on database, concurrent users, storage, and
network than the model name. Both should handle this app comfortably at the
stated scale; benchmark with realistic *fictional* data if exact performance
matters. The Ubuntu desktop is a more natural always-on host. Keep it updated
and on a UPS if possible; use the SATA SSD for a separate, encrypted backup,
not as the only copy.

For a real always-on deployment, do **not** expose Django's development server.
Use PostgreSQL and Gunicorn behind Nginx with HTTPS. A domain with a trusted
certificate is easiest; for LAN-only service, issue a certificate from a
private certificate authority and install/trust that CA on the tablets. Do
not send patient data over plain HTTP. Example Ubuntu setup (replace paths,
hostnames, passwords, and repository URL for your environment):

```sh
sudo apt update
sudo apt install python3-venv python3-pip postgresql nginx git
sudo adduser --system --group --home /opt/patient-history patienthistory
sudo -u patienthistory git clone PRIVATE_REPOSITORY_URL /opt/patient-history/app
cd /opt/patient-history/app
sudo -u patienthistory python3 -m venv .venv
sudo -u patienthistory .venv/bin/pip install -r requirements.txt
sudo -u postgres createuser --pwprompt patient_history
sudo -u postgres createdb --owner=patient_history patient_history
sudo install -o root -g patienthistory -m 640 /dev/null /etc/patient-history.env
sudoedit /etc/patient-history.env
sudo ln -s /etc/patient-history.env /opt/patient-history/app/.env
```

Put these settings in `/etc/patient-history.env`, using a generated Django
secret key and a database password URL-encoded if it contains special
characters:

```ini
DJANGO_SECRET_KEY=GENERATE_A_PRIVATE_RANDOM_SECRET
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=clinic.example.org
DJANGO_CSRF_TRUSTED_ORIGINS=https://clinic.example.org
DJANGO_TIME_ZONE=Asia/Yangon
DATABASE_URL=postgres://patient_history:URL_SAFE_DATABASE_PASSWORD@127.0.0.1:5432/patient_history
```

The protected `.env` symlink lets Django's settings load the same environment
for manual management commands; systemd also reads the protected environment
file directly. Prepare the schema, static assets, and first administrator:

```sh
sudo -u patienthistory .venv/bin/python manage.py migrate
sudo -u patienthistory .venv/bin/python manage.py collectstatic --noinput
sudo -u patienthistory .venv/bin/python manage.py createsuperuser
```

Create `/etc/systemd/system/patient-history.service`:

```ini
[Unit]
Description=Patient History Django application
After=network.target postgresql.service

[Service]
User=patienthistory
Group=patienthistory
WorkingDirectory=/opt/patient-history/app
EnvironmentFile=/etc/patient-history.env
ExecStart=/opt/patient-history/app/.venv/bin/gunicorn patient_history.wsgi:application --bind 127.0.0.1:8000 --workers 3
Restart=on-failure
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

Configure Nginx to serve `/static/` from
`/opt/patient-history/app/staticfiles/` and proxy other requests to
`http://127.0.0.1:8000`, forwarding the `Host`, `X-Forwarded-For`, and
`X-Forwarded-Proto` headers. Add a valid HTTPS certificate and restrict
firewall access to the clinic LAN before enabling access. Then start the
service:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now patient-history
sudo systemctl status patient-history
```

The uploaded lab files remain in the app's `media/` folder and are downloaded
through authenticated views; do not configure Nginx to expose `media/` as a
public directory. Set up automated encrypted PostgreSQL **and** media backups
to the separate SSD, retain another offline/off-site copy, and regularly test
restores. A deployment on an office desktop still needs an administrator for
OS updates, monitoring, firewall/TLS, and backup recovery. This example is
deployment guidance, not a security certification; get a professional review
before entering real patient records.

SQLite is the development default. To use PostgreSQL, set `DATABASE_URL` in
`.env` to a PostgreSQL URL; the app uses the same Django models and migrations.
Dates and audit timestamps use the Asia/Yangon time zone by default. Set
`DJANGO_TIME_ZONE` to the clinic's local IANA time zone if it differs.

## Lab spreadsheet format

Upload a `.csv` or `.xlsx` from a patient's record. Put these column headers
in the first row: `test_name`, `value`, `unit`, `reference_range`, and
`collected_at` (optional; use `YYYY-MM-DD`). Each subsequent non-empty row
creates one result. Lab image files can be uploaded as attachments and are
kept behind authenticated download views.

## Important limitations

This is a development prototype, not a production-ready medical-record
system. Do not enter real patient data. Before any clinical use, arrange a
security and privacy review, enforce HTTPS, configure secure secret keys and
production settings, use a properly managed database and private file storage,
define and test role-based permissions and audit retention, and test encrypted
backups and restores. The prototype records which signed-in user registered or
edited patient/visit records and captures changed field names, but this is not
a tamper-resistant or complete clinical audit system. Confirm applicable
healthcare privacy and retention requirements with your organization.

## Private source-code backup

The project ignores `.env`, the SQLite database, uploaded files, and the Python
virtual environment. Keep those out of Git: source-code repositories are not
for patient records, credentials, or backups. To use a private GitHub backup,
create an empty **private** repository under your own account. Then in
PowerShell:

```powershell
Set-Location D:\myo2
git init
git add .
git status
# Confirm .env, db.sqlite3, media, and .venv are not staged.
git commit -m "Initial patient history app"
git remote add origin YOUR-PRIVATE-REPOSITORY-URL
git push -u origin HEAD
```

Protect the account with MFA and never put a password or access token in a
remote URL. To deploy the source on a Mac or another server, clone the private
repository there, create a fresh environment file and virtual environment,
install dependencies, configure its database and private uploads storage, and
run migrations. Git does **not** transfer the database, uploaded files, or
secrets; if records ever exist, move them only through a separate, encrypted,
access-controlled backup/restore process. For a fully local source-code
alternative, use Git on an encrypted disk and keep a separate encrypted
backup.
