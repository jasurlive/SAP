# Workbench ERP

An ERP-style business app built on the django-react template (Django REST + React/Vite). Instead of
hard-coding every business screen, **administrators design their own pages in the browser**. They pick the
fields, the input types and the **validation rules**, and the server applies those rules to every record.

```
back/     Django 6 + DRF API      apps/accounts  users, roles, token login
                                  apps/builder   pages, fields, validators (the rules live in fieldtypes.py)
                                  apps/records   the data: validation, numbering, approval workflow, audit trail
                                  apps/dashboard launchpad numbers
                                  apps/core      health check, /api/meta/, error handling
front/    React 19 + TypeScript   launchpad, record lists/forms, page builder, users, settings
deploy/   nginx.conf, daphne.service (systemd) for a Linux server
```

## What you get

| Area | Features |
| --- | --- |
| **Page builder** (admins) | Create pages (e.g. *Customers*, *Sales orders*), group them in modules, choose an icon, a record number pattern (`SO-{yyyy}-{seq:5}` → `SO-2026-00042`, optionally restarting every year or month), the field that names a record, publish/unpublish. Add, edit, reorder (drag & drop) and delete fields. Live preview to test the form before publishing. |
| **17 field types** | text, long text, email, web address, phone, whole number, decimal/money, date, date+time, checkbox, dropdown, multiple choice, **link to a record on another page** (e.g. order → customer), **person** (a user, e.g. technician; lists filter "assigned to me"), **files / photos** (allow-listed types, checked by content, downloaded only with a login), **calculated** (a formula such as `quantity * product.price`, stored on every save), **summary of linked records** (count / sum / min / max / average of another page's records that link here, with an optional filter: stock on hand from a ledger, repair count and total cost per unit; kept up to date on every change, summaries of summaries included) |
| **Related records** | Every record shows the records on other pages that link to it, with "+ New" that opens their form with the link filled in (order → its lines, unit → its repair cases). |
| **Icons** | Basic set, the whole react-icons library (Lucide, Tabler, Material, Phosphor, Font Awesome 6, … each pack loaded only when used) and your own SVG uploads, cleaned on the server and drawn in the text colour (or keeping their colours). |
| **App templates** | Whole apps as JSON (`back/apps/builder/app_templates/`): workflows, pages, fields, formulas, summaries, rules. Install from *Page builder → App templates* or `python manage.py load_app repair_lab`; everything stays editable. Ships with a **train-parts repair laboratory** (units with lifelong history, repair cases with cost and savings, spare-parts ledger with live stock, tools with calibration, lab expenses). |
| **Conditions and rules** | Per field: *show only when*, *required when*, *read-only when*, written in a small safe expression language (`delivery == "express"`, `total > 1000 and me.role == "member"`, `customer.segment`). Per page: rules that must hold to save (`delivery_date >= order_date`). The server evaluates everything; the form asks it while you type (`records/preview/`), so there is no JavaScript copy of the rules. |
| **Validators** | required, min/max length, regex pattern with your own error message, min/max value, decimal places, earliest/latest date, not in past/future, allowed email domains, min/max choices, must be checked, **unique on this page** (case-insensitive), default values. A "Try it" box in the field editor checks sample values while you configure. |
| **Records** | Search, filters (status, "mine"), sortable columns (numbers sort numerically), pagination, CSV export (Excel-safe), searchable link pickers, per-field error messages, Ctrl+S to save |
| **Workflows** (editable) | Statuses and moves are data, edited in the builder's *Workflow* tab: colour, kind (open / in progress / done / cancelled), who edits or deletes in each status, locked statuses, fields that stay editable; per move: from → to, minimum role, owner only, condition, note required, fields that must be filled, confirmation text. Built in: *Simple* (one status) and *Approval* (draft → submitted → approved / rejected → reopen). Several pages can share a workflow; switching a page with records asks where each status goes. |
| **Audit trail** | Every create, change (field by field: old → new), status move and delete is recorded with who and when; kept after a record is deleted. |
| **Roles** | **admin** (everything, builder, users) · **manager** (edit/delete/approve any record) · **member** (create, edit own open records) · **viewer** (read only) |
| **Data integrity** | Optimistic locking (two people editing → the second gets "reload", no silent overwrite). Writes per page are serialised, so record numbers and unique checks are race-free. Records that others link to can't be deleted. Field key/type are frozen once a page has data. |
| **Production** | daphne (ASGI) behind nginx, SQLite, strict CSP for the SPA, WhiteNoise static files, HTTPS redirect, HSTS, secure cookies, login throttling, JSON-only API in production, structured logs to stdout, health check |

## How the validation works

The backend is the judge. `back/apps/builder/fieldtypes.py` is the one place that defines field types and validators:

1. **The builder UI is generated from it.** `GET /api/builder/schema/` lists each type and the validators it accepts, so a validator you add in Python shows up in the field editor without frontend work.
2. **Field definitions are checked when saved:** a broken regex, min > max, a dropdown without options, or a default that breaks the rules are all refused.
3. **Every record is cleaned and validated on the server** (`apps/records/services.py`): values are normalised (trimmed, emails lower-cased, phones stripped to digits, decimals stored exactly as strings, date-times in UTC), checked against the rules, checked for uniqueness and for links that really exist. Errors come back per field: `{"data": {"email": ["Use an address at acme.com."]}}`.
4. **The browser gives instant feedback** with a mirror of the same rules (`front/src/lib/validate.ts`), but it never decides: the server checks everything again.

### Add your own validator

```python
# back/apps/builder/fieldtypes.py
VALIDATORS["no_weekends"] = {"label": "No weekends", "kind": "bool", "help": "Monday to Friday only."}
TYPES["date"]["validators"].append("no_weekends")

# in run_validators(), date branch:
if v.get("no_weekends") and day.weekday() >= 5:
    raise FieldError("Pick a weekday.")
```

It appears in the page builder at once. Optionally mirror it in `front/src/lib/validate.ts` for instant feedback.

## Run it for development

Needs Python 3.12+ and Node 20.19+.

```bash
./run-app.sh              # Git Bash / macOS / Linux: sets everything up, then http://localhost:1212
```

or by hand:

```bash
cd back
python -m venv .venv && .venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                                   # set SECRET_KEY and ADMIN_PASSWORD
python manage.py migrate
python manage.py create_admin                          # from ADMIN_USERNAME / ADMIN_PASSWORD in .env
python manage.py seed_demo                             # optional: Customers, Products, Sales orders
python manage.py runserver                             # http://localhost:8000

cd ../front
npm install
cp .env.example .env
npm run dev                                            # http://localhost:1212 (proxies /api to :8000)
```

Sign in with the admin from `back/.env` (default `admin` / `change-me-now-2026`; change it under Settings).

Tests and checks:

```bash
cd back && python manage.py test apps                  # 35 API + validation tests
cd front && npm run lint && npm run build              # type check, lint, production bundle
```

## Deploy to a server

nginx serves the React build and proxies `/api` and `/admin` to Django running under **daphne** (ASGI).
The database is SQLite (`back/db.sqlite3`, or the file named by `SQLITE_PATH`). Example for a Linux
server with the code in `/srv/erp`:

```bash
cd /srv/erp/front && npm ci && npm run build      # -> front/dist, served by nginx
cd /srv/erp/back
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env    # DEBUG=False, SECRET_KEY, ALLOWED_HOSTS=erp.example.com,
                        # CSRF_TRUSTED_ORIGINS=https://erp.example.com, FRONTEND_URL=/, ADMIN_PASSWORD
.venv/bin/python manage.py migrate
.venv/bin/python manage.py create_admin
.venv/bin/python manage.py collectstatic --noinput  # -> back/staticfiles, served by nginx
sudo chown -R www-data:www-data /srv/erp/back       # daphne must be able to write the SQLite file and its folder

sudo cp /srv/erp/deploy/daphne.service /etc/systemd/system/erp.service
sudo systemctl daemon-reload && sudo systemctl enable --now erp        # daphne on 127.0.0.1:8000

sudo cp /srv/erp/deploy/nginx.conf /etc/nginx/sites-available/erp     # set your domain
sudo ln -s /etc/nginx/sites-available/erp /etc/nginx/sites-enabled/
sudo certbot certonly --webroot -w /var/www/certbot -d erp.example.com
sudo nginx -t && sudo systemctl reload nginx
```

Everything is one origin, so no CORS is needed. nginx terminates TLS and forwards `X-Forwarded-Proto`; Django
then sets HSTS and secure cookies. It also adds the CSP (`script-src 'self'`) for the SPA.

**Updating.** `git pull`, rebuild the frontend, `pip install -r requirements.txt`, `collectstatic`, then
`sudo systemctl restart erp` (migrations run on start).

**Backups.** The whole application state (pages, fields, records, audit log, users) is the one SQLite file.
Copy it safely while running with `sqlite3 db.sqlite3 ".backup backup.sqlite3"`.

## API

All endpoints need `Authorization: Bearer <token>` except login, health and meta.

```
POST   /api/auth/login/                       {"username", "password"} -> {"token", "expires_in", "user"}
GET    /api/auth/me/        POST /api/auth/change-password/
GET    /api/users/          POST/PATCH (admin)

GET    /api/builder/schema/                   field types, validators, icons
GET    /api/pages/          POST (admin)      GET/PATCH/DELETE /api/pages/<slug>/ (?force=true deletes its records)
POST   /api/pages/<slug>/fields/              POST /api/pages/<slug>/fields/reorder/  {"order": [ids]}
PATCH  /api/fields/<id>/    DELETE /api/fields/<id>/      (refused while expressions or workflows use the field)
GET    /api/pages/<slug>/rules/   POST    PATCH/DELETE /api/rules/<id>/   {"condition", "message", "field_key", "applies_on"}
GET    /api/status-profiles/      POST    GET/PUT/DELETE /api/status-profiles/<key>/   (statuses + transitions as a whole)
POST   /api/builder/check-expression/         {"expression", "page"} -> {"ok", "error", "sample"}
GET    /api/builder/templates/    POST /api/builder/templates/<key>/install/
GET    /api/icons/   POST (multipart "file")   PATCH/DELETE /api/icons/<id>/
POST   /api/pages/<slug>/files/  (multipart "file", "field")   GET /api/files/<id>/      GET /api/people/

GET    /api/pages/<slug>/records/             ?search= &status= &mine=true &field.<key>=v &ordering=-amount &page=
POST   /api/pages/<slug>/records/             {"data": {...}}
GET    /api/pages/<slug>/records/<id>/        PATCH {"data": {...}, "version": 3}   DELETE
POST   /api/pages/<slug>/records/<id>/transition/   {"transition": "approve", "note": "", "version": 3}
POST   /api/pages/<slug>/records/preview/     {"data": {...}, "id"?} -> errors, computed values, hidden / read-only / required
GET    /api/pages/<slug>/records/<id>/history/   GET .../records/<id>/related/
GET    /api/pages/<slug>/records/export/      CSV       GET .../records/lookup/?search=  (link pickers)

GET    /api/dashboard/      GET /api/health/      GET /api/meta/
```

Error shape: `{"detail": "..."}` or `{"field": ["..."]}`; record values: `{"data": {"key": ["..."]}}`.
`409` means a conflict (stale version, something links to it, page has records).

## Security notes

- Passwords: Django's PBKDF2 hashing and validators (8+ chars, not common, not numeric only).
  Login is throttled per IP (`THROTTLE_LOGIN`, default 10/min). The error message doesn't reveal whether a username exists.
- Tokens are signed and expire (`TOKEN_MAX_AGE`, 12 h). They stop working when the password changes or the user is deactivated.
  They're kept in `localStorage`, and the nginx CSP (`script-src 'self'`) keeps injected scripts from running.
- Users are deactivated, never deleted, so the audit trail stays meaningful. Admins can't demote or deactivate themselves.
- Regex patterns are written by admins only, are length-limited, and run against length-limited values.
- CSV exports neutralise spreadsheet formulas (`=`, `+`, `-`, `@`).

## Limits worth knowing

- One record = one row of fields. Line items (several products per order) are modelled as a separate
  page linking back (e.g. *Order lines* → *Sales order*), not as a table inside the form.
- There are no computed fields or cross-field rules ("end date after start date") in the builder yet.
  Add them in `apps/records/services.py` for a specific page if you need them.
- No file uploads, email notifications or per-page permissions. Roles are global.
- The UI text is English. The i18n setup from the template is kept (`front/src/locales/`), so a
  language can be added by translating `en.ts`.

## License

MIT
