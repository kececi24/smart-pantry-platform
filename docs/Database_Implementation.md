# Database Implementation Contract

## Scope

The database foundation implements the 14 domain tables specified by Milestone 2 with handwritten MySQL 8 SQL. The `schema_migrations` table is operational metadata used by the migration runner and is not a domain entity.

No new domain attributes were added in the initial migration. The reviewed user identifier type was refined to an application-generated UUIDv7 stored as `BINARY(16)`, and `Users.full_name` was narrowed to `VARCHAR(60)`. New attributes must be introduced by a later numbered migration and reflected in `Milestone2.md`.

## Platform Contract

- MySQL 8.0.16 or newer is required because earlier versions parse but do not enforce `CHECK` constraints.
- All domain tables use InnoDB, `utf8mb4`, and `utf8mb4_0900_ai_ci` unless a column needs a stricter collation.
- `Users.normalized_email` uses `utf8mb4_bin` and a unique constraint so the application-controlled normalized value has deterministic comparisons.
- User UUIDv7 values are stored as `BINARY(16)`, not 36-character text. The application converts between the standard UUID representation and its 16 raw bytes.
- Argon2id hashes remain `VARCHAR(255)`. Their PHC strings are variable-length because algorithm parameters and salt/hash sizes are encoded with the result; a fixed `CHAR` column would couple storage to one parameter set.
- Quantities use `DECIMAL`; Python code must use `Decimal`, not `float`.
- Foreign-key delete actions are explicit. Unspecified design relationships use `RESTRICT`.
- Repository SQL must use mysqlclient `%s` placeholders. Dynamic ordering must come from an allowlist.

## Additional Enforced Rules

The migration translates documented rules into database checks where one row contains all required data:

- Nonblank account names, normalized e-mails, unit labels, ingredient labels, categories, recipe titles, shopping-list titles, and pantry locations.
- Remaining pantry quantity stays between zero and its initial quantity.
- Published recipes contain nonblank instructions.
- Cooking events have positive servings; direct events have no serving count.
- A shopping item can reference a confirmed pantry lot only when marked purchased.

Rules involving multiple rows or tables remain service responsibilities: unit-dimension compatibility, owner/ingredient agreement for purchase confirmation, recipe publication requiring ingredient lines, direct events having no recipe, new cooking events requiring a recipe, FIFO deduction, and restoration capacity. The recipe/event rules stay in the service because MySQL does not permit a column used by an `ON DELETE SET NULL` foreign key action to also participate in a `CHECK` constraint.

## Migration Order

1. `001_initial_schema` creates the 14 domain tables, keys, checks, foreign keys, and planned access-path indexes.
2. `002_reference_data` inserts stable units, dietary tags, and an initial ingredient catalog.

MySQL DDL commits implicitly. If an initial upgrade fails partway, apply the matching down script directly, correct the cause, and rerun the upgrade. Never edit an already-shared migration; create a new numbered migration.

## Transaction and Lock Order

Services own transaction boundaries. Repositories do not commit independently. Stock-changing operations lock rows in this order:

1. Owned parent record, when applicable.
2. Ingredient ID.
3. Pantry lot creation time.
4. Pantry lot ID.

Every exception rolls the transaction back. Purchase confirmation locks its shopping item and rechecks `purchased_pantry_item_id` before inserting a lot.

