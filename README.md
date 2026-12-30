# မြို့မကျောင်း အာစရိယ စောင့်ရှောက်ရေး Charity Clinic

Version: `v1.2.4` by DrAMZ.

A small, server-rendered Django app for patient registration, visit histories,
prescriptions, and longitudinal lab results. Use fictional data only while
developing.

## Publish an update to GitHub

The working copy uses the `master` branch and the `origin` remote. Before
publishing, inspect and test the changes, then stage only the files you intend
to publish. Do not commit `.env`, `db.sqlite3`, uploaded patient files, or
credentials. The `.gitignore` excludes the local environment and database, but
always review `git status` before committing.

```powershell
cd D:\myo2
git status --short
git diff --check
git diff
git diff --cached
```

After reviewing, stage the intended app changes. `git add -A` stages every
change, including new files and generated demo bundles, so check the status
carefully before continuing:

```powershell
git add -A
git status --short
git diff --cached --check
git diff --cached
```

Commit the reviewed version, create a matching annotated version tag, and push
both the branch and tag:

```powershell
git commit -m "Release v1.2.4: default MyoMa clinic branch" `
  -m "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
git tag -a v1.2.4 -m "MyoMa clinic v1.2.4"
git fetch origin
git status -sb
git push origin master
git push origin v1.2.4
```

If `git status -sb` shows that `master` is behind or has diverged from
`origin/master`, stop and reconcile those remote changes before pushing. The
GitHub repository's separate **About** description is edited on GitHub itself:
open the repository page, use the gear beside **About**, enter the same clinic
name, and save. The dashboard panel and site title are part of the app code;
the GitHub About description is repository metadata.

## Run on Windows

1. Install Python 3.12 or later.
2. One-time setup in PowerShell:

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
   ```

3. To manually launch it later, open PowerShell and run:

   ```powershell
   Set-Location D:\myo2
   .\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
   ```

   Keep that PowerShell window open while using the app. Open
   http://127.0.0.1:8000/ in a browser. Stop the foreground server with
   **Ctrl+C** in that same window. If port 8000 is already in use, choose a
   different port such as `127.0.0.1:8010` and browse to that port.
   `runserver` is for local development and fictional-data demos only; do not
   use it as an internet-facing or production service.

4. Sign in at http://127.0.0.1:8000/accounts/login/ with the account created
   above. The admin is at http://127.0.0.1:8000/admin/. Register and maintain
   doctors from the **Doctors** page; other staff accounts and profiles can be
   added in the admin. Visits only allow active doctor profiles.

## Create ordinary staff logins

1. Sign in to `/admin/` with the superuser created by `createsuperuser`.
2. Under **Users**, choose **Add user** and create an account with its own
   username and password.
3. Open that user's details and leave **Staff status** and **Superuser status**
   unchecked. A user with `is_staff=False` can sign in to the clinic app but
   cannot sign in to Django admin.
4. Under **Staff profiles**, add a profile linked to that user and choose
   Clinic staff for registration/reception staff. Register doctor users from
   the **Doctors** page instead.
5. Give each person their own password and ask them not to share accounts.
   They can update their display name and change their own password from
   **My account** after signing in. Passwords are managed by Django's hashed
   password system; doctors cannot retrieve plaintext passwords.

The **Doctors** page lists doctor profiles and their account status. Clinic
administrators (accounts with Django staff access) can add and edit doctors
there, including creating a separate login for each doctor, updating display
name and email, recording a phone number, deactivating/reactivating access,
and setting a replacement password. Doctor accounts have the Doctor role and
cannot access `/admin/`. Passwords are validated and stored as hashes; the app
never shows a saved password. Each doctor can also update their own display
name and change their password but cannot change their username, role, or
active status.
Existing login accounts without a staff profile appear in an admin-only
section of the Doctors page and can be linked to a doctor. Linking an
administrator account requires explicit confirmation and removes its admin
privileges; an optional replacement password can be set at the same time.
The roster displays active, inactive, and password-not-set states and offers
an edit action to admins for recovery. A usable login requires the account
itself and the doctor profile to both be active.
On new visits, a doctor is automatically attributed to their own account and
sees the doctor name and server-time preview as read-only. The saved visit
records the actual server timestamp. On edits, the original doctor and
recorded timestamp are read-only; the editor and last-updated time are tracked
separately. Clinic-staff profiles may select the active doctor for a visit.

