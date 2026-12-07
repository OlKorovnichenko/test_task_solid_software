# Cart payments

## Run the project

With Docker Compose, create `.env`, start the app, and seed the demo cart.

```bash
cp .env.example .env
sed -i "s/^SECRET_KEY=$/SECRET_KEY=$(openssl rand -hex 32)/" .env
docker compose up --build -d
docker compose exec -T db psql -U payments -d payments -v ON_ERROR_STOP=1 < scripts/seed.sql
```

For a local run, use Python 3.12, Poetry, and PostgreSQL 17. Copy `.env.example` to `.env`, set a random `SECRET_KEY` of at least 32 characters, and set `DATABASE_URL` to your local database.

```bash
poetry env use 3.12
poetry install --with dev
set -a
. ./.env
set +a
poetry run alembic upgrade head
psql "${DATABASE_URL/postgresql+psycopg:/postgresql:}" -v ON_ERROR_STOP=1 -f scripts/seed.sql
poetry run flask --app app.main run --port 8000
```

The app listens on `http://localhost:8000`.

## Run tests

With Docker Compose, run the tests against a separate PostgreSQL instance.

```bash
docker compose --profile test run --build --rm tests
```

For local tests, set `TEST_DATABASE_URL` in `.env` to a disposable PostgreSQL database whose name ends in `_test`.

```bash
set -a
. ./.env
set +a
poetry run pytest
```
