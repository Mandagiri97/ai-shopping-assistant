# AI Shopping Assistant: Backend

Module 1: FastAPI application skeleton (config, logging, request IDs, error handling, tests).

## Setup (from the `backend/` folder)

```bash
python -m venv .venv
source .venv/bin/activate            # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
cp .env.example .env                 # Windows: copy .env.example .env
```

## Run the app

```bash
uvicorn app.main:create_app --factory --reload
```
- Health check: http://localhost:8000/health
- Interactive API docs: http://localhost:8000/docs (disabled when `APP_ENV=production`)

## Run the tests

```bash
pytest              # everything
pytest tests/unit   # unit tests only
pytest -v           # verbose
```

## Configuration (environment variables / `.env`)

| Variable | Values | Default |
|---|---|---|
| `APP_NAME` | any string | AI Shopping Assistant |
| `APP_ENV` | development, testing, production | development |
| `LOG_LEVEL` | DEBUG, INFO, WARNING, ERROR, CRITICAL | INFO |
| `LOG_FORMAT` | console, json | json |