Each patient registration/edit and every visit has a clinic branch:
`MyoMa`, `TRSD`, `SPTT`, `MTA`, `YZN`, `TPH`, `TSP1`, `TSP2`, `NOGH`, `TGH`,
`JICA`, `YGH`, or `ISH`. `MyoMa` is preselected and is used if a branch is
submitted blank. A data migration fills prior blank patient and visit branches
with `MyoMa`; new model records also default to it. A patient's branch is the
registration/service-area tag; each visit has its own branch because a patient
may attend a different service area. Both appear in the patient list and
chart. Demo generators use `MyoMa` unless a branch is explicitly assigned for
a specific historical sample visit.

Clinic users can edit visits dated today. Visits dated before today are
read-only to doctors and other staff; only a Django superuser can open and
save edits to them. The same restriction is enforced on direct requests, not
just by hiding the edit link. Non-superusers cannot record a past-dated visit.
System administrators should use their superuser login for correcting older
history.

Patient search only considers first and last names. It accepts names in either
order (for example, `Zaw Aung` or `Aung Zaw`) and matches partial text
case-insensitively. Patient number, father/guardian, emergency contact, phone,
and email are not searched.

Patient email is optional and may be left blank; when supplied, it is checked
for email format. The database also allows a null email value.

Patient registration/edit includes optional baseline measurements, and each
visit has its own optional measurement fields: weight (kg), height (cm),
systolic/diastolic blood pressure (mmHg), pulse (bpm), temperature (°C),
respiratory rate (/min), and oxygen saturation (%). Leave any measurement
blank when it was not taken; a visit does not copy or overwrite a patient's
registration measurements. The app displays entered values with units and
calculates BMI only when both weight and height are present. BMI is a
calculation, not a diagnosis.

Basic input validation rejects implausible entry ranges (weight 0.1–500 kg,
height 20–250 cm, systolic pressure 20–300 mmHg, diastolic pressure 10–200
mmHg, pulse 1–300 bpm, temperature 25–45 °C, breathing 1–100 per minute,
oxygen saturation 0–100%) and requires diastolic BP to be below systolic BP
when both are entered. These broad bounds catch common typing errors; they
are not clinical normal ranges or medical advice. Clinicians must verify
measurements, units, and interpretation.

The patient browser shows 25 or 50 records per page. It includes numbered page
links in groups of up to 20, one-page Previous/Next controls, and Previous
20/Next 20 jumps for longer lists. Search terms and the selected page size are
preserved while navigating.

New patient numbers use the clinic serial format `MMC-YYYY-NNNNNN` (for
example, `MMC-2026-001234`). Existing patient IDs were converted to this format
without changing patient or visit database keys. Demo charts retain a visible
**DEMO DATA** warning; their IDs use the same serial format so demo records
exercise the presentation and search UI like clinic records.

Currently every authenticated app user can read, register, and edit all patient
records; the staff profile selects which doctors can be attributed to visits
but does not restrict record access. This is a deliberately simple workflow,
not fine-grained authorization. Keep it on a trusted network with users you
trust; add and test permissions before expanding access or using sensitive
records.

## Add fictional demo records

For demonstrations and practice only, generate synthetic patient charts with
one sample visit, two or three monthly historical visits, clearly labeled
example medicines, and fictional lab rows per chart:

```powershell
Set-Location D:\myo2
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_demo_data
```

The default creates 120 demo patients. To keep those and add 999 more (1,119
demo patients total), use `--count 1119`:

```powershell
.\.venv\Scripts\python.exe manage.py seed_demo_data --count 1119 --with-sample-files
```

