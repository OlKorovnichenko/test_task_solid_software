# Cart payments

## Run

With Docker Compose, run `cp .env.example .env` and set `SECRET_KEY` to a random secret of at least 32 characters. Start the API and optionally load the demo cart.

```bash
docker compose up --build -d
docker compose exec -T db psql -U payments -d payments -v ON_ERROR_STOP=1 < scripts/seed.sql
```

Migrations run on startup. `POST http://localhost:8000/carts/<cart_id>/payments` takes an empty body, an `Idempotency-Key` header, and a signed Flask session with `user_id`.

## Tests

```bash
docker compose --profile test run --build --rm tests
```

Runs tests with coverage and a separate PostgreSQL database.

## Migrations

```bash
docker compose exec app alembic upgrade head
docker compose exec app alembic downgrade -1
docker compose exec app alembic upgrade 001:head --sql
```

For an existing shop schema, run `alembic stamp 001` before upgrading.
