# Workbench ERP

ERP-style app on Django REST + React/Vite.
Admins build pages, fields and rules in the browser. The server checks every record.

```
back/     Django + DRF
  apps/accounts    users, roles, login
  apps/builder     pages, fields, validators (rules in fieldtypes.py)
  apps/records     records: validation, numbering, workflow, audit trail
  apps/dashboard   launchpad numbers
  apps/core        health, /api/meta/, errors
front/    React + TypeScript
run-app.sh                local testing
install-linux.sh          Linux server: install and update
uninstall-linux.sh        Linux server: remove the install
back/sqlite2postgres.sh   move SQLite data to PostgreSQL
```

## Features

- **Page builder:** pages, modules, icons, record numbers (`SO-{yyyy}-{seq:5}`), drag & drop fields, live preview.
- **17 field types:** text, number, money, date, dropdown, link to another page, person, files, calculated, summary of linked records, and more.
- **Pages inside pages:** any page can sit inside another, as deep as needed (`Warehouse › Stock › Bins › …`). Sidebar, builder and menu order show the tree; a page lists its sub-pages.
- **Records inside records:** mark a link field as the page's *parent link* and its records belong to the linked record (order lines in an order, steps in a task …). The parent shows them as a table with **+ Add**, children show breadcrumbs, deleting a parent deletes everything inside it. A parent link to the same page nests records without limit (tasks and sub-tasks). Stored in an indexed `Record.parent` column, so it stays fast on large databases.
- **Related records:** each record lists the records that link to it.
- **Icons:** react-icons packs and your own SVGs.
- **App templates:** whole apps as JSON (`back/apps/builder/app_templates/`). Ships with a repair lab app.
- **Conditions and rules:** show / required / read-only when, and page rules like `delivery_date >= order_date`. Checked on the server.
- **Validators:** required, length, regex, min/max, dates, email domains, unique, defaults.
- **Records:** search, filters, sorting, paging, CSV export, Ctrl+S to save.
- **Workflows:** statuses and moves are editable data. Built in: Simple and Approval.
- **Audit trail:** every change, with who and when.
- **Roles:** admin, manager, member, viewer.
- **Data safety:** no silent overwrites, race-free numbering, linked records can't be deleted.
- **Production:** daphne + nginx, SQLite or PostgreSQL, CSP, HTTPS, HSTS, login throttling.

## Validation

`back/apps/builder/fieldtypes.py` defines all field types and validators.

1. The builder UI is built from it (`GET /api/builder/schema/`).
2. Field settings are checked on save.
3. Every record is cleaned and checked on the server (`apps/records/services.py`).
4. The browser mirrors the rules for quick feedback (`front/src/lib/validate.ts`). The server decides.

Add a validator:

```python
# back/apps/builder/fieldtypes.py
VALIDATORS["no_weekends"] = {"label": "No weekends", "kind": "bool", "help": "Monday to Friday only."}
TYPES["date"]["validators"].append("no_weekends")

# in run_validators(), date branch:
if v.get("no_weekends") and day.weekday() >= 5:
    raise FieldError("Pick a weekday.")
```

## Run locally

Needs Python 3.12+ and Node 20.19+.

```bash
cp back/.env.example back/.env     # set SECRET_KEY, ADMIN_PASSWORD, BACKEND_PORT, FRONTEND_PORT
cp front/.env.example front/.env
./run-app.sh                       # or: ./run-app.sh back | front
```

For local testing only. First run installs everything and creates the administrator; it starts with no pages, you build your own in the page builder. Ctrl+C stops everything.

By hand:

```bash
cd back
python -m venv .venv && .venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py create_admin                          # from ADMIN_* in .env
python manage.py runserver                             # http://localhost:BACKEND_PORT

cd ../front
npm install
npm run dev                                            # http://localhost:FRONTEND_PORT
```

Sign in with `ADMIN_USERNAME` / `ADMIN_PASSWORD` from `back/.env`.

Tests:

```bash
cd back && python manage.py test apps
cd front && npm run lint && npm run build
```

## Install on a Linux server

```bash
git clone <repo> && cd sap-fullstack
cp back/.env.example back/.env     # production values
sudo bash install-linux.sh         # asks name, description, domain
```