The command never overwrites existing patient or visit details and can safely
be rerun with the same total. On reruns it fills in any missing monthly demo
history visits for existing demo charts; it adds two or three dated visits
before each chart's original sample visit without duplicating them. Its
synthetic Burmese-style names, varied fictional histories,
and placeholder lab values are for interface/performance demonstrations only,
not real patient data, diagnosis, prescription, reference ranges, or clinical
advice. Phone and email values are unusable placeholders. `--with-sample-files`
adds clearly marked PNG blood-test and radiology **report sheets** (not actual
lab images or X-rays) and a synthetic PDF to the first demo patient.
Use fictional data only in this prototype. Never mix these records with real
patient records for clinical care.

## Monthly fictional 2026 CSV training dataset

The separate monthly dataset builder makes exactly 30 fictional charts for
retired Myanmar school teachers and pensioners, using honorific-style names
such as U and Daw. Their dates of birth make every patient older than 65 on
each scheduled visit. Each chart has visits on the first Sunday of September
6, October 4, November 1, and December 6, 2026. All eight vital-sign fields
(weight, height, blood pressure, pulse, temperature, respiratory rate, and
oxygen saturation) are populated at registration and on every visit with
simulated, plausible-looking values. These fabricated values are for software
testing only, not clinical reference ranges or advice. Each visit has two
medicine-chart placeholders and five fabricated lab rows. The builder writes
separate patient, visit,
medication, lab-result, and attachment-manifest CSV files, plus conspicuously
labeled sample report sheets and a ZIP bundle. Every CSV row includes a
fictional-data notice. The lab values are fabricated examples, not accurate
test results. Medicine rows explicitly say **NOT A PRESCRIPTION** and have no
dispensable dose. The ECG file is a text report layout, not an ECG tracing; the
X-ray file contains no radiograph. These files are not diagnostic and must not
be used for clinical decisions.

Build the CSV bundle without changing the database:

```powershell
Set-Location D:\myo2
.\.venv\Scripts\python.exe manage.py build_monthly_demo_dataset
```

This creates `monthly_demo_dataset_2026_q4_senior_teachers_v1_2_4/` and a matching ZIP.
To import, first preview the bundle:

```powershell
.\.venv\Scripts\python.exe manage.py import_monthly_demo_dataset --folder .\monthly_demo_dataset_2026_q4_senior_teachers_v1_2_4
```

The preview creates nothing. After checking that it reports 30 patients,
120 visits, 240 medicine placeholders, 600 lab rows, and four sample reports,
import it explicitly:

```powershell
.\.venv\Scripts\python.exe manage.py import_monthly_demo_dataset --folder .\monthly_demo_dataset_2026_q4_senior_teachers_v1_2_4 --confirm
```

For an extracted ZIP bundle, point `--folder` at the directory containing
`DATASET_NOTICE.txt` and the CSV files. The importer validates the fictional
markers, row relationships, allowed branches, fixed visit dates, and report
paths. It is repeat-safe, does not overwrite existing matching demo rows, and
refuses to modify a non-demo patient with a colliding marker. When upgrading a
previous import of these exact demo charts, it only fills vital-sign fields
that are still blank; it does not replace existing measurements or clinical
notes. It uses Django's
ORM, attaches the sample report files to the first synthetic chart, and marks
all imported patients as **DEMO DATA** for the existing cleanup command.
This import is intentionally CLI-only; do not make a general-purpose upload
or import action available to clinic staff. Run it as a trusted database
operator after reviewing the preview. To remove the entire imported demo
dataset, back up first and use `remove_demo_data` preview and confirmation as
described above. Do not delete real charts by clinic patient number.

Demo charts are created by the Django management command
`records/management/commands/seed_demo_data.py`, using Django's ORM and the
configured application database. They are not inserted by raw SQLite commands
or SQL. The optional PNG and PDF report sheets are generated locally by that
command as obvious fictional placeholders; no publicly available medical
files, real patient images, or diagnostic scans are downloaded.

To remove all demo patients and their related visits, medicines, results,
attachments, and audit entries before handing the app to a clinic:

```powershell
Set-Location D:\myo2
.\.venv\Scripts\python.exe manage.py remove_demo_data
.\.venv\Scripts\python.exe manage.py remove_demo_data --confirm
```

The first command previews no deletion; the second requires explicit
confirmation and deletes only records marked **DEMO DATA**, plus the uploaded
files linked to those demo records. Non-demo patients are left untouched. The
dedicated `demo_seed_recorder` account remains disabled.

