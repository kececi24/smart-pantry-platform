## Summary

<!-- Describe what this PR changes and why. -->

## Related Issue / Requirements / WBS Task

<!-- Link the related issue and list affected FR/NFR/WBS IDs (e.g., Closes #12, FR-14, NFR-08, WBS-6.3). -->

## Type of Change

- [ ] Feature (`FR-xx`)
- [ ] Bug fix
- [ ] Database schema / migration / seed
- [ ] Security / authorization / validation (`NFR-01`–`NFR-03`)
- [ ] Refactor / chore
- [ ] Documentation (`docs/`, `README.md`)

## Module / Scope

- [ ] Accounts & Preferences (`Users`, `UserPreferences`, `UserDietaryTags`)
- [ ] Ingredients, Units & Pantry (`Units`, `Ingredients`, `PantryItems`)
- [ ] Recipes & Matching (`Recipes`, `RecipeIngredients`, `RecipeDietaryTags`)
- [ ] Shopping & Purchases (`ShoppingLists`, `ShoppingListItems`)
- [ ] Consumption, DietaryTags & Reporting (`ConsumptionEvents`, `ConsumptionItems`, `DietaryTags`)
- [ ] Flask App / Infrastructure (`smart_pantry/app.py`, `smart_pantry/config.py`, `smart_pantry/core/`)
- [ ] Frontend / Templates / Static (`templates/`, `static/`)
- [ ] Migrations & CLI (`migrations/`, `manage.py`, `smart_pantry/core/migration_runner.py`)
- [ ] Tests & Benchmarks (`tests/`)
- [ ] Documentation & Repo Config (`docs/`, `.github/`, `README.md`)

## Database & SQL Contract

- [ ] No schema or migration changes
- [ ] New numbered raw-SQL migration added (`migrations/NNN_<name>.up.sql` & `.down.sql`); existing shared migrations are untouched
- [ ] Handwritten parameterized SQL (`%s` placeholders, allowlisted sort columns, `Decimal` quantities, no ORM)
- [ ] Schema/contract docs updated if tables, columns, or constraints changed (`docs/Milestone2.md`, `docs/Database_Implementation.md`)

## Security, Transactions & Data Integrity

- [ ] Owner-scoped queries (`user_id` filter) and role checks (`Guest` / `Member` / `Admin`) enforced for private or admin routes
- [ ] Auth / CSRF / input validation verified (Argon2id, HttpOnly JWT cookie, CSRF token on mutations, unit-dimension checks)
- [ ] Service-level transaction boundaries and lock order respected (parent -> `ingredient_id` -> `created_at` -> `pantry_item_id`)
- [ ] No secrets, credentials, or `.env` values committed

## Verification

<!-- Check the commands run locally and paste observed results below. -->

- [ ] `python -m unittest discover -s tests -v`
- [ ] `$env:RUN_MYSQL_TESTS='1'; python -m unittest discover -s tests -v` (or `RUN_MYSQL_TESTS=1 python -m unittest discover -s tests -v`)
- [ ] `python manage.py db status` / `python manage.py db upgrade` / `python manage.py db verify` (and `downgrade` tested if migrations changed)
- [ ] Responsive UI verified at `360px` mobile and desktop widths (if `templates/` or `static/` changed)

```text
Paste command output or brief verification notes here.
```

## Follow-up Work & Reviewer Notes

<!-- Note any follow-up tasks, known limitations, or screenshots for UI changes.
Peer-review focus: Selim (migrations & stock transactions), Can (auth & integration), Hamza (SQL validation & performance), Ahmet (UI & matching), Ömer (shopping, retry & setup). -->
