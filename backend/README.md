# InfluBoost — Backend

FastAPI sidecar that wraps the four engines (1: collection, 2: NLP — deferred,
3: scoring, 4: matching) behind a JSON API for the Next.js frontend.

## Run

```bash
pip install -r backend/requirements.txt
PYTHONIOENCODING=utf-8 uvicorn backend.main:app --reload --port 8000
```

OpenAPI docs auto-generated at <http://localhost:8000/docs>.

## Routes

| Method | Path | Purpose |
|---|---|---|
| GET    | `/api/health` | Health check |
| POST   | `/api/influencers` | Trigger Engine 1 + 3 for a creator (sync, ~60–90 s on cold cache) |
| GET    | `/api/influencers` | List all (non-hidden by default; `?include_hidden=true`) |
| GET    | `/api/influencers/{u}?role=influencer\|brand\|admin` | Role-filtered detail |
| POST   | `/api/brands` | Auto-scrape a brand by website URL |
| GET    | `/api/brands` | List brands |
| GET    | `/api/brands/{slug}` | Brand detail |
| PATCH  | `/api/brands/{slug}` | Edit brand fields |
| POST   | `/api/match` | Run Engine 4 on a single (brand, creator) pair |
| GET    | `/api/brands/{slug}/matches` | Top-N matches for a brand |
| GET    | `/api/admin/kpis` | Aggregated stats for the admin dashboard |
| PATCH  | `/api/admin/visibility` | Toggle a creator's `hidden` flag |
| GET    | `/api/admin/profiles` | List available cultural weight profiles |

## Data layer

There is no database — the JSON files Engines 1, 3, 4 write to disk *are*
the persistence layer. `engine 1/output/admin_state.json` stores
visibility toggles and is read by `engine4/filters.py:hidden_by_admin`.
