# Veritas
Prediction-market exposure intelligence: see every bet on your company, and know when someone inside is betting.

## Run locally
```
cd pipeline
uv sync
uv run pytest
uv run ruff check .
uv run mypy veritas
```
Copy `.env.example` to `.env` and fill it in. Plans live one folder up.
