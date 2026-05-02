"""InfluBoost — FastAPI backend.

Wraps the four engines (1: collection, 2: NLP — async background, 3: scoring,
4: matching) behind a JSON API consumed by the Next.js frontend.

Run:
    uvicorn backend.main:app --reload --port 8000

If uvicorn is launched from a Python env that does NOT have torch +
transformers (e.g. base miniconda), set ENGINE2_PYTHON to point to the
env that does:

    set ENGINE2_PYTHON=C:\\Users\\ASUS\\miniconda3\\envs\\hackenit\\python.exe
    uvicorn backend.main:app --reload --port 8000

CORS is open for localhost:3000 in dev.
"""
from __future__ import annotations

import logging
from pathlib import Path

from dotenv import load_dotenv

# Load .env from repo root BEFORE importing services — engine 1's config.py
# reads ENSEMBLEDATA_API_TOKEN at import time.
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import services
from .visibility import filter_for_role, Role


_logger = logging.getLogger("backend.main")

app = FastAPI(title="InfluBoost API", version="0.2.0")


@app.on_event("startup")
def _engine2_startup_preflight() -> None:
    """Probe the Engine 2 Python env at boot. A failure here doesn't stop
    the server — Engine 2 is degradable — but it logs a loud warning so
    "engine 2 silently times out" never happens again."""
    py = services._engine2_python()
    ok, msg = services._engine2_preflight(py)
    if ok:
        _logger.info("Engine 2 preflight OK (python=%s)", py)
    else:
        _logger.warning(
            "Engine 2 preflight FAILED (python=%s): %s — set ENGINE2_PYTHON to a "
            "conda env with torch+transformers installed.", py, msg
        )

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─────────────────────────────────────────────────────────────────────
# Request bodies
# ─────────────────────────────────────────────────────────────────────

class IngestInfluencerBody(BaseModel):
    username: str
    platform: str = "instagram"
    force: bool = False


class IngestBrandBody(BaseModel):
    """All fields optional. The form may be submitted with whichever subset
    of social handles + website URL the brand actually has — engine 1
    enriches from whatever's provided.

    `force=True` re-scrapes and overwrites any cached brand JSON for this
    URL; default returns cache when the URL was already detected."""
    website_url: str | None = None
    instagram: str | None = None
    tiktok: str | None = None
    facebook: str | None = None
    youtube: str | None = None
    linkedin: str | None = None
    force: bool = False


class BrandPatchBody(BaseModel):
    brand_name: str | None = None
    industry: str | None = None
    target_audience_age: str | None = None
    target_audience_gender: str | None = None
    target_country: str | None = None
    brand_tone: str | None = None
    campaign_goal: str | None = None
    budget_range: str | None = None
    description: str | None = None
    keywords: list[str] | None = None
    content_categories: list[str] | None = None
    excluded_handles: list[str] | None = None


class MatchBody(BaseModel):
    brand_slug: str
    influencer_username: str
    goal_override: str | None = None
    role: str = "brand"


class VisibilityBody(BaseModel):
    username: str
    hidden: bool


# ─────────────────────────────────────────────────────────────────────
# Health
# ─────────────────────────────────────────────────────────────────────

@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "service": "influboost", "version": app.version}


# ─────────────────────────────────────────────────────────────────────
# Influencer
# ─────────────────────────────────────────────────────────────────────

@app.post("/api/influencers")
def ingest_influencer_route(
    body: IngestInfluencerBody,
    background_tasks: BackgroundTasks,
    role: Role = Query("influencer"),
) -> dict:
    """Ingest an influencer: Engine 1 + Engine 3 inline (fast), Engine 2 in
    the background (slow). Response includes `engine2_status` so the frontend
    can poll /api/influencers/{u}/engine2-status until it flips to "done"
    and re-fetch the score with full sentiment/authenticity/funnel signals."""
    try:
        payload, engine2_async = services.ingest_influencer(
            body.username, body.platform, force=body.force
        )
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))

    if engine2_async:
        # Mark queued synchronously so a fast follow-up GET sees the right state.
        services._set_engine2_status(body.username, status="queued")
        background_tasks.add_task(
            services.run_engine2_and_rescore, body.username, body.platform
        )
        engine2_status = "queued"
    else:
        engine2_status = services.get_engine2_status(body.username).get("status", "done")
    out = filter_for_role(payload, role)
    out["engine2_status"] = engine2_status
    return out


@app.get("/api/influencers")
def list_influencers_route(include_hidden: bool = Query(False)) -> list[dict]:
    return services.list_influencers(include_hidden=include_hidden)


@app.get("/api/influencers/{username}")
def get_influencer_route(username: str, role: Role = Query("admin")) -> dict:
    try:
        payload = services.get_influencer_full(username)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))
    out = filter_for_role(payload, role)
    out["engine2_status"] = services.get_engine2_status(username).get("status", "idle")
    return out


@app.get("/api/influencers/{username}/engine2-status")
def engine2_status_route(username: str) -> dict:
    """Polled by the frontend after a POST /api/influencers to know when the
    background NLP pass has finished and the score JSON is up to date."""
    return services.get_engine2_status(username)


# ─────────────────────────────────────────────────────────────────────
# Brand
# ─────────────────────────────────────────────────────────────────────

@app.post("/api/brands")
def ingest_brand_route(body: IngestBrandBody) -> dict:
    # Coalesce None → "" so engine 1 collector receives strings only.
    return services.ingest_brand(
        body.website_url or "",
        instagram=body.instagram or "",
        tiktok=body.tiktok or "",
        facebook=body.facebook or "",
        youtube=body.youtube or "",
        linkedin=body.linkedin or "",
        force=body.force,
    )


@app.get("/api/brands")
def list_brands_route() -> list[dict]:
    return services.list_brands()


@app.get("/api/brands/{slug}")
def get_brand_route(slug: str) -> dict:
    try:
        return services.get_brand(slug)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.patch("/api/brands/{slug}")
def update_brand_route(slug: str, body: BrandPatchBody) -> dict:
    try:
        patch = body.model_dump(exclude_none=True)
        return services.update_brand(slug, patch)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ─────────────────────────────────────────────────────────────────────
# Match
# ─────────────────────────────────────────────────────────────────────

@app.post("/api/match")
def match_route(body: MatchBody) -> dict:
    try:
        return services.match_pair(
            body.brand_slug,
            body.influencer_username,
            goal_override=body.goal_override,
            role=body.role,
        )
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/api/brands/{slug}/matches")
def brand_matches_route(
    slug: str,
    top: int = Query(10),
    multi_country: bool = Query(False),
    multi_tier: bool = Query(False),
    goal: str | None = Query(None),
    role: Role = Query("brand"),
) -> dict:
    try:
        return services.match_brand_top(
            slug, top_n=top,
            multi_country=multi_country, multi_tier=multi_tier,
            goal_override=goal, role=role,
        )
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ─────────────────────────────────────────────────────────────────────
# Admin
# ─────────────────────────────────────────────────────────────────────

@app.get("/api/admin/kpis")
def kpis_route() -> dict:
    return services.kpi_summary()


@app.patch("/api/admin/visibility")
def visibility_route(body: VisibilityBody) -> dict:
    return services.set_visibility(body.username, body.hidden)


@app.get("/api/admin/profiles")
def list_weight_profiles_route() -> list[str]:
    return services.list_weight_profiles()
