"""Thin wrappers around the four engines + JSON-on-disk persistence layer.

The frontend calls FastAPI; FastAPI calls these functions; these functions
import the engine modules in-process and read/write the same JSON files the
CLIs already produce.

Engine 1 lives in a directory with a literal space (`engine 1/`) so we use
`importlib` to load it. Engine 3 / Engine 4 are normal packages.
"""
from __future__ import annotations

import json
import os
import importlib
import re
from collections import Counter
from dataclasses import asdict
from pathlib import Path

# Resolve repo root so paths work no matter where uvicorn is launched from.
REPO_ROOT = Path(__file__).resolve().parent.parent

# Engine 1 has a space in the directory name -> import via importlib.
import sys
sys.path.insert(0, str(REPO_ROOT))
_engine1 = importlib.import_module("engine 1")  # the package's __init__.py

from models import (
    AuthenticityReport,
    BrandProfile,
    FunnelReport,
    InfluencerProfile,
    InfluencerScore,
    InfluencerSentiment,
    from_json,
    to_json,
)
from engine3.scorer import score_one
from engine3.weights import list_profiles
from engine4.matcher import match_brand


# ─────────────────────────────────────────────────────────────────────
# Paths
# ─────────────────────────────────────────────────────────────────────

ENGINE1_OUTPUT = REPO_ROOT / "engine 1" / "output"
ENGINE2_OUTPUT = REPO_ROOT / "engine2" / "output"
ENGINE3_OUTPUT = REPO_ROOT / "engine3" / "output"
ENGINE4_OUTPUT = REPO_ROOT / "engine4" / "output"
ADMIN_STATE_FILE = ENGINE1_OUTPUT / "admin_state.json"


# ─────────────────────────────────────────────────────────────────────
# Engine 2 — run as subprocess to avoid loading heavy NLP models into
# the uvicorn process. Falls back gracefully if it fails.
#
# Subprocess Python:
#   ENGINE2_PYTHON env var > sys.executable. Set ENGINE2_PYTHON when uvicorn
#   runs in a different conda env than the one with torch+transformers
#   (e.g. uvicorn in `base`, engine 2 deps in `hackenit`).
# ─────────────────────────────────────────────────────────────────────

import logging
import subprocess
import threading
import time

_svc_logger = logging.getLogger("backend.services")

ENGINE2_CACHE = REPO_ROOT / ".cache" / "engine2.sqlite"
ENGINE2_TIMEOUT_SEC = int(os.environ.get("ENGINE2_TIMEOUT_SEC", "900"))  # 15 min

# In-memory engine 2 job status registry. Keyed by username.
# Values: {"status": "idle"|"queued"|"running"|"done"|"failed",
#          "started_at"?, "finished_at"?, "error"?}
_engine2_status: dict[str, dict] = {}
_engine2_status_lock = threading.Lock()


def _engine2_python() -> str:
    """Resolve which Python interpreter to use for the engine 2 subprocess.

    Priority: ENGINE2_PYTHON env var > sys.executable. ENGINE2_PYTHON lets
    operators point uvicorn (base env) at a different env (e.g. hackenit)
    that has torch + transformers + bitsandbytes installed.
    """
    return os.environ.get("ENGINE2_PYTHON") or sys.executable


