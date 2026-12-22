# Recipe and Smart Pantry Platform

A responsive web application where users track home food inventory as individual pantry lots (with quantities, storage locations, and expiration dates), match available ingredients to recipes, build shopping lists from shortages, confirm purchases into stock, record consumption history, and share what they cooked on a cooking feed with photos, likes, and comments.

The application uses Python and Flask with server-rendered Jinja templates, MySQL 8 (InnoDB), handwritten parameterized SQL via `mysqlclient` (no ORM), Argon2id password hashing, signed JWT `HttpOnly` cookie sessions with CSRF protection, Pillow for validating and re-encoding uploaded feed photos, Bulma CSS, and project-specific CSS/JavaScript.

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
├── migrations/                # Numbered raw-SQL .up.sql / .down.sql scripts (001–008)
├── templates/                 # Jinja2 HTML templates (Bulma + shared macros)
├── static/                    # Project CSS & JavaScript
├── tests/                     # Offline unit/contract tests & live MySQL integration tests
├── uploads/feed/              # Feed photos written at runtime (git-ignored; created on first upload)
└── docs/                      # Canonical .docx specs, architecture, plan, and data model
```

## Design Documents

- [Project proposal (canonical)](docs/BBF302E_Project_Proposal.docx)
- [Milestone 2 data model (canonical)](docs/BBF302E_Milestone2.docx)
- [Milestone 3 implementation report](docs/Milestone3.md)
- [Extended ER diagram & design notes](docs/er_diagram.md)
- [MVC architectural design](docs/MVC_Architectural_Design.md)
- [Recipe matching performance (NFR-05)](docs/Recipe_Matching_Performance.md)
- [Peer usability test plan and results sheet (NFR-06)](docs/Usability_Test.md)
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

Generate and load the fixed-seed functional dataset, Extended ER links (`Allergens`, `IngredientAllergens`, `IngredientDietaryTags`, `UserFollows`, `SavedRecipes`) plus a light cooking-feed population (`FeedPosts`, `FeedPostImages`, `FeedPostLikes`, `FeedPostComments`, `FeedPostBookmarks`), or benchmark fixtures. `seed functional --reset` deletes and reloads the seeded tables; feed posts are removed with their authors, and their photo files are deleted from `FEED_UPLOAD_DIR`:

```powershell
python manage.py seed verify-dry-run
python manage.py seed functional --reset
python manage.py seed extended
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

The migrations are applied in order:

| Version | Script | Contents |
|---|---|---|
| 001 | `initial_schema` | The 14 baseline Milestone 2 tables |
| 002 | `reference_data` | 10 units, 6 dietary tags, 25 reference ingredients |
| 003 | `shopping_audit_columns` | `ShoppingLists.updated_at`; `ShoppingListItems.created_at`, `updated_at`, and `source_recipe_id` (`ON DELETE SET NULL`) |
| 004 | `feed_posts` | `FeedPosts` (cooking feed posts, optional recipe and verified-cook links) |
| 005 | `feed_post_interactions` | `FeedPostImages`, `FeedPostLikes`, `FeedPostComments` |
| 006 | `consumption_audit_and_allergens` | `ConsumptionEvents` correction audit columns; `DietaryTags` slugs; 1NF `Allergens` (9 canonical allergens), `IngredientAllergens`, `IngredientDietaryTags` |
| 007 | `social_saved_and_profiles` | Member profiles (`Users.username`, `avatar_url`, `bio`), default mass/volume units (`UserPreferences`), `UserFollows`, `SavedRecipes`, `FeedPostBookmarks` |
| 008 | `catalog_pantry_recipe_enrichments` | Enriched `Units` (`base_dimension_key`), `Ingredients` nutrition/brand/barcode/storage, `PantryItems` lot splitting & lineage (`parent_pantry_item_id`, `fill_ratio`), `Recipes` remix lineage, slug, cook time, and moderation audit columns |

When pulling new migrations from the team, run `python manage.py db upgrade` again; two migrations must never share a version number.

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
- `FEED_UPLOAD_DIR` (optional): Folder for feed photos; defaults to `uploads/feed` in the project root. Photos must be JPEG, PNG, or WebP up to 5 MB (at most 4 per post); they are re-encoded as WebP without EXIF/GPS metadata, served only to members who can see the post, and deleted from disk when their post or the author's account is deleted.

### Currently Wired Routes

