# Recipe and Smart Pantry Platform

A platform where users maintain a digital inventory of food available at home, including quantities and expiration dates. The system can associate pantry ingredients with recipes, help users find suitable recipes, create shopping lists, and track food consumption.

The planned application uses Python and Flask with server-rendered Jinja templates, MySQL/InnoDB, handwritten parameterized SQL through `mysqlclient`, Bulma CSS components, project-specific CSS, and small JavaScript/fetch enhancements.

## Design Documents

- [MVC architectural design](docs/MVC_Architectural_Design.md)
- [Project charter](docs/Charter.md)
- [Project proposal](docs/Project_Proposal.md)
- [Project plan](docs/Project_Plan.md)
- [Milestone 2 data model](docs/Milestone2.md)
- [Database implementation contract](docs/Database_Implementation.md)

## Local Database Setup

The schema targets MySQL 8.0.16 or newer. Create an empty database and a local application account, then copy `.env.example` to `.env` and replace the example password. Do not commit `.env`.

```sql
CREATE DATABASE smart_pantry
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;

CREATE USER 'smart_pantry_app'@'127.0.0.1' IDENTIFIED BY 'choose-a-local-password';
GRANT ALL PRIVILEGES ON smart_pantry.* TO 'smart_pantry_app'@'127.0.0.1';
```

Install dependencies and apply the numbered raw-SQL migrations:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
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

Run the database-foundation tests without requiring a live MySQL server:

```powershell
python -m unittest discover -s tests -v
```

After migrations are applied, include live constraint checks with:

```powershell
$env:RUN_MYSQL_TESTS='1'
python -m unittest discover -s tests -v
```

To reverse the most recent applied migration in a disposable development database:

```powershell
python manage.py db downgrade
```

MySQL commits DDL implicitly. If an upgrade fails partway through its first application, run the matching `migrations/<version>_<name>.down.sql` through the MySQL client before retrying.

![Fresh ingredients arranged around a cooking workspace](https://cdn.sanity.io/images/zxa9sx3l/production/d7b9249784e3c5af8ee8aac82772edc25d240cdd-8458x5579.jpg?w=3840&q=80&fit=clip&auto=format)