To preview then remove only seeded demo charts numbered 3 and above (sequence
numbers in the synthetic `demo-patient-N@example.invalid` marker, not the
clinic-facing `MMC-YYYY-NNNNNN` patient number), run:

```powershell
.\.venv\Scripts\python.exe manage.py remove_demo_data --from-demo-number 3
.\.venv\Scripts\python.exe manage.py remove_demo_data --from-demo-number 3 --confirm
```

The preview is the safety check; confirm its patient, visit, and file counts
before adding `--confirm`. The selector additionally requires `is_demo=True`
and the exact reserved synthetic email marker. It does not delete ordinary
clinic charts, even when their patient number sorts after a demo chart. No
cleanup was run while preparing these instructions.
Verify cleanup before any handoff:

```powershell
.\.venv\Scripts\python.exe manage.py shell -c "from records.models import Patient; print(Patient.objects.filter(is_demo=True).count())"
```

It should print `0`.

For a local SQLite database, you can check database integrity and foreign-key
constraints without printing patient names:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py shell -c "from django.db import connection; c=connection.cursor(); c.execute('PRAGMA integrity_check'); print('SQLite:', c.fetchone()[0]); connection.check_constraints(); print('Foreign-key constraints: OK')"
.\.venv\Scripts\python.exe manage.py shell -c "from records.models import Patient, Encounter; print({'patients': Patient.objects.count(), 'demo_patients': Patient.objects.filter(is_demo=True).count(), 'visits': Encounter.objects.count()})"
```

`PRAGMA integrity_check` is SQLite-only. For PostgreSQL use
`manage.py check`, `manage.py check --deploy`, the PostgreSQL server health
check, and a tested `pg_dump`/restore instead. Review `manage.py check
--deploy` warnings for the actual HTTPS deployment; do not make HSTS active
for a hostname unless all clinic clients use HTTPS. The Compose Caddy setup
sets HSTS because its app is HTTPS-only.

## Switch between light and dark appearance

Use the **Dark mode** / **Light mode** button in the top bar. The setting is
saved in that browser's local storage, so each tablet or computer can use its
own preference; it does not change clinic records or affect other users.

To stop the development server, return to its PowerShell window and press
**Ctrl+C**. Closing the window also stops it.

## Back up and restore local SQLite data

The SQLite database and uploaded files are separate: `db.sqlite3` contains
record rows, while `media/` contains the uploaded lab attachments. For a
consistent local backup, stop the app first (Ctrl+C in the server terminal),
then copy both, and keep the environment file in a separate encrypted,
access-controlled backup:

```powershell
Set-Location D:\myo2
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$backup = "D:\clinic-backups\$stamp"
New-Item -ItemType Directory -Force $backup
Copy-Item .\db.sqlite3 "$backup\db.sqlite3"
if (Test-Path .\media) { Copy-Item .\media "$backup\media" -Recurse }
```

Also back up `.env` securely; it contains the Django secret key and host
settings. Never email or put the database, uploads, environment files, or
backups in the source-code repository. Encrypt the backup disk, restrict who
can access it, keep another offline/off-site copy, and periodically test a
restore into a separate test folder/database. Restore the database and
matching `media/` snapshot together. Do not copy a live SQLite database with
ordinary `Copy-Item` while the server is writing to it.

Before removing demo records, make this backup and run the preview-only
cleanup command first. The selective `--from-demo-number 3` command above is
for the seeded fictional sequence only; it is not a request to delete all real
charts with a clinic ID greater than 3.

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

## Docker Compose deployment (PostgreSQL + HTTPS)

The included Compose setup runs Django under Gunicorn, PostgreSQL, and Caddy
with an internal TLS certificate authority. Configuration is kept in the
host-side `.env.docker`; PostgreSQL, uploaded files, and Caddy's private
certificate authority use separate persistent host directories, and collected
static files use a separate Docker volume. Do not commit the filled
`.env.docker` file or any data directories.

Install Docker Desktop on Windows/macOS or Docker Engine plus the Compose
plugin on Ubuntu. From the project folder:

```powershell
Copy-Item .env.docker.example .env.docker
python -c "import secrets; print(secrets.token_urlsafe(64))"
python -c "import secrets; print(secrets.token_hex(32))"
```

Use the first generated value for `DJANGO_SECRET_KEY`, the second for
`POSTGRES_PASSWORD`, then set `CLINIC_HOST`, allowed hosts, and
`DJANGO_CSRF_TRUSTED_ORIGINS` to the clinic's DNS name and `https://` origin.
Ensure the host name resolves to the server on tablets (prefer a local DNS
entry). The password generated as hexadecimal can be used in the Compose
database URL without URL-escaping special characters. On Ubuntu, create the
directories configured by `CLINIC_DATABASE_DIR`, `CLINIC_MEDIA_DIR`, and
`CLINIC_CERT_DIR` and grant the containers write access before starting.
Restrict the environment file to the service administrator (for example,
`chmod 600 .env.docker` on Ubuntu; on Windows, use a private account ACL).

