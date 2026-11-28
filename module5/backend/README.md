# AI Shopping Assistant: Backend

- **Module 1:** FastAPI skeleton (config, logging, request IDs, error handling)
- **Module 2:** PostgreSQL, async SQLAlchemy, Alembic migrations, Product model + repository, readiness check
- **Module 3:** synthetic catalogue (150 products), idempotent seed script, product listing/filtering (service + `GET /api/v1/products`)
- **Module 4:** hybrid retrieval: Sentence Transformers embeddings, ChromaDB index, exact PostgreSQL filtering, `POST /api/v1/search`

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
| `EMBEDDING_MODEL` | Sentence Transformers model (Module 4) | `sentence-transformers/all-MiniLM-L6-v2` |
| `EMBEDDING_BATCH_SIZE` | products per embedding batch (1-512) | 32 |
| `CHROMA_PERSIST_DIRECTORY` | where ChromaDB keeps its files (relative to the folder you run from) | `./data/chroma` |
| `CHROMA_COLLECTION_NAME` | ChromaDB collection name (3-512 chars: letters, digits, `.` `_` `-`) | `products` |
| `RETRIEVAL_TOP_K` | default number of search results (1-100) | 10 |
| `RETRIEVAL_CANDIDATE_POOL` | semantic candidates fetched before SQL filtering (1-1000) | 100 |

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

---

# Module 4: hybrid product retrieval

Semantic search with Sentence Transformers + ChromaDB, combined with exact PostgreSQL filtering.
**PostgreSQL stays the source of truth**: ChromaDB only proposes candidate product IDs and similarity scores.

## Architecture and data flow

```
python -m scripts.index_products                 POST /api/v1/search
  PostgreSQL --(ProductService)--> text + hash     query --> SemanticRetrievalService
        |                                              |  embed query (same model) -> ChromaDB top candidates (IDs + cosine similarity)
   embed in batches (Sentence Transformers)            v
        |                                        HybridRetrievalService
   upsert by product_id into ChromaDB   PostgreSQL <-- ProductService.get_many(ids, exact filters)  [prices, stock, specs are read HERE]
                                                       |
                                          keep semantic order, drop missing/filtered IDs, no duplicates, top_k
```

* The text embedded per product is: name, brand, category, description, features and specifications. **Price, availability
  and rating are never embedded or stored in ChromaDB**; they change, and PostgreSQL answers them exactly.
* ChromaDB metadata is only `category`, `brand` and a `content_hash` (so re-indexing skips unchanged products).
* If filters remove too many candidates, the candidate pool is widened (x4, up to the whole index) until `top_k` matches are found.
* Relevance score = cosine similarity reported by ChromaDB (higher is closer). Nothing is re-weighted or invented.

New code: `app/vectorstore/` (embedder, Chroma store, errors, interfaces), `app/services/` (`product_text`, `product_indexer`,
`semantic_retrieval_service`, `hybrid_retrieval_service`; additive `ProductService.get_many`), `app/repositories`
(additive `list_by_ids`), `app/schemas/search.py`, `app/api/search.py`, `app/api/retrieval_dependencies.py`, `scripts/index_products.py`.
No schema change, no migration, no Claude calls.

## New dependencies

`chromadb` and `sentence-transformers` (see `requirements.txt`). `sentence-transformers` pulls in PyTorch, which is a large
download. The embedding model (about 90 MB for the default) is downloaded on first use and then cached by Hugging Face.

```powershell
# from backend\, virtual environment active
pip install -r requirements.txt
```

## ChromaDB persistence

