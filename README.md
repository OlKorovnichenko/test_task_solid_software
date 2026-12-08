# Cart payments

## Run with Docker Compose

Copy the example environment file and generate a local signing secret. Keep your existing `.env` if you already configured the project.

```sh
python3 -c 'from pathlib import Path; from secrets import token_hex; Path(".env").write_text(Path(".env.example").read_text().replace("SECRET_KEY=", f"SECRET_KEY={token_hex(32)}", 1))'
docker compose up --build -d
docker compose exec -T db psql -U payments -d payments -v ON_ERROR_STOP=1 < scripts/seed.sql
```

Compose runs migrations before starting the API at `http://localhost:8000`. The optional seed creates Alice and her demo cart. Reapplying it preserves the cart's checkout state.

## Run locally

Use Python 3.12, Poetry and PostgreSQL 13 or newer. Configure `DATABASE_URL` and a random `SECRET_KEY` of at least 32 characters in `.env`. Create the database before running migrations, or start Compose's database with `docker compose up -d db`. The example below uses that database. For your own PostgreSQL instance, use its connection details in `.env` and in the `psql` command.

```sh
poetry env use 3.12
poetry install --with dev
poetry run alembic upgrade head
psql 'postgresql://payments:payments@localhost:55432/payments' -v ON_ERROR_STOP=1 -f scripts/seed.sql
poetry run flask --app app.main run --port 8000
```

## API usage

Send `POST /carts/<cart_id>/payments` with an empty body, a signed Flask `session` cookie containing a UUID string under `user_id`, and an `Idempotency-Key` of 1–128 ASCII letters, digits, underscores or hyphens. This example signs a local demo session for Alice with the running application's secret and pays for the seeded cart.

```sh
SESSION_COOKIE=$(docker compose exec -T app python -c 'from app.main import create_app; app = create_app(); signer = app.session_interface.get_signing_serializer(app); print(signer.dumps({"user_id": "11111111-1111-1111-1111-111111111111"}))')
curl -i --request POST \
  --cookie "session=$SESSION_COOKIE" \
  --header 'Idempotency-Key: alice-demo-1' \
  http://localhost:8000/carts/c1c1c1c1-c1c1-c1c1-c1c1-c1c1c1c1c1c1/payments
```

For the local Poetry run, replace `docker compose exec -T app python` with `poetry run python`.

| Status | Meaning |
| --- | --- |
| `201 Created` | The charge succeeded or an earlier success was replayed. |
| `400 Bad Request` | The idempotency key is missing or invalid, or the request has a body. |
| `401 Unauthorized` | The session is missing, invalid or belongs to an unknown user. |
| `402 Payment Required` | The mock provider declined the card. Use a new key for a new attempt. |
| `404 Not Found` | The cart is missing, has an invalid UUID or belongs to another user. |
| `405 Method Not Allowed` | The payment route accepts `POST`. |
| `409 Conflict` | Checkout preconditions failed, the key belongs to another cart, or the cart already has a pending or successful attempt. If a charge with this key is in progress, retry shortly with the same key. |
| `413 Payload Too Large` | The body exceeds 1 KiB. |
| `503 Service Unavailable` | A quote or provider outcome is unavailable. Retry with the same key after `Retry-After: 1`. |

A `201` returns this receipt shape. The amount is a decimal string with two fractional digits.

```json
{
  "id": "aaaaaaaa-8888-4444-8888-aaaaaaaaaaaa",
  "cart_id": "c1c1c1c1-c1c1-c1c1-c1c1-c1c1c1c1c1c1",
  "amount": "70.00",
  "currency": "USD",
  "status": "succeeded",
  "failure_code": null
}
```

A `402` returns the same receipt fields with `"status": "failed"`, `"failure_code": "card_declined"` for the built-in mock, and `"detail": "The card was declined. Use a new key to try again."` Other errors return a JSON object with a `detail` string.

## Mock provider and quote service

| Saved provider token | Outcome |
| --- | --- |
| `tok_test_alice_visa` or any other nonblank token except the two below | Success |
| `tok_test_declined` | Decline with HTTP `402` |
| `tok_test_unavailable` | Temporary provider failure with HTTP `503` |

With `MOCK_TOTALS_JSON` unset or empty, the only built-in quote is `70.00 USD` for Alice's demo cart. Set `MOCK_TOTALS_JSON` in `.env` to replace the entire quote map. Malformed quotes fail startup.

```dotenv
MOCK_TOTALS_JSON='{"c1c1c1c1-c1c1-c1c1-c1c1-c1c1c1c1c1c1":{"amount":"70.00","currency":"USD"}}'
```

## Tests and code checks

The Compose profile starts a separate PostgreSQL database and runs the tests with branch coverage.

```sh
docker compose --profile test run --build --rm tests
```

For local testing, create a disposable PostgreSQL database with a name ending in `_test` and pass its URL to pytest. The tests clear and reseed tables in that database.

```sh
TEST_DATABASE_URL='postgresql+psycopg://payments:payments@localhost:55432/payments_test' poetry run pytest
poetry run ruff check
poetry run ruff format --check
poetry run mypy
```

## Migrations

To build the migration image and apply migrations to Compose's database, run `docker compose run --build --rm migrate`. For a local database, run `poetry run alembic upgrade head`.

If the database already contains the supplied [Quick-start SQL schema](Quick-start-SQL-schema.md) and has no Alembic revision, record the base revision before applying the payment migrations. Run these commands with Poetry, or replace `poetry run` with `docker compose run --rm migrate` to target the Compose database.

```sh
poetry run alembic stamp 001
poetry run alembic upgrade head
poetry run alembic check
```

Export SQL for a database already at `001` with `poetry run alembic upgrade 001:head --sql`. Use `poetry run alembic upgrade head --sql` for an empty database. To roll back one revision, run `poetry run alembic downgrade -1`. Downgrading from `002` to `001` drops the payments table and its data.

Revision `004` validates existing successful payments. If earlier direct SQL writes stored whitespace-only provider references, reconcile those rows with the provider and restore their references before upgrading. Find affected IDs with `SELECT id FROM payments WHERE status = 'succeeded' AND provider_reference !~ '[^[:space:]]';`.

## Assumptions

- The shop login sets the authenticated user's UUID in Flask's signed session. Only the cart owner can pay. Use `SESSION_COOKIE_SECURE=1` when serving over HTTPS.
- The request body is empty. A new attempt requires an active, nonempty cart and exactly one saved method with `is_default = TRUE` and a nonblank provider token. The shop keeps the cart contents and the saved token stable during checkout.
- The total service supplies the amount and currency. Checkout uses the quote as provided and stores it with the attempt. Amounts must be positive, fit `NUMERIC(12, 2)` and be representable to the cent. Currency is a three-letter uppercase code.
- The idempotency key is scoped to the user and binds to one cart. A finalized attempt replays its stored receipt. After a decline, a new key starts a new attempt. After a provider timeout or unknown outcome, retry with the original key, even after a worker restart. The retry uses the stored quote, saved method and payment UUID as the provider's idempotency key. A real provider must honor that key.
- An interrupted request may leave a payment pending. A retry with its original key reconciles the provider outcome. If an attempt remains pending, check the provider using the payment UUID before resolving it. If a charge succeeds after the cart was abandoned, the application records the charge, preserves the cart status and logs the need for reconciliation.
- Checkout uses PostgreSQL session-level advisory locks. Use a direct PostgreSQL connection or PgBouncer in session pooling mode to keep the same database connection for the lock's lifetime.
- A successful charge checks out an active cart. Inventory reservation, stock decrements and fulfillment belong to the shop's inventory workflow.
