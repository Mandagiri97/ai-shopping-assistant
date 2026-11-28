# AI Shopping Assistant: Backend

- **Module 1:** FastAPI skeleton (config, logging, request IDs, error handling)
- **Module 2:** PostgreSQL, async SQLAlchemy, Alembic migrations, Product model + repository, readiness check
- **Module 3:** synthetic catalogue (150 products), idempotent seed script, product listing/filtering (service + `GET /api/v1/products`)

## 1. Start PostgreSQL (from the repo root, the folder containing docker-compose.yml)

```bash
cp .env.example .env          # Windows: copy .env.example .env   -> then set POSTGRES_PASSWORD
docker compose up -d
docker compose ps             # wait until postgres is "healthy"
```
This creates two databases: `shop` (development) and `shop_test` (tests).
If you started the container before and the `shop_test` database is missing (the init script only runs
on the first start of a volume): `docker compose exec postgres createdb -U shop shop_test`

## 2. Set up the backend (from `backend/`)

```bash
python -m venv .venv
source .venv/bin/activate            # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
cp .env.example .env                 # then replace CHANGE_ME with the SAME password as the root .env
alembic upgrade head                 # create the tables
```

## 3. Run

```bash
uvicorn app.main:create_app --factory --reload
```
- `GET /health`: liveness (never touches the database)
- `GET /ready`: readiness (200 only if PostgreSQL answers, else 503)
- `/docs`: interactive API docs (disabled when `APP_ENV=production`)

## 4. Load the synthetic catalogue (Module 3)

See the PowerShell commands in the **Module 3** section below. Short version: `python -m scripts.seed_catalogue`.

## 5. Test

```bash
pytest                  # everything (needs PostgreSQL + TEST_DATABASE_URL)
pytest -m "not db"      # only tests that need no database
pytest tests/db -v      # only the real-PostgreSQL tests
```
The `db` tests **drop and recreate the tables of TEST_DATABASE_URL**. Point it at a dedicated test
database, never at `shop`.

## Migrations cheat sheet

```bash
alembic upgrade head                                   # apply all
alembic downgrade -1                                   # undo the last one
alembic current                                        # which revision is applied
alembic revision --autogenerate -m "describe change"   # after editing a model; ALWAYS review the file
alembic upgrade head --sql                             # print the SQL without running it
```

## Configuration (environment variables / `.env`)

| Variable | Meaning | Default |
|---|---|---|
| `APP_NAME`, `APP_ENV`, `LOG_LEVEL`, `LOG_FORMAT` | see Module 1 | |
| `DATABASE_URL` | `postgresql+asyncpg://user:pass@host:5432/db` (no default: credentials are never in code) | unset |
| `TEST_DATABASE_URL` | separate database for the test suite | unset |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | connection pool size / extra connections | 5 / 10 |
| `DB_POOL_TIMEOUT` / `DB_CONNECT_TIMEOUT` | seconds to wait for a pooled / new connection | 30 / 5 |
| `DB_ECHO` | log every SQL statement with parameters (dev only) | false |

---

# Module 3: synthetic product catalogue

150 deterministic, fictional-brand products: **60 laptops, 40 smartphones, 25 headphones, 25 smartwatches** (prices in INR),
with deliberate edge cases (12 out of stock, 6 discontinued, 10 unrated, prices on and around budget boundaries such as
Rs 34,999 / 35,000 / 35,001 and 59,999 / 60,000 / 60,001, identical prices, near-duplicate names, missing specs).
The data lives in `app/catalogue/`; loading goes through `ProductRepository`.

## Windows PowerShell: exact commands

Run from the **repo root** (the folder with `docker-compose.yml`) unless stated otherwise.

```powershell
# 1. Start PostgreSQL (once per session) and wait for "healthy"
docker compose up -d
docker compose ps

# 2. From backend\ : activate the virtual environment and migrate
cd backend
.venv\Scripts\Activate.ps1        # if scripts are blocked: Set-ExecutionPolicy -Scope Process Bypass
alembic upgrade head

# 3. Preview what the seed script would do (writes nothing)
python -m scripts.seed_catalogue --dry-run

# 4. Seed (safe to run again and again) and verify the counts
python -m scripts.seed_catalogue

# 5. Only verify the database counts
python -m scripts.seed_catalogue --verify-only
```

Expected output of step 4 on an empty database:

```
Catalogue of 150 products: 150 created, 0 updated, 0 unchanged.
Database record counts:
  total products : 150
  by category    :
    headphones   25
    laptop       60
    smartphone   40
    smartwatch   25
  by availability:
    discontinued 6
    in_stock     132
    out_of_stock 12
  unrated        : 10
Verification OK: the database matches the catalogue definition.
```
Running it again prints `0 created, 0 updated, 150 unchanged.` Exit code: `0` OK, `1` verification failed, `2` could not run
(add `--verbose` to see the full error).

Check the counts independently in PostgreSQL (from the repo root):

```powershell
docker compose exec postgres psql -U shop -d shop -c "SELECT category, count(*) FROM products GROUP BY category ORDER BY category;"
docker compose exec postgres psql -U shop -d shop -c "SELECT availability, count(*) FROM products GROUP BY availability ORDER BY availability;"
```

## Browse and filter products

Start the API (from `backend\`): `uvicorn app.main:create_app --factory --reload`, then in a second PowerShell window:

```powershell
# total number of products
(Invoke-RestMethod "http://localhost:8000/api/v1/products?limit=1").total

# laptops up to Rs 60,000, in stock only
Invoke-RestMethod "http://localhost:8000/api/v1/products?category=laptop&availability=in_stock&max_price=60000&limit=5" | ConvertTo-Json -Depth 6

# price range (both ends inclusive), brand is case-insensitive
Invoke-RestMethod "http://localhost:8000/api/v1/products?category=smartphone&min_price=20000&max_price=20000"
Invoke-RestMethod "http://localhost:8000/api/v1/products?brand=aerion&limit=200" | Select-Object total

# one product
Invoke-RestMethod "http://localhost:8000/api/v1/products/LAP-0001" | ConvertTo-Json -Depth 6
```

Query parameters of `GET /api/v1/products`: `category`, `brand` (case-insensitive), `availability`
(`in_stock` | `out_of_stock` | `discontinued`), `min_price`, `max_price` (inclusive), `limit` (1-200, default 50), `offset`.
The response is `{items, total, limit, offset}`; `total` ignores paging. `min_price > max_price` gives `400`, bad
parameters give `422`, an unknown product ID gives `404`. Out-of-stock and discontinued products are included on purpose:
filter on `availability` when you want only what can be bought.

## Run the tests (PowerShell, from `backend\`)

```powershell
pytest                       # everything: Modules 1-3 (needs PostgreSQL running)
pytest -m "not db"           # no database needed (includes the catalogue structure tests)
pytest tests/unit/test_catalogue_data.py -v     # catalogue structure and edge-case quotas
pytest tests/db/test_catalogue_seeding.py tests/db/test_products_api.py -v   # real PostgreSQL
```

## How the seed script stays idempotent

Each product is looked up by `product_id`: created if missing, updated only if a field differs, skipped if identical.
So a second run issues no writes at all (not even `updated_at` moves). The whole run is one transaction and commits only
at the end. Products in the database that are *not* in the catalogue are never deleted.