ChromaDB runs embedded in the Python process (no extra server). Data is stored in `CHROMA_PERSIST_DIRECTORY`
(default `./data/chroma`, i.e. `backend\data\chroma` when you run commands from `backend\`; git-ignored). The collection
uses cosine distance and remembers which embedding model built it. If you change `EMBEDDING_MODEL`, the app refuses to
mix vectors and tells you to run `python -m scripts.index_products --rebuild`. Deleting the folder is also safe: it only
removes the index, and indexing recreates it. Run commands from `backend\` so the relative path always points to the same place.

## Index the catalogue

```powershell
python -m scripts.seed_catalogue                       # Module 3: make sure PostgreSQL has the 150 products
python -m scripts.index_products --dry-run             # what would be embedded (no model load, nothing written)
python -m scripts.index_products                       # index new/changed products, remove stale entries, then verify
python -m scripts.index_products --verify-only         # compare PostgreSQL with the index, change nothing
python -m scripts.index_products --force               # re-embed everything
python -m scripts.index_products --rebuild             # empty the Chroma collection first (PostgreSQL untouched)
python -m scripts.index_products --batch-size 64
```

It is safe to run repeatedly: documents are upserted by `product_id`, so a second run reports `embedded: 0, unchanged: 150`.
Exit codes: `0` OK, `1` some products failed or verification found differences, `2` could not run (add `--verbose`).

Expected output on a fresh index:

```
Products in PostgreSQL : 150
  embedded             : 150
  unchanged            : 0
  stale removed        : 0
PostgreSQL products: 150   indexed: 150
Indexing OK: the vector index matches PostgreSQL.
```

## Search API

`POST /api/v1/search` (start the API: `uvicorn app.main:create_app --factory --reload`). The first request loads the model
(a few seconds). Fields: `query` (required, max 500 chars), `category`, `brand` (case-insensitive), `min_price`, `max_price`
(inclusive), `availability` (`in_stock` | `out_of_stock` | `discontinued`), `top_k` (1-100, default `RETRIEVAL_TOP_K`).

```powershell
$body = @{ query = "lightweight laptop for programming"; category = "laptop"; min_price = 40000; max_price = 100000;
           availability = "in_stock"; top_k = 3 } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/v1/search" -ContentType "application/json" -Body $body | ConvertTo-Json -Depth 8
```

Response shape (values illustrative):

```json
{
  "query": "lightweight laptop for programming",
  "items": [
    {"product_id": "LAP-0007", "rank": 1, "relevance_score": 0.61, "retrieval_source": "chromadb",
     "product": {"product_id": "LAP-0007", "name": "...", "price": "54990.00", "availability": "in_stock", "...": "..."}}
  ],
  "total": 1, "top_k": 3, "candidates_considered": 100,
  "retrieval_method": "semantic_chromadb+postgresql_filters", "warnings": []
}
```

`total` is the number of results returned (at most `top_k`). `product` is always read from PostgreSQL. No match gives `200`
with `items: []`. If the index has never been built you get `items: []` and a warning telling you to run the indexing command.
Errors use the standard shape: `422` invalid request, `503` embedding model or ChromaDB unavailable.

## Run the tests (PowerShell, from `backend\`)

```powershell
pytest -m "not db"                                   # no PostgreSQL needed: Modules 1-4 unit/integration tests with fakes
pytest tests/unit/test_hybrid_retrieval.py -v        # one file
pytest                                               # everything (needs PostgreSQL + TEST_DATABASE_URL), incl. tests/db/test_hybrid_search_db.py
```

Normal tests never download a model: they use a deterministic fake embedder. The vector-store tests use real embedded ChromaDB
(in memory, plus one temporary directory). Database tests use only `TEST_DATABASE_URL` inside a rolled-back transaction.

## Troubleshooting

* **`The embedding model could not be loaded`**: first use needs internet to download the model (or a pre-filled Hugging Face cache);
  check `EMBEDDING_MODEL` spelling. Run `python -m scripts.index_products --verbose` for the traceback.
* **`The index was built with embedding model ...`**: you changed `EMBEDDING_MODEL`; run `python -m scripts.index_products --rebuild`.
* **Search returns a warning about an empty index**: run `python -m scripts.index_products`.
* **Results look outdated after changing products**: run the indexing command again (only changed products are re-embedded);
  prices and availability are always current regardless, because they come from PostgreSQL.
* **`--verify-only` reports stale or missing entries**: run the indexing command without flags to fix them.
* **Install problems on Windows**: use a recent 64-bit Python; if `torch` fails to install, see pytorch.org for the CPU wheel command.
* **PermissionError deleting `data\chroma`**: stop the API and any indexing run first (ChromaDB keeps files open while running).

---

# Module 5: Claude integration and grounded answers (RAG)

`POST /api/v1/assistant/chat` takes one customer message and returns a recommendation or answer in which every product fact
(price, availability, rating, specification) comes from PostgreSQL and is re-checked by the server. Single turn only: no
conversation memory, no authentication, no cart (later modules).

## Claude API setup

1. Create an account at <https://console.anthropic.com/>, add billing, and create a key under **Settings -> API keys**.
2. Put it in `backend\.env` (never in `.env.example`, never in git, never in a frontend):

```
ANTHROPIC_API_KEY=your-key-here
ANTHROPIC_MODEL=claude-sonnet-5-5
```
3. `ANTHROPIC_MODEL` is **required**. There is no built-in default and no silent fallback to another model: if it (or the key)
   is missing, only the assistant endpoint answers `503 assistant_not_configured`; every other endpoint keeps working.
   Check Anthropic's model list for the id you want to use.

| Variable | Meaning | Default |
|---|---|---|
| `ANTHROPIC_API_KEY` | API key (secret; never logged or returned) | unset |
| `ANTHROPIC_MODEL` | model id | unset (required) |
| `ANTHROPIC_MAX_TOKENS` | max output tokens per call (64-8192) | 1024 |
| `ANTHROPIC_TIMEOUT_SECONDS` | per-request timeout | 30 |
| `ANTHROPIC_MAX_RETRIES` | retries of transient failures (0-5) | 2 |
| `ANTHROPIC_RETRY_BASE_DELAY_SECONDS` | first backoff delay, doubles each retry (max 8 s) | 0.5 |
| `ASSISTANT_DEFAULT_TOP_K` | products retrieved when `top_k` is omitted (1-20) | 5 |
| `ASSISTANT_CONTEXT_MAX_CHARS` | size cap of the product context | 12000 |

## Start and call it (Windows PowerShell, from `backend\`)

```powershell
.venv\Scripts\Activate.ps1
pip install -r requirements.txt            # adds the anthropic SDK
docker compose up -d                       # (repo root) PostgreSQL
alembic upgrade head
python -m scripts.seed_catalogue           # once
python -m scripts.index_products           # once (Module 4): fills ChromaDB
uvicorn app.main:app --reload
```

```powershell
$body = '{"message": "Suggest a laptop under 80000 for programming", "top_k": 5}'
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/assistant/chat -ContentType "application/json" -Body $body | ConvertTo-Json -Depth 8
```
Or open <http://localhost:8000/docs>. `top_k` is optional (1-20); `message` is 1-1000 characters.

### Response shape

`answer`, `intent`, `products` (id, name, brand, category, **price and availability from PostgreSQL**, rating, specifications,
`relevance_score`, `rank`), `comparison` (when asked), `follow_up_questions`, `general_advice` (generic guidance kept apart from
catalogue facts), `sources` (the products supplied to the model), `grounded`, `validation` (`status` + issue codes),
`warnings`, `request_id`.

Illustrative example (written by hand to show the shape; it is **not** captured output of a real run):

```json
{
  "answer": "The Aerion Campus Air [LAP-2] costs ₹30,000 and is in stock. It is a lightweight student laptop.",
  "intent": {"intent_type": "recommendation", "category": "laptop", "max_budget": "80000.00", "required_features": ["programming"], "...": "..."},
  "products": [{"product_id": "LAP-2", "name": "Campus Air", "price": "30000.00", "availability": "in_stock", "relevance_score": 0.61, "rank": 1, "...": "..."}],
  "grounded": true,
  "validation": {"status": "passed", "issues": []},
  "request_id": "0b6c0f0e5c7e4c1fb0b6d1c1e7a7c1de"
}
```

## How it works

```
message -> IntentService (Claude, forced tool call, Pydantic-validated, normalized against the catalogue)
        -> HybridRetrievalService (Module 4: ChromaDB candidates, PostgreSQL filters + authoritative rows)
        -> ContextBuilder (compact JSON built only from the PostgreSQL rows, size-capped)
        -> RAGService (Claude, forced tool call -> structured answer)
        -> ResponseValidator (deterministic checks against the same rows)
        -> response
```
Off-topic messages, product types the store does not sell, and "no matching products" are answered deterministically without a
second Claude call. General buying advice runs with an empty product set, so any product claim in it is rejected.

## Grounding and validation

The prompt tells Claude to use only the supplied records, but accuracy does **not** rely on that. `ResponseValidator` checks:
product IDs (every recommended/cited ID must be a retrieved product), prices (each rupee amount must equal the price of the
product the sentence is about, the customer's budget, or a difference of two prices), availability claims ("in stock",
"out of stock", "discontinued" must match the database, including pronoun follow-ups like "It is in stock"),
numbers-with-units and star ratings (must exist in that product's record; 1TB = 1024GB is understood) and every cell of a
comparison table. A sentence with an unsupported claim is **dropped, never rewritten**; `validation.status` is then
`repaired`. If too little survives, or Claude's output is malformed, a deterministic answer built from database fields replaces it
(`status: "fallback"`). Product cards in `products` are always rendered from PostgreSQL, never from model text.

Limits: the validator verifies the claim types above. It cannot prove arbitrary prose true (for example "great for gaming");
`grounded: true` means every checked product fact was verified, not that all wording was. Customer text is wrapped in tags
and told to be treated as data (prompt-injection resistance), which reduces but does not eliminate that risk.

## Error behaviour

| Situation | HTTP | `error.code` |
|---|---|---|
| key or model not configured | 503 | `assistant_not_configured` |
| invalid key / permission / bad request to Anthropic (not retried) | 502 | `assistant_upstream_error` |
| Anthropic rate limit (retried, then) | 429 | `assistant_rate_limited` |
| timeout (retried, then) | 504 | `assistant_timeout` |
| Anthropic outage / network error (retried, then) | 503 | `assistant_unavailable` |
| unusable model output and no products to fall back on | 502 | `assistant_malformed_response` |
| validator crashed | 502 | `assistant_validation_failed` |
| embedding / vector index / database problem | 503 | `embedding_unavailable`, `vector_store_unavailable`, `retrieval_unavailable` |
| product data cannot be prepared | 500 | `context_build_failed` |

Messages are generic: no key, stack trace, model name or setting reaches the client (details are in the server log with the
`request_id`). The assistant only *reads* PostgreSQL and ChromaDB, so a failed Claude call cannot corrupt either.

## Logging

Each request logs `assistant_request_completed` with `intent_type`, `retrieval_ms`, `claude_ms`, `claude_calls`, `total_ms`,
`retrieved_count`, `llm_model`, `input_tokens`, `output_tokens`, `validation_outcome` and `validation_issues`; failures log
`assistant_request_failed` with `error_category`. Customer messages, prompts and keys are never logged.

## Tests (Windows PowerShell, from `backend\`)

```powershell
pytest -m "not db"                  # everything that needs no PostgreSQL, including all Module 5 tests (no network, no key)
pytest tests/unit/test_response_validator.py -v
pytest                              # also the database suite (needs TEST_DATABASE_URL, see Module 2)
```
Regular tests use a fake Claude client and a fake SDK; they never call Anthropic and never need a key.

Optional real-API test (costs a little; skipped unless all three are set in the shell):

```powershell
$env:RUN_LIVE_CLAUDE_TESTS = "1"; $env:ANTHROPIC_API_KEY = "your-key"; $env:ANTHROPIC_MODEL = "claude-sonnet-5-5"
pytest tests/live -m live -v
```
