# Recipe and Smart Pantry Platform

A responsive web application where users track home food inventory as individual pantry lots (with quantities, storage locations, and expiration dates), match available ingredients to recipes, build shopping lists from shortages, confirm purchases into stock, and record consumption history.

The application uses Python and Flask with server-rendered Jinja templates, MySQL 8 (InnoDB), handwritten parameterized SQL via `mysqlclient` (no ORM), Argon2id password hashing, signed JWT `HttpOnly` cookie sessions with CSRF protection, Bulma CSS, and project-specific CSS/JavaScript.

## Project Structure

```text
.
├── manage.py                  # CLI entrypoint (migrations, seeding, benchmarks, dev server)
├── smart_pantry/
│   ├── __init__.py            # Exports create_app()
│   ├── __main__.py            # `python -m smart_pantry` entrypoint
│   ├── app.py                 # Flask application factory & blueprint wiring
│   ├── benchmark.py           # p95 latency benchmark & MySQL EXPLAIN analyzer
│   ├── config.py              # Environment-backed Config & TestConfig
│   ├── seed_data.py           # Curated units, ingredients, and dietary tags
│   ├── seed_generator.py      # Fixed-seed functional & benchmark dataset generator
│   ├── core/                  # Database lifecycle, security, errors, UUIDv7, migrations
│   ├── models/                # Domain dataclasses & input validators
│   ├── repositories/          # Handwritten parameterized raw-SQL queries
│   ├── services/              # Transactional business workflows
│   └── controllers/           # Flask blueprints & HTTP handlers
├── migrations/                # Numbered raw-SQL .up.sql / .down.sql scripts
├── templates/                 # Jinja2 HTML templates (Bulma + shared macros)
├── static/                    # Project CSS & JavaScript
├── tests/                     # Offline unit/contract tests & live MySQL integration tests
└── docs/                      # Canonical .docx specs, architecture, plan, and data model
```

## Design Documents

- [Project proposal (canonical)](docs/BBF302E_Project_Proposal.docx)
- [Milestone 2 data model (canonical)](docs/BBF302E_Milestone2.docx)
- [MVC architectural design](docs/MVC_Architectural_Design.md)
- [Database implementation contract](docs/Database_Implementation.md)
- [Project charter](docs/Charter.md)
- [Project plan](docs/Project_Plan.md)
- [Requirements specification](docs/Requirements_Specification.md)
- [User stories](docs/User_Stories.md) & [Gherkin acceptance criteria](docs/gherking.md)

## Local Setup & Database Migrations

The schema targets **MySQL 8.0.16 or newer** (8.4 recommended). Create an empty database and local application user:

```sql
CREATE DATABASE IF NOT EXISTS smart_pantry
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;

CREATE USER IF NOT EXISTS 'smart_pantry_app'@'127.0.0.1' IDENTIFIED BY 'choose-a-local-password';
GRANT ALL PRIVILEGES ON smart_pantry.* TO 'smart_pantry_app'@'127.0.0.1';
FLUSH PRIVILEGES;
```

Create your virtual environment, install dependencies, configure `.env` (never commit `.env`), and apply the numbered raw-SQL migrations:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and set DB_PASSWORD (and a strong SECRET_KEY outside local dev)

python manage.py db status
python manage.py db upgrade
python manage.py db verify
```

Generate and load the fixed-seed functional dataset (14 tables) or benchmark fixtures:

```powershell
python manage.py seed verify-dry-run
python manage.py seed functional --reset
python manage.py seed benchmark-pantry --rows 100000
python manage.py seed benchmark-recipes --lines 50000
```

Measure pantry search/expiration/aggregation latency (NFR-04: p95 < 500 ms), paginated Q-03 recipe matching (NFR-05: p95 < 1000 ms), and inspect MySQL `EXPLAIN` plans:

```powershell
python manage.py benchmark pantry --requests 100 --warmup 10
python manage.py benchmark recipes --requests 100 --warmup 10
python manage.py benchmark all --requests 100 --warmup 10 --output benchmark_report.md
python manage.py benchmark explain
```

To reverse the most recent applied migration in a disposable development database:

```powershell
python manage.py db downgrade
```

MySQL commits DDL implicitly. If an upgrade fails partway through its first application, run the matching `migrations/<version>_<name>.down.sql` through the MySQL client before retrying.

## Running the Application

Once `.env` is configured and migrations are applied, start the local Flask development server with any of the following commands:

```powershell
# Recommended CLI entrypoint (uses FLASK_DEBUG from .env, defaults to 127.0.0.1:5000)
python manage.py run

# Or override host / port / debug
python manage.py run --host 127.0.0.1 --port 5000 --debug

# Or via Flask's CLI / Python module runner
flask --app smart_pantry run --debug
python -m smart_pantry
```

Then open `http://127.0.0.1:5000` in your browser.

### Environment Notes

- `SECRET_KEY`: Set a random 32+ byte secret in `.env` outside local development (used for JWT and CSRF signing).
- `COOKIE_SECURE`: Keep `0` for plain HTTP on `127.0.0.1` during local development; set `1` in HTTPS deployments.
- `FLASK_DEBUG`: Set `1` for local auto-reload/debugger, `0` otherwise.

### Currently Wired Routes

- `/` — Public landing page
- `/auth/register`, `/auth/login`, `/auth/logout` (`POST`) — Registration, sign-in, and token-invalidating sign-out
- `/auth/account`, `/auth/profile`, `/auth/password`, `/auth/preferences`, `/auth/preferences/reset`, `/auth/delete` — Member profile, preferences, dietary tags, password rotation, and guided account deletion
- `/ingredients`, `/ingredients/<id>`, `/ingredients/units` — Public ingredient and measurement-unit catalog search and browsing
- `/ingredients/new`, `/ingredients/<id>/edit`, `/ingredients/<id>/delete`, `/ingredients/units/new`, `/ingredients/units/<id>/edit`, `/ingredients/units/<id>/delete` — Admin ingredient and unit maintenance
- `/shopping-lists`, `/shopping-lists/<id>` — Owner-scoped shopping lists and items; adding the same ingredient merges it, and purchased rows report a conflict
- `/shopping-lists/recipe-shortages/<recipe id>`, `/recipes/<id>/shortages` — Review a recipe's missing amounts and add them to a list
- `/shopping-lists/<id>/items/<ingredient id>/confirm` — Confirm a purchase into the pantry exactly once
- `/pantry`, `/pantry/summary`, `/pantry/new`, `/pantry/<id>/edit`, `/pantry/<id>/delete` — Owner-scoped pantry-lot CRUD, status classification, expiration views, and compatible-unit usable stock aggregation
- `/admin/users`, `/admin/users/<user_id>/status` — Admin account listing, enable/disable, and role controls

## Running Tests

Run all offline unit, contract, security, and controller tests (no MySQL server required):

```powershell
python -m unittest discover -s tests -v
```

Run the full suite including live MySQL schema, repository, service, and end-to-end controller tests (requires a migrated local MySQL instance and `.env`):

```powershell
$env:RUN_MYSQL_TESTS='1'
python -m unittest discover -s tests -v
```

![Fresh ingredients arranged around a cooking workspace](https://cdn.sanity.io/images/zxa9sx3l/production/d7b9249784e3c5af8ee8aac82772edc25d240cdd-8458x5579.jpg?w=3840&q=80&fit=clip&auto=format)