Start and inspect the services:

```powershell
docker compose --env-file .env.docker up --build -d
docker compose --env-file .env.docker ps
docker compose --env-file .env.docker logs --tail 100 app db caddy
```

The app runs with `DEBUG=False`, redirects HTTP to HTTPS, and is only exposed
through Caddy on ports 80/443. Caddy uses a private local certificate
authority, so devices must trust its root certificate. After startup, copy the
public root certificate from the Caddy data directory and install it in the
trusted-root store on each clinic tablet/computer:

```powershell
curl.exe -k -I https://clinic.lan/
docker compose --env-file .env.docker cp caddy:/data/caddy/pki/authorities/local/root.crt .\clinic-root.crt
```

The `-k` request is only for first-time certificate bootstrap; do not enter
credentials until the root certificate is trusted. Keep the configured
`CLINIC_CERT_DIR` protected because it contains the private CA key. Open
`https://<CLINIC_HOST>/` after DNS and certificate trust are set up.
Stop/restart without deleting data using:

```powershell
docker compose --env-file .env.docker stop
docker compose --env-file .env.docker start
```

Do **not** use `docker compose down -v` as a routine stop: it removes named
volumes such as collected static assets. Keep the Compose file,
`Caddyfile`, and `.env.docker` separate from the database directory and media
directory. The configured host paths can be moved to another host; update the
path values and restore the matching database and media backup there.

For a database backup while the Docker services are running, create a custom
PostgreSQL dump inside the DB container and copy it out:

```powershell
docker compose --env-file .env.docker exec -T db pg_dump -U patient_history -d patient_history -Fc -f /tmp/clinic.dump
docker compose --env-file .env.docker cp db:/tmp/clinic.dump .\clinic.dump
docker compose --env-file .env.docker exec -T db rm /tmp/clinic.dump
```

After confirming the backup is present and safely stored, stop the app before
copying the configured media directory. Keep database and media backups from
the same backup window; test restores on a separate deployment. PostgreSQL
dumps do not include uploaded media or the Caddy private certificate
authority. Back up `CLINIC_CERT_DIR` too if clients should continue trusting
the same certificate authority; protect its private key like a credential.
Protect all of these backups as confidential patient data.

This container setup is a more maintainable SOHO starting point, not an
enterprise certification or a substitute for operations work. Before real
patient use, configure monitored off-host encrypted backups, restore drills,
OS/container updates, firewall rules, and named administrator accounts. This
application currently grants every authenticated user broad patient record
access; it does not enforce per-branch access or fine-grained read/write
permissions. Complete a privacy/security review and implement the clinic's
required access controls before entering real patient data.
Compose enables one-year HSTS including subdomains because the private Caddy
endpoint is HTTPS-only; do not enable HSTS on a hostname or its subdomains
unless all of them will remain HTTPS-only. HSTS preload is intentionally not
enabled for the private LAN hostname.

Uploads are size-limited and extension-checked, and attachment downloads
require sign-in, but the prototype does not virus-scan uploads or perform
content-based file-type validation. Keep uploads private and have an
administrator review files before sharing them outside the clinic.

## Print a visit summary