- `/` — Public landing page for guests; renders the cooking feed directly for signed-in members
- `/auth/register`, `/auth/login`, `/auth/logout` (`POST`) — Registration, sign-in, and token-invalidating sign-out
- `/auth/account`, `/auth/profile`, `/auth/password`, `/auth/preferences`, `/auth/preferences/reset`, `/auth/delete` — Member profile (`username`, `bio`, `avatar_url`), preferences (including default mass/volume units), dietary tags, password rotation, and guided account deletion
- `/ingredients`, `/ingredients/<id>`, `/ingredients/units` — Public ingredient & unit catalog search with allergen exclusion (`exclude_allergen_id`) and dietary profile (`dietary_tag_id`) filters, plus nutrition facts and 1NF allergen badges
- `/ingredients/custom` (`GET`, `POST`) — Member-submitted custom ingredients (unverified until reviewed by an administrator)
- `/ingredients/new`, `/ingredients/<id>/edit`, `/ingredients/<id>/verify`, `/ingredients/<id>/delete`, `/ingredients/units/new`, `/ingredients/units/<id>/edit`, `/ingredients/units/<id>/delete` — Admin ingredient (with extended metadata, verification audit, allergens, dietary tags) and unit maintenance
- `/recipes/`, `/recipes/<id>` — Public recipe catalog search with pantry matching & 1NF allergen exclusion filter, and recipe details with missing ingredients, cook-time display, one-click Cook, Save, and Remix
- `/recipes/mine`, `/recipes/saved`, `/recipes/new`, `/recipes/<id>/edit`, `/recipes/<id>/remix`, `/recipes/<id>/save`, `/recipes/<id>/lines`, `/recipes/<id>/lines/<ingredient id>/edit`, `/recipes/<id>/tags`, `/recipes/<id>/publish`, `/recipes/<id>/unpublish`, `/recipes/<id>/delete` — Owner recipe authoring, publishing, remix cloning, and personal saved recipes; `/recipes/<id>/moderate` for admins
- `/consumption`, `/consumption/cooking`, `/consumption/direct`, `/consumption/<event_id>/edit`, `/consumption/<event_id>/delete`, `/reports` — Atomic FIFO recipe cooking & direct pantry consumption logging, event correction/deletion with stock restoration, and monthly consumption & top-cooked recipe reports
- `/shopping-lists`, `/shopping-lists/<id>` — Owner-scoped shopping lists and items; adding the same ingredient merges it, purchased rows report a conflict, and lines added from a recipe show which recipe they came from
- `/shopping-lists/recipe-shortages/<recipe id>`, `/recipes/<id>/shortages` — Review a recipe's missing amounts and add them to a list
- `/shopping-lists/<id>/items/<ingredient id>/confirm` — Confirm a purchase into the pantry exactly once
- `/pantry`, `/pantry/summary`, `/pantry/new`, `/pantry/<id>/edit`, `/pantry/<id>/split`, `/pantry/<id>/delete` — Owner-scoped pantry-lot CRUD (brand, barcode, lot code, cost, condition), lot splitting with parent/child lineage, status classification, expiration views, and compatible-unit usable stock aggregation
- `/feed`, `/feed?tab=following`, `/feed?tab=bookmarks`, `/feed?mine=1`, `/feed/<id>` — Cooking feed (All, Following, Bookmarks, Mine) with live pantry-match badges (`Ready to cook`), one-click recipe saves, and post details
- `/users/<user_id>`, `/users/<user_id>/follow`, `/feed/<id>/bookmark` — Public member profiles, follower/following graph, and post bookmarks
- `/feed` (`POST`), `/feed/<id>/edit`, `/feed/<id>/delete` — Share, edit, or delete a post (optional recipe, rating, preparation time, verified-cook event, and photos)
- `/feed/<id>/images`, `/feed/<id>/images/<image id>/cover`, `/feed/<id>/images/<image id>/delete`, `/feed/media/<key>` — Author photo management and access-checked photo delivery
- `/feed/<id>/like`, `/feed/<id>/comments`, `/feed/<id>/comments/<comment id>/delete` — Likes, comments with one level of replies, and soft deletion by the comment author, post author, or an admin
- `/feed/<id>/moderation` — Admin hiding or restoring of a post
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

The live tests create their own users and data and remove them afterwards, so they can run on a seeded database. The one exception is `test_mysql_schema.LiveMySQLSchemaTests.test_reference_data_counts`, which checks the reference data of migration 002 and therefore passes only before `seed functional` has been loaded.

![Fresh ingredients arranged around a cooking workspace](https://cdn.sanity.io/images/zxa9sx3l/production/d7b9249784e3c5af8ee8aac82772edc25d240cdd-8458x5579.jpg?w=3840&q=80&fit=clip&auto=format)
