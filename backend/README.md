# AI Shopping Assistant: Backend

- **Module 1:** FastAPI skeleton (config, logging, request IDs, error handling)
- **Module 2:** PostgreSQL, async SQLAlchemy, Alembic migrations, Product model + repository, readiness check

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

## 4. Test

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