On a patient's chart, choose **Print visit** next to a visit. The print page
contains the patient name/number, visit date, available clinical notes,
medication chart, next lab check, and plan/special notes. It omits the doctor
name and record-editor/audit metadata. The browser's print dialog can print
the sheet or save it as PDF. Check that the selected patient is correct and
share printed copies only with the patient's permission and through an
appropriate private channel.

## Debian/Ubuntu server installation

These commands are a starting point for a fresh Debian 12 or Ubuntu 24.04
server. Use a private, access-controlled Linux account, PostgreSQL, Gunicorn,
Nginx, and HTTPS. Do not expose Django's development server. Replace the
repository URL, clinic DNS name, and IP addresses with your own values. For a
private repository, configure GitHub SSH access for the service account before
cloning; never embed an access token in the URL or shell history.

This prototype currently gives every authenticated user broad patient-record
access and is not approved for real clinical records. Keep using fictional
data until a security/privacy review and the required authorization controls
are complete.

### Install packages and prepare the service account

Run as an administrator on the server:

```sh
sudo apt update && sudo apt upgrade -y
sudo apt install -y git python3 python3-venv python3-pip postgresql nginx
sudo adduser --system --group --home /opt/patient-history patienthistory
sudo -u patienthistory git clone YOUR_REPOSITORY_URL /opt/patient-history/app
sudo -u patienthistory python3 -m venv /opt/patient-history/app/.venv
sudo -u patienthistory /opt/patient-history/app/.venv/bin/pip install \
  -r /opt/patient-history/app/requirements.txt
sudo -u postgres createuser --pwprompt patient_history
sudo -u postgres createdb --owner=patient_history patient_history
sudo install -d -o patienthistory -g patienthistory -m 0750 /var/lib/patient-history/media
sudo install -o root -g patienthistory -m 0640 /dev/null /etc/patient-history.env
sudoedit /etc/patient-history.env
```

When `createuser` asks, set a unique database password and keep it in the
protected environment file. Generate a Django secret with:

```sh
sudo -u patienthistory /opt/patient-history/app/.venv/bin/python -c \
  "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Put these settings in `/etc/patient-history.env`. Replace the host and origin.
URL-encode any special characters in the PostgreSQL password before putting
it in `DATABASE_URL`; for simpler URL handling, use a long random hexadecimal
password. Keep this file readable only by root and the service group.

```ini
DJANGO_SECRET_KEY=PASTE_A_PRIVATE_GENERATED_SECRET
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=clinic.example.org,192.168.1.25
DJANGO_CSRF_TRUSTED_ORIGINS=https://clinic.example.org
DJANGO_TIME_ZONE=Asia/Yangon
DJANGO_MEDIA_ROOT=/var/lib/patient-history/media
DJANGO_STATIC_ROOT=/opt/patient-history/app/staticfiles
DATABASE_URL=postgres://patient_history:URL_SAFE_DATABASE_PASSWORD@127.0.0.1:5432/patient_history
```

Make a symlink so Django management commands run manually as the service
account load the same settings. Then prepare the schema, static assets, and
first administrator:

```sh
sudo ln -s /etc/patient-history.env /opt/patient-history/app/.env
sudo chmod 0640 /etc/patient-history.env
cd /opt/patient-history/app
sudo -u patienthistory .venv/bin/python manage.py migrate
sudo -u patienthistory .venv/bin/python manage.py collectstatic --noinput
sudo -u patienthistory .venv/bin/python manage.py createsuperuser
```

### Run Gunicorn with systemd

Create `/etc/systemd/system/patient-history.service`:

```ini
[Unit]
Description=Patient History Django application
Wants=network-online.target
After=network-online.target postgresql.service

[Service]
Type=simple
User=patienthistory
Group=patienthistory
WorkingDirectory=/opt/patient-history/app
EnvironmentFile=/etc/patient-history.env
ExecStart=/opt/patient-history/app/.venv/bin/gunicorn patient_history.wsgi:application --bind 127.0.0.1:8000 --workers 3 --access-logfile - --error-logfile -
Restart=on-failure
RestartSec=5
PrivateTmp=true
UMask=0027

[Install]
WantedBy=multi-user.target
```

Start and inspect the app service:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now patient-history
sudo systemctl status patient-history --no-pager
sudo journalctl -u patient-history -n 100 --no-pager
```