def _engine2_preflight(python_exe: str | None = None) -> tuple[bool, str]:
    """Quick sanity check that the chosen Python can import torch+transformers.

    Returns (ok, message). Call once at process start (and optionally before
    every run) so a wrong-env setup surfaces immediately instead of hanging
    on model load until the timeout fires.
    """
    py = python_exe or _engine2_python()
    probe = (
        "import sys, importlib;"
        "[importlib.import_module(m) for m in ('torch','transformers')];"
        "print('OK')"
    )
    try:
        result = subprocess.run(
            [py, "-c", probe],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except Exception as exc:
        return False, f"preflight crashed: {exc}"
    if result.returncode == 0 and "OK" in (result.stdout or ""):
        return True, "ok"
    return False, (result.stderr or result.stdout or "preflight returned non-zero").strip()[-500:]


def get_engine2_status(username: str, platform: str = "instagram") -> dict:
    """Return current engine 2 job status for a username (copy, thread-safe).

    If no in-memory entry exists (e.g. the server was restarted, or this
    profile was processed before the new background path landed) we fall
    back to inspecting disk: presence of the sentiment JSON means the
    Engine 2 pass already ran, so report "done"; otherwise "idle".
    """
    with _engine2_status_lock:
        snapshot = _engine2_status.get(username)
        if snapshot is not None:
            return dict(snapshot)
    # No in-memory tracking — infer from disk.
    sent_path = ENGINE2_OUTPUT / f"{username}_{platform}_sentiment.json"
    return {"status": "done" if sent_path.exists() else "idle"}


def _set_engine2_status(username: str, **kwargs) -> None:
    with _engine2_status_lock:
        cur = _engine2_status.get(username, {})
        cur.update(kwargs)
        _engine2_status[username] = cur


def _run_engine2_for_profile(username: str, platform: str) -> bool:
    """Run Engine 2 (sentiment + authenticity + funnel) for a single profile
    as a subprocess. Streams stdout/stderr line-by-line into the backend
    logger so failures surface in seconds rather than at the timeout.

    Returns True on success, False otherwise. Does NOT raise.
    """
    profile_path = ENGINE1_OUTPUT / f"{username}_{platform}.json"
    if not profile_path.exists():
        _svc_logger.warning("Engine 2: profile %s not found, skipping", profile_path)
        return False

    stem = f"{username}_{platform}"
    out_sent = str(ENGINE2_OUTPUT / f"{stem}_sentiment.json")
    out_auth = str(ENGINE2_OUTPUT / f"{stem}_authenticity.json")
    out_funnel = str(ENGINE2_OUTPUT / f"{stem}_funnel.json")

    py = _engine2_python()
    cmd = [
        py, "-m", "engine2.pipeline",
        "--input", str(profile_path),
        "--output-sentiment", out_sent,
        "--output-authenticity", out_auth,
        "--output-funnel", out_funnel,
        "--cache", str(ENGINE2_CACHE),
    ]
    _svc_logger.info("Engine 2: starting for @%s (%s) using %s …", username, platform, py)

    started = time.monotonic()
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(REPO_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,  # line-buffered
        )
    except Exception as exc:
        _svc_logger.error("Engine 2: failed to spawn subprocess: %s", exc)
        return False

    try:
        # Stream output until process exits or timeout.
        deadline = started + ENGINE2_TIMEOUT_SEC
        assert proc.stdout is not None
        for line in proc.stdout:
            _svc_logger.info("[engine2:%s] %s", username, line.rstrip())
            if time.monotonic() > deadline:
                _svc_logger.error("Engine 2: deadline exceeded, killing subprocess for @%s", username)
                proc.kill()
                proc.wait(timeout=10)
                return False
        proc.wait(timeout=max(1, int(deadline - time.monotonic())))
    except subprocess.TimeoutExpired:
        _svc_logger.error("Engine 2: timed out for @%s after %ds", username, ENGINE2_TIMEOUT_SEC)
        try:
            proc.kill()
        except Exception:
            pass
        return False
    except Exception as exc:
        _svc_logger.error("Engine 2: streaming error for @%s: %s", username, exc)
        try:
            proc.kill()
        except Exception:
            pass
        return False

    elapsed = time.monotonic() - started
    if proc.returncode != 0:
        _svc_logger.error("Engine 2 failed for @%s (exit %d, %.1fs)", username, proc.returncode, elapsed)
        return False
    _svc_logger.info("Engine 2: done for @%s in %.1fs", username, elapsed)
    return True


def _rescore_engine3(username: str, platform: str) -> None:
    """Re-run Engine 3 scoring for a profile, picking up whatever Engine 2
    outputs are now on disk. Writes the score JSON. Called after the
    background Engine 2 job finishes so the frontend's next fetch reflects
    the full sentiment/authenticity/funnel signals."""
    profile_path = _influencer_file(username, platform)
    if not profile_path.exists():
        _svc_logger.warning("Engine 3 rescore: profile not found for @%s", username)
        return
    profile = from_json(InfluencerProfile, str(profile_path))

    sentiment, authenticity, funnel = _load_engine2_outputs(username, platform)

    # Mirror the audience-country enrichment in ingest_influencer so a
    # background rescore produces the same audience signal that a
    # synchronous run would.
    if sentiment is not None and getattr(sentiment, "comment_darija_ratio", 0) > 0.05:
        from importlib import import_module
        _u = import_module("engine 1.utils")
        captions = [p.text for p in (profile.posts or []) if p.text]
        comments_text = [
            c.text for p in (profile.posts or []) for c in (p.comments or []) if c.text
        ]
        all_hashtags = [h for p in (profile.posts or []) for h in (p.hashtags or [])]
        enriched = _u.infer_audience_countries(
            bio=profile.bio,
            captions=captions,
            hashtags=all_hashtags,
            comments_text=comments_text,
            primary_country=profile.country,
            comment_darija_ratio=sentiment.comment_darija_ratio,
        )
        if enriched and enriched != profile.audience_top_countries:
            profile.audience_top_countries = enriched
            to_json(profile, str(profile_path))

    result = score_one(profile, sentiment=sentiment, auth=authenticity, funnel=funnel)
    payload = {
        "score": asdict(result["score"]),
        "verdicts": result["verdicts"],
        "weakest_component": result["weakest_component"],
        "weight_profile_used": result["weight_profile_used"],
        "sentiment_available": result["sentiment_available"],
        "funnel_available": result.get("funnel_available", False),
        "engagement_confidence": result.get("engagement_confidence", "unknown"),
        "engagement_meta": result.get("engagement_meta", {}),
        "conversion_provenance": result.get("conversion_provenance", {}),
        "audience_examples": result.get("audience_examples", {}),
    }
    score_path = _score_file(username)
    score_path.parent.mkdir(parents=True, exist_ok=True)
    with open(score_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def run_engine2_and_rescore(username: str, platform: str) -> None:
    """Background task entrypoint: run Engine 2, then re-score Engine 3.

    Updates the in-memory status registry so /api/influencers/{u}/engine2-status
    reflects progress. Never raises — failures are recorded as status=failed.
    """
    _set_engine2_status(
        username,
        status="running",
        started_at=time.time(),
        error=None,
        finished_at=None,
    )
    try:
        ok = _run_engine2_for_profile(username, platform)
        if not ok:
            _set_engine2_status(username, status="failed", finished_at=time.time(),
                                error="engine2 subprocess did not complete successfully")
            return
        _rescore_engine3(username, platform)
        _set_engine2_status(username, status="done", finished_at=time.time())
    except Exception as exc:
        _svc_logger.exception("Engine 2 background job crashed for @%s", username)
        _set_engine2_status(username, status="failed", finished_at=time.time(), error=str(exc))


def _load_engine2_outputs(
    username: str, platform: str
) -> tuple[InfluencerSentiment | None, AuthenticityReport | None, FunnelReport | None]:
    """Return (sentiment, authenticity, funnel) loaded from engine2/output/.
    Any of them may be None if the corresponding file is missing or unreadable —
    Engine 3 degrades gracefully (sentiment weight redistributes; authenticity
    falls back to fake_followers_ratio only; funnel-derived signals are skipped)."""
    sent_path = ENGINE2_OUTPUT / f"{username}_{platform}_sentiment.json"
    auth_path = ENGINE2_OUTPUT / f"{username}_{platform}_authenticity.json"
    funnel_path = ENGINE2_OUTPUT / f"{username}_{platform}_funnel.json"

    sentiment: InfluencerSentiment | None = None
    authenticity: AuthenticityReport | None = None
    funnel: FunnelReport | None = None
    if sent_path.exists():
        try:
            sentiment = from_json(InfluencerSentiment, str(sent_path))
        except Exception:
            sentiment = None
    if auth_path.exists():
        try:
            authenticity = from_json(AuthenticityReport, str(auth_path))
        except Exception:
            authenticity = None
    if funnel_path.exists():
        try:
            funnel = from_json(FunnelReport, str(funnel_path))
        except Exception:
            funnel = None
    return sentiment, authenticity, funnel


# ─────────────────────────────────────────────────────────────────────
# Influencer ingestion + lookup
# ─────────────────────────────────────────────────────────────────────

def _influencer_file(username: str, platform: str) -> Path:
    return ENGINE1_OUTPUT / f"{username}_{platform}.json"


def _score_file(username: str) -> Path:
    return ENGINE3_OUTPUT / f"{username}_score.json"


def ingest_influencer(
    username: str, platform: str = "instagram", force: bool = False
) -> tuple[dict, bool]:
    """Run Engine 1 (collection) + Engine 3 (scoring) for a single creator.

    Engine 2 is heavy (NLP models, ~1–3 min) so it's NOT run inline anymore:
    if its outputs are missing this function returns immediately with an
    Engine-3 score computed from whatever signals are currently available
    and signals to the caller (via the second tuple element) that Engine 2
    should be kicked off in the background. The caller is expected to
    schedule `run_engine2_and_rescore` so the score JSON is rewritten with
    full Engine 2 signals once the background job completes.

    Returns (payload, engine2_should_run_async).
    """
    profile_path = _influencer_file(username, platform)
    score_path = _score_file(username)

    if force or not profile_path.exists():
        profile = _engine1.collect_influencer(username, platform)
        if profile is None:
            raise RuntimeError(f"Engine 1 failed to collect @{username} on {platform}")
    else:
        profile = from_json(InfluencerProfile, str(profile_path))

    engine2_present = (ENGINE2_OUTPUT / f"{username}_{platform}_sentiment.json").exists()
    engine2_should_run_async = force or not engine2_present

    if force or not score_path.exists() or engine2_should_run_async:
        # Score with whatever Engine 2 outputs we currently have. If they're
        # missing we still emit a partial score now (sentiment/funnel weight
        # redistributes via score_one) — the background rescore will overwrite.
        sentiment, authenticity, funnel = _load_engine2_outputs(username, platform)

        if sentiment is not None and getattr(sentiment, "comment_darija_ratio", 0) > 0.05:
            from importlib import import_module
            _u = import_module("engine 1.utils")
            captions = [p.text for p in (profile.posts or []) if p.text]
            comments_text = [
                c.text for p in (profile.posts or []) for c in (p.comments or []) if c.text
            ]
            all_hashtags = [h for p in (profile.posts or []) for h in (p.hashtags or [])]
            enriched = _u.infer_audience_countries(
                bio=profile.bio,
                captions=captions,
                hashtags=all_hashtags,
                comments_text=comments_text,
                primary_country=profile.country,
                comment_darija_ratio=sentiment.comment_darija_ratio,
            )
            if enriched and enriched != profile.audience_top_countries:
                profile.audience_top_countries = enriched
                to_json(profile, str(profile_path))

        result = score_one(profile, sentiment=sentiment, auth=authenticity, funnel=funnel)
        payload = {
            "score": asdict(result["score"]),
            "verdicts": result["verdicts"],
            "weakest_component": result["weakest_component"],
            "weight_profile_used": result["weight_profile_used"],
            "sentiment_available": result["sentiment_available"],
            "funnel_available": result.get("funnel_available", False),
            "engagement_confidence": result.get("engagement_confidence", "unknown"),
            "engagement_meta": result.get("engagement_meta", {}),
            "conversion_provenance": result.get("conversion_provenance", {}),
            "audience_examples": result.get("audience_examples", {}),
        }
        score_path.parent.mkdir(parents=True, exist_ok=True)
        with open(score_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    else:
        with open(score_path, encoding="utf-8") as f:
            payload = json.load(f)

    return {
        "profile": asdict(profile),
        **payload,
    }, engine2_should_run_async


def list_influencer_files() -> list[Path]:
    if not ENGINE1_OUTPUT.is_dir():
        return []
    files = []
    for f in sorted(ENGINE1_OUTPUT.iterdir()):
        if not f.suffix == ".json":
            continue
        if f.name.startswith("brand_") or f.name == "admin_state.json":
            continue
        if "_instagram." in f.name or "_tiktok." in f.name:
            files.append(f)
    return files


def list_influencers(include_hidden: bool = False) -> list[dict]:
    """Lightweight summary list for the brand/admin grid."""
    admin_state = _load_admin_state()
    out = []
    for f in list_influencer_files():
        try:
            profile = from_json(InfluencerProfile, str(f))
        except Exception:
            continue

        score_path = _score_file(profile.username)
        score_payload: dict = {}
        if score_path.exists():
            try:
                with open(score_path, encoding="utf-8") as sp:
                    score_payload = json.load(sp)
            except Exception:
                score_payload = {}

        hidden = bool(admin_state.get(profile.username, {}).get("hidden", False))
        if hidden and not include_hidden:
            continue

        score = score_payload.get("score", {})
        verdicts = score_payload.get("verdicts", {})
        out.append({
            "username": profile.username,
            "platform": profile.platform,
            "full_name": profile.full_name,
            "niche": profile.niche,
            "country": profile.country,
            "city": profile.city,
            "tier": score.get("tier", ""),
            "followers": profile.followers,
            "engagement_rate": profile.engagement_rate,
            "fake_followers_ratio": profile.fake_followers_ratio,
            "overall_score": score.get("overall_score", 0.0),
            "conversion_score": score.get("conversion_score", 0.0),
            "conversion_verdict": verdicts.get("conversion", {}).get("label", ""),
            "overall_verdict": verdicts.get("overall", {}).get("label", ""),
            "hidden": hidden,
        })
    return out


def get_influencer_full(username: str) -> dict:
    """Find the influencer's profile + score regardless of platform suffix."""
    for f in list_influencer_files():
        if f.name.startswith(f"{username}_"):
            profile = from_json(InfluencerProfile, str(f))
            score_payload = {}
            score_path = _score_file(username)
            if score_path.exists():
                with open(score_path, encoding="utf-8") as sp:
                    score_payload = json.load(sp)
            admin_state = _load_admin_state()
            return {
                "profile": asdict(profile),
                **score_payload,
                "hidden": bool(admin_state.get(username, {}).get("hidden", False)),
            }
    raise KeyError(f"Influencer @{username} not found")


# ─────────────────────────────────────────────────────────────────────
# Brand ingestion + lookup
# ─────────────────────────────────────────────────────────────────────

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(name: str) -> str:
    s = _SLUG_RE.sub("_", (name or "").strip().lower()).strip("_")
    return s or "brand"


def _brand_file_for_slug(slug: str) -> Path:
    return ENGINE1_OUTPUT / f"brand_{slug}.json"


def _normalize_handle(value: str | None, kind: str) -> str:
    """Accept either a bare handle ("glovo_tn", "@glovo_tn") OR a full URL
    ("https://www.instagram.com/glovo_tn/") and return what each downstream
    collector expects.

    For "instagram" / "tiktok" / "youtube" we collapse to the bare handle,
    because engine 1's social-API clients pass it straight to providers
    that reject URLs (Instagram's user_info errored 463 on the full URL).

    For "facebook" / "linkedin" we keep the URL form when given, since
    engine 1 stores those as `*_url` fields.
    """
    if not value:
        return ""
    v = value.strip()
    is_url = v.startswith(("http://", "https://"))
    if kind in ("facebook", "linkedin"):
        return v  # URL or bare slug — both fine for *_url fields
    # IG/TT/YT: extract handle if URL, else strip leading @
    if is_url:
        try:
            from urllib.parse import urlparse
            path = urlparse(v).path.strip("/")
            if path:
                first = path.split("/", 1)[0]
                return first.lstrip("@")
        except Exception:
            pass
    return v.lstrip("@")


def _normalize_url_for_cache(url: str) -> str:
    """Lower-case, strip trailing slash, drop scheme so cache lookups are
    tolerant to http/https + trailing-slash variations."""
    if not url:
        return ""
    u = url.strip().lower().rstrip("/")
    for prefix in ("https://", "http://"):
        if u.startswith(prefix):
            u = u[len(prefix):]
            break
    return u


def _find_cached_brand_by_url(website_url: str) -> dict | None:
    """Scan engine 1 output for an existing brand_*.json whose website_url
    matches. Returns {slug, brand} payload if found, else None."""
    if not website_url or not ENGINE1_OUTPUT.is_dir():
        return None
    target = _normalize_url_for_cache(website_url)
    if not target:
        return None
    for f in sorted(ENGINE1_OUTPUT.iterdir()):
        if not (f.name.startswith("brand_") and f.suffix == ".json"):
            continue
        try:
            brand = from_json(BrandProfile, str(f))
        except Exception:
            continue
        if _normalize_url_for_cache(brand.website_url) == target:
            slug = f.stem.replace("brand_", "", 1)
            return {"slug": slug, "brand": asdict(brand), "from_cache": True}
    return None


def ingest_brand(
    website_url: str = "",
    instagram: str = "",
    tiktok: str = "",
    facebook: str = "",
    youtube: str = "",
    linkedin: str = "",
    force: bool = False,
) -> dict:
    """Collect a brand profile from any combination of website + socials.
    All inputs are optional; at least one should be provided in practice
    (engine 1's collector decides what to enrich from what's available).

    Inputs may be bare handles OR full URLs — `_normalize_handle` collapses
    URL inputs to bare handles for IG/TT/YT so engine 1's API clients
    don't pass URL strings to endpoints that only accept usernames.

    If a brand JSON already exists for this website_url, return it from
    cache (skips re-scraping and preserves any manual edits). Pass
    force=True to re-scrape and overwrite the cache."""
    if not force:
        cached = _find_cached_brand_by_url(website_url or "")
        if cached is not None:
            return cached
    profile = _engine1.collect_brand_profile(
        (website_url or "").strip(),
        instagram=_normalize_handle(instagram, "instagram"),
        tiktok=_normalize_handle(tiktok, "tiktok"),
        facebook=_normalize_handle(facebook, "facebook"),
        youtube=_normalize_handle(youtube, "youtube"),
        linkedin=_normalize_handle(linkedin, "linkedin"),
    )
    return {"slug": _slugify(profile.brand_name), "brand": asdict(profile), "from_cache": False}


def list_brands() -> list[dict]:
    if not ENGINE1_OUTPUT.is_dir():
        return []
    out = []
    for f in sorted(ENGINE1_OUTPUT.iterdir()):
        if not f.name.startswith("brand_") or f.suffix != ".json":
            continue
        slug = f.stem.replace("brand_", "", 1)
        try:
            brand = from_json(BrandProfile, str(f))
        except Exception:
            continue
        out.append({
            "slug": slug,
            "brand_name": brand.brand_name,
            "industry": brand.industry,
            "target_country": brand.target_country,
            "campaign_goal": brand.campaign_goal,
            "logo_url": brand.logo_url,
        })
    return out


def get_brand(slug: str) -> dict:
    path = _brand_file_for_slug(slug)
    if not path.exists():
        raise KeyError(f"Brand '{slug}' not found")
    brand = from_json(BrandProfile, str(path))
    return {"slug": slug, "brand": asdict(brand)}


def update_brand(slug: str, patch: dict) -> dict:
    path = _brand_file_for_slug(slug)
    if not path.exists():
        raise KeyError(f"Brand '{slug}' not found")
    brand = from_json(BrandProfile, str(path))
    for k, v in patch.items():
        if hasattr(brand, k) and v is not None:
            setattr(brand, k, v)
    to_json(brand, str(path))
    return {"slug": slug, "brand": asdict(brand)}


# ─────────────────────────────────────────────────────────────────────
# Match (Engine 4)
# ─────────────────────────────────────────────────────────────────────

def _load_all_profiles_and_scores() -> tuple[
    list[InfluencerProfile],
    dict[str, InfluencerScore],
    dict[str, FunnelReport],
    dict[str, InfluencerSentiment],
    dict[str, str],
]:
    """Walk Engine 1 + Engine 2 + Engine 3 outputs and assemble the per-creator
    lookups Engine 4 consumes:
      - profiles + scores (always required)
      - funnel + sentiment (optional — Engine 4 degrades when missing)
      - engagement_confidence (string label from Engine 3 — drives ROI clamp)
    """
    profiles: list[InfluencerProfile] = []
    scores: dict[str, InfluencerScore] = {}
    funnel_lookup: dict[str, FunnelReport] = {}
    sentiment_lookup: dict[str, InfluencerSentiment] = {}
    eng_conf_lookup: dict[str, str] = {}

    for f in list_influencer_files():
        try:
            p = from_json(InfluencerProfile, str(f))
        except Exception:
            continue
        profiles.append(p)
        sent, _, funnel = _load_engine2_outputs(p.username, p.platform)
        if sent is not None:
            sentiment_lookup[p.username] = sent
        if funnel is not None:
            funnel_lookup[p.username] = funnel

    if ENGINE3_OUTPUT.is_dir():
        for f in ENGINE3_OUTPUT.iterdir():
            if not f.name.endswith("_score.json"):
                continue
            try:
                with open(f, encoding="utf-8") as fp:
                    data = json.load(fp)
                s = InfluencerScore(**data["score"])
                scores[s.username] = s
                eng_conf_lookup[s.username] = data.get("engagement_confidence", "unknown") or "unknown"
            except Exception:
                continue
    return profiles, scores, funnel_lookup, sentiment_lookup, eng_conf_lookup


def _serialize_result(r: dict) -> dict:
    return {
        "match": asdict(r["match"]),
        "dimensions": r["dimensions"],
        "cosines": r.get("cosines", {}),
        "contributions": r.get("contributions", {}),
        "risk_components": r.get("risk_components", {}),
        "roi_tier": r["roi_tier"],
        "roi_confidence": r.get("roi_confidence", "unknown"),
        "weight_profile_used": r.get("weight_profile_used", ""),
        "dropped_signals": r.get("dropped_signals", []),
    }


def _serialize_rejection(username: str, rejection: dict | str) -> dict:
    """Filters now emit dicts; legacy callers may still pass strings."""
    from engine4.explainer import format_rejection
    if isinstance(rejection, str):
        return {
            "username": username,
            "kind": rejection,
            "message": format_rejection({"kind": rejection}),
        }
    out = {"username": username}
    out.update(rejection)
    if "message" not in out:
        out["message"] = format_rejection(rejection)
    return out


def match_pair(
    brand_slug: str,
    influencer_username: str,
    *,
    goal_override: str | None = None,
    role: str = "brand",
) -> dict:
    """Run Engine 4 against a single (brand, creator) pair.

    Implementation: filter the loaded creator list down to the requested one,
    then call match_brand. Returns the single result dict (or raises if rejected).
    `goal_override` lets the caller force a what-if profile (T3.18).
    """
    brand_path = _brand_file_for_slug(brand_slug)
    if not brand_path.exists():
        raise KeyError(f"Brand '{brand_slug}' not found")
    brand = from_json(BrandProfile, str(brand_path))

    profiles, scores, funnels, sentiments, eng_confs = _load_all_profiles_and_scores()
    profiles = [p for p in profiles if p.username == influencer_username]
    if not profiles:
        raise KeyError(f"Influencer @{influencer_username} not found / not scored")

    report = match_brand(
        brand, profiles, scores,
        top_n=1, min_score=0.0,
        funnel_lookup=funnels, sentiment_lookup=sentiments,
        engagement_confidence_lookup=eng_confs,
        goal_override=goal_override,
        role=role,
    )
    if report["results"]:
        r = report["results"][0]
        return {**_serialize_result(r), "rejected": False}

    rejection: dict = {}
    for u, rej in report["rejected"]:
        if u == influencer_username:
            rejection = rej if isinstance(rej, dict) else {"kind": rej, "message": str(rej)}
            break
    return {
        "match": None,
        "dimensions": {},
        "cosines": {},
        "contributions": {},
        "risk_components": {},
        "roi_tier": "",
        "roi_confidence": "",
        "weight_profile_used": "",
        "dropped_signals": [],
        "rejected": True,
        "reason": rejection.get("kind", "filtered_out"),
        "rejection": rejection or {"kind": "filtered_out", "message": "Filtered out."},
    }


def match_brand_top(
    brand_slug: str,
    top_n: int = 10,
    multi_country: bool = False,
    multi_tier: bool = False,
    *,
    goal_override: str | None = None,
    role: str = "brand",
) -> dict:
    brand_path = _brand_file_for_slug(brand_slug)
    if not brand_path.exists():
        raise KeyError(f"Brand '{brand_slug}' not found")
    brand = from_json(BrandProfile, str(brand_path))
    profiles, scores, funnels, sentiments, eng_confs = _load_all_profiles_and_scores()
    report = match_brand(
        brand, profiles, scores,
        top_n=top_n, multi_country=multi_country, multi_tier=multi_tier,
        funnel_lookup=funnels, sentiment_lookup=sentiments,
        engagement_confidence_lookup=eng_confs,
        goal_override=goal_override,
        role=role,
    )
    return {
        "results": [_serialize_result(r) for r in report["results"]],
        "total_evaluated": report["total_evaluated"],
        "total_passed_filters": report["total_passed_filters"],
        "weight_profile_used": report.get("weight_profile_used"),
        "rejected": [_serialize_rejection(u, rej) for u, rej in report["rejected"]],
    }


# ─────────────────────────────────────────────────────────────────────
# Admin state (visibility toggles)
# ─────────────────────────────────────────────────────────────────────

def _load_admin_state() -> dict:
    if not ADMIN_STATE_FILE.exists():
        return {}
    try:
        with open(ADMIN_STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_admin_state(state: dict) -> None:
    ADMIN_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(ADMIN_STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def set_visibility(username: str, hidden: bool) -> dict:
    state = _load_admin_state()
    entry = state.get(username, {})
    entry["hidden"] = bool(hidden)
    state[username] = entry
    _save_admin_state(state)
    return {"username": username, "hidden": entry["hidden"]}


# ─────────────────────────────────────────────────────────────────────
# KPI aggregation for admin dashboard
# ─────────────────────────────────────────────────────────────────────

def kpi_summary() -> dict:
    rows = list_influencers(include_hidden=True)
    n = len(rows)
    if n == 0:
        return {
            "total_influencers": 0,
            "total_hidden": 0,
            "avg_overall": 0.0,
            "avg_conversion": 0.0,
            "sentiment_coverage": 0.0,
            "conversion_dist": {},
            "niche_dist": {},
            "country_dist": {},
            "tier_dist": {},
        }

    avg_overall = sum(r["overall_score"] for r in rows) / n
    avg_conversion = sum(r["conversion_score"] for r in rows) / n
    hidden_count = sum(1 for r in rows if r["hidden"])

    conv_dist = Counter(r["conversion_verdict"] or "unknown" for r in rows)
    niche_dist = Counter((r["niche"] or "unknown").lower() for r in rows)
    country_dist = Counter((r["country"] or "unknown").upper() for r in rows)
    tier_dist = Counter(r["tier"] or "unknown" for r in rows)

    # Coverage: % of creators with engine 2 sentiment / funnel outputs available
    # (read from the saved score JSON's `sentiment_available` / `funnel_available`
    # flags so we don't double-walk the engine2/output directory).
    sentiment_present = 0
    funnel_present = 0
    low_confidence = 0
    for f in list_influencer_files():
        username = f.stem.rsplit("_", 1)[0]
        sp = _score_file(username)
        if sp.exists():
            try:
                with open(sp, encoding="utf-8") as fp:
                    data = json.load(fp)
                if data.get("sentiment_available"):
                    sentiment_present += 1
                if data.get("funnel_available"):
                    funnel_present += 1
                if data.get("engagement_confidence") == "low":
                    low_confidence += 1
            except Exception:
                pass

    return {
        "total_influencers": n,
        "total_hidden": hidden_count,
        "avg_overall": round(avg_overall, 2),
        "avg_conversion": round(avg_conversion, 2),
        "sentiment_coverage": round(sentiment_present / n, 4) if n else 0.0,
        "funnel_coverage": round(funnel_present / n, 4) if n else 0.0,
        "low_confidence_count": low_confidence,
        "conversion_dist": dict(conv_dist),
        "niche_dist": dict(niche_dist),
        "country_dist": dict(country_dist),
        "tier_dist": dict(tier_dist),
    }


def list_weight_profiles() -> list[str]:
    return list_profiles()