- Backend: daphne on `127.0.0.1:BACKEND_PORT`
- Frontend: nginx on `FRONTEND_PORT`, https unless `HTTPS=False`
- Run again to update. `RECONFIGURE=1` to change the answers.
- Keeps `back/.env`, the database and `back/uploads`.

Remove it (e.g. for a fresh install): `sudo bash uninstall-linux.sh`.
The name comes from `.install.env`, else from the `<name>-backend` systemd unit that points at this repo, else it asks (`NAME=` to give it).
Keeps `back/.env`, the database and `back/uploads`; `PURGE=1` deletes them too (a PostgreSQL database is never dropped).

**Backups:** the database plus `back/uploads`.
SQLite: `sqlite3 db.sqlite3 ".backup backup.sqlite3"`. PostgreSQL: `pg_dump`.

## Database

- `PGHOST` empty: SQLite (`back/db.sqlite3` or `SQLITE_PATH`)
- `PGHOST` set: PostgreSQL (`PG*` values in `back/.env`)

Move SQLite data to PostgreSQL:

```bash
back/sqlite2postgres.sh           # FORCE=1 to overwrite existing data
```

On the server, then run `sudo systemctl restart <name>-backend`.

## API

All endpoints need `Authorization: Bearer <token>`, except login, health and meta.

```
POST   /api/auth/login/                       {"username", "password"} -> {"token", "expires_in", "user"}
GET    /api/auth/me/        POST /api/auth/change-password/
GET    /api/users/          POST/PATCH (admin)

GET    /api/builder/schema/                   field types, validators, icons
GET    /api/pages/          POST (admin)      GET/PATCH/DELETE /api/pages/<slug>/ (?force=true deletes its records)
POST   /api/pages/<slug>/fields/              POST /api/pages/<slug>/fields/reorder/  {"order": [ids]}
PATCH  /api/fields/<id>/    DELETE /api/fields/<id>/
GET    /api/pages/<slug>/rules/   POST    PATCH/DELETE /api/rules/<id>/
GET    /api/status-profiles/      POST    GET/PUT/DELETE /api/status-profiles/<key>/
POST   /api/builder/check-expression/         {"expression", "page"} -> {"ok", "error", "sample"}
GET    /api/builder/templates/    POST /api/builder/templates/<key>/install/
GET    /api/icons/   POST (multipart "file")   PATCH/DELETE /api/icons/<id>/
POST   /api/pages/<slug>/files/  (multipart "file", "field")   GET /api/files/<id>/      GET /api/people/

GET    /api/pages/<slug>/records/             ?search= &status= &mine=true &field.<key>=v &ordering=-amount &page=
POST   /api/pages/<slug>/records/             {"data": {...}}
GET    /api/pages/<slug>/records/<id>/        PATCH {"data": {...}, "version": 3}   DELETE
POST   /api/pages/<slug>/records/<id>/transition/   {"transition": "approve", "note": "", "version": 3}
POST   /api/pages/<slug>/records/preview/     {"data": {...}, "id"?}
GET    /api/pages/<slug>/records/<id>/history/   GET .../records/<id>/related/
GET    /api/pages/<slug>/records/export/      CSV       GET .../records/lookup/?search=

GET    /api/dashboard/      GET /api/health/      GET /api/meta/
```

Errors: `{"detail": "..."}` or `{"field": ["..."]}`. Record values: `{"data": {"key": ["..."]}}`.
`409` = conflict (old version, linked records, page has records).

## Security

- Django password hashing and validators. Login throttled per IP (`THROTTLE_LOGIN`, default 10/min).
- Tokens are signed and expire (`TOKEN_MAX_AGE`, 12 h). They stop working after a password change.
- Users are deactivated, never deleted. Admins can't demote themselves.
- Regex patterns: admins only, length-limited.
- CSV exports block spreadsheet formulas.

## Limits

- Line items are a separate page that links back (e.g. *Order lines* → *Sales order*).
- No email notifications. No per-page permissions: roles are global.
- UI is English. Add a language by translating `front/src/locales/en.ts`.

## License

MIT