### Configure Nginx and HTTPS

Create `/etc/nginx/sites-available/patient-history` with a temporary HTTP
reverse proxy and static-file route. Nginx must not expose the `media/`
directory:

```nginx
server {
    listen 80;
    server_name clinic.example.org;
    client_max_body_size 11m;

    location /static/ {
        alias /opt/patient-history/app/staticfiles/;
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Enable the site and validate Nginx:

```sh
sudo ln -s /etc/nginx/sites-available/patient-history /etc/nginx/sites-enabled/patient-history
sudo nginx -t
sudo systemctl reload nginx
```

For a public DNS name pointed at this server, obtain a trusted certificate
with Certbot (the server must be reachable on ports 80/443):

```sh
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d clinic.example.org
```

For LAN-only use, use the organization's private CA, configure Nginx with its
certificate and key, and install the CA root as trusted on each clinic device.
Never use plain HTTP to send patient data. Set `DJANGO_ALLOWED_HOSTS` to the
actual DNS name/IP and `DJANGO_CSRF_TRUSTED_ORIGINS` to the matching `https://`
origin. Permit only SSH and HTTPS (and HTTP only if needed for certificate
issuance) in the server firewall. Example for UFW on a LAN server:

```sh
sudo apt install -y ufw
sudo ufw allow OpenSSH
sudo ufw allow from 192.168.1.0/24 to any port 443 proto tcp
sudo ufw enable
sudo ufw status verbose
```

For public Certbot HTTP validation, also allow port 80 while issuing and
renewing the certificate:

```sh
sudo ufw allow 80/tcp
```

Only allow port 80 if the server is intentionally reachable for certificate
validation or HTTP-to-HTTPS redirects. Do not configure router port forwarding
for a LAN-only clinic.

After HTTPS works, check Django's production settings and inspect all warnings:

```sh
cd /opt/patient-history/app
sudo -u patienthistory .venv/bin/python manage.py check --deploy
```

Do not enable HSTS until HTTPS is confirmed for all users and the hostname.
Once confirmed, consider setting `DJANGO_SECURE_HSTS_SECONDS=3600` in the
protected environment file, then restart the app. Test login, logout, static
files, uploads/downloads, and backups using fictional data before sharing
access.

### Routine operation and updates

```sh
sudo systemctl status patient-history --no-pager
sudo journalctl -u patient-history -f
sudo systemctl restart patient-history
```

For an application update, back up PostgreSQL and media first, fetch the
intended release, install any updated requirements, apply migrations, collect
static files, and restart:

```sh
cd /opt/patient-history/app
sudo -u patienthistory git fetch --tags
sudo -u patienthistory git checkout v1.2.4
sudo -u patienthistory .venv/bin/pip install -r requirements.txt
sudo -u patienthistory .venv/bin/python manage.py migrate
sudo -u patienthistory .venv/bin/python manage.py collectstatic --noinput
sudo systemctl restart patient-history
sudo systemctl status patient-history --no-pager
```

Replace `v1.2.4` with the release tag you intend to deploy. Do not run
`git pull` on a production server without first confirming the target release.
Uploaded lab files stay in `/var/lib/patient-history/media` and are delivered
only through authenticated views. Back up PostgreSQL and this media directory
together; keep encrypted, access-controlled off-host copies and test restores.
Never put backups, `.env`, or patient files in Git.

If the service fails to start, check `systemctl status`, `journalctl`, database
availability, file permissions, DNS/host settings, and `manage.py check
--deploy`. A 502 from Nginx usually means Gunicorn is not listening on
`127.0.0.1:8000`; confirm the systemd service before changing firewall rules.
Keep the OS patched, monitor disk space and backups, and have a documented
restore plan. This is deployment guidance, not security certification or
approval for actual clinic records.

SQLite is the development default. To use PostgreSQL, set `DATABASE_URL` in
the protected environment file; Django uses the same models and migrations.
Dates and audit timestamps use the Asia/Yangon time zone by default. Change
`DJANGO_TIME_ZONE` only if the clinic's local IANA zone differs.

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
