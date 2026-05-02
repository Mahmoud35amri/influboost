"""
Engine 1 — Configuration
"""
import os
import logging
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

# ── Logging ──
logging.basicConfig(
    level=logging.INFO,
    format="[Engine 1] %(levelname)s — %(message)s"
)
log = logging.getLogger("engine1")

# ── API ──
API_TOKEN = os.getenv("ENSEMBLEDATA_API_TOKEN", "").strip()
if not API_TOKEN:
    log.warning(
        "ENSEMBLEDATA_API_TOKEN env var is not set. "
        "Set it before calling EnsembleData endpoints "
        "(brand_collector website scraping still works without it)."
    )

# ── Collection limits ──
# Instagram /post/comments with sorting=popular returns ~15 comments max.
# Recent sort can paginate but doubles unit cost — keep popular for now.
DEFAULT_POST_COUNT = 12       # recent posts per influencer
DEFAULT_COMMENT_COUNT = 15    # max comments per post (matches IG popular sort reality)
DEFAULT_IG_CHUNK_SIZE = 10    # IG /user/posts default — 1u per returned post
SCRAPE_TIMEOUT_MS = 15_000    # Playwright page load timeout
JS_RENDER_WAIT_MS = 3_000     # extra wait for JS-heavy pages

# ── Output ──
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "output")
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ── Cache ──
CACHE_DIR = os.path.join(os.path.dirname(__file__), ".cache")
os.makedirs(CACHE_DIR, exist_ok=True)
