# Engine 1 — Audit Findings & Fix Plan

> Source for all unit costs: EnsembleData OpenAPI spec (`openapi.json`).
> Confirmed: no rate limiting, hard daily unit cap. Error **495 = "All daily units used"** is what we hit, not 429.

---

## 1. Audit findings

### 1.1 Quota burn — root cause of "3 tries hit limit"

`collect_brand(url)` with both IG and TT handles costs **~50 units per call**:

| Endpoint                    | Cost rule           | Per-call |
|-----------------------------|---------------------|----------|
| `/instagram/user/info`      | flat                | 3u       |
| `/instagram/user/posts`     | `#returned_posts`   | ~10u (depth=1, chunk=10) |
| `/instagram/post/comments`  | 2u × 12 posts       | 24u      |
| `/tt/user/info`             | flat                | 1u       |
| `/tt/user/posts`            | `1 + depth`         | 2u       |
| `/tt/post/comments`         | 1u × 10 posts       | 10u      |
| **Total**                   |                     | **~50u** |

Brand enrichment never reads comment text — only follower count, engagement rate, and hashtags.
**34 of those 50 units are pure waste.** 3 brand calls = 150u, which exhausts a typical free trial day.

### 1.2 No caching

Every retry pays full price. Every code-tweak iteration burns the same units again.

### 1.3 Leaked API token

`engine 1/config.py:15` ships a literal token as a fallback. Anyone with repo access has burned it.

### 1.4 Misleading constant

`DEFAULT_COMMENT_COUNT = 50` for IG, but `/instagram/post/comments` with `sorting="popular"` returns ~15 comments max regardless. The `[:50]` slice is dead code.

### 1.5 Fields with no data source

EnsembleData has **no endpoint** for any of these `InfluencerProfile` fields:
- `audience_age_split`, `audience_gender_split`, `audience_top_countries`
- `fake_followers_ratio`
- `follower_growth_rate`

They will stay empty unless we add a different data source.

### 1.6 Wrong error model

EnsembleData explicitly does **not** rate-limit. The error you hit was **495 (daily unit cap)**.
Therefore retry-with-backoff doesn't help — only **conservation** and **caching** do.

### 1.7 Smaller findings

- `classify_tier` imported but unused in both collectors.
- Brand filename slug uses only the first word → `"Eshop Ooredoo"` and `"Eshop X"` collide.
- `_parse_post` couples parsing with comment-fetch I/O — makes a "lite" mode harder than it needs to be.
- `posting_frequency` is hardcoded to `n/2` — should be `n / weeks_between_first_and_last_post`.
- `brand_collaborations` never populated; trivial regex for `@mentions` would fix it.
- `target_country` never inferred — could come for free from the website TLD.

---

## 2. Fix plan — URL/brand feature

### Phase A — Stop the bleed (the immediate goal)

| # | Change | File | Saves |
|---|---|---|---|
| 1 | Drop hardcoded token fallback; raise on missing env | `config.py` | (security) |
| 2 | Add `fetch_comments: bool = True` to `collect_instagram` / `collect_tiktok` | both collectors | n/a |
| 3 | `_enrich_from_socials` calls them with `fetch_comments=False` and `chunk_size=5` (IG) | `brand_collector.py` | **−34u per brand** |
| 4 | Disk cache (`engine 1/.cache/`) keyed by `(endpoint, params)` | new `cache.py` | re-runs free |
| 5 | At session start, log remaining quota via `/customer/get-used-units` (0u) | new `quota.py` | visibility |
| 6 | On error 495, raise `QuotaExhaustedError` with a clear message | `instagram_collector.py`, `tiktok_collector.py` | n/a |

**Cost after Phase A:** brand call drops from 50u → **~11u** (3+5+1+2). Re-runs are free.

### Phase B — Maximize field coverage (the "all features" goal)

| # | Field | Source we add |
|---|---|---|
| 1 | `target_country` | Website TLD (`.tn`→TN, `.ma`→MA, `.dz`→DZ, `.ly`→LY) + `<html lang>` + `og:locale` |
| 2 | `posting_frequency` | Real (weeks between earliest and latest post date) |
| 3 | `brand_collaborations` | Regex `@(\w+)` on captions, dedup |
| 4 | `content_style` | Top hashtags + media-type mix (image/video/carousel %) |
| 5 | `keywords` | Already done from meta; extend with top hashtags from social |

**Out of scope for Engine 1** (no data source available, document and move on):
`audience_age_split`, `audience_gender_split`, `audience_top_countries`,
`fake_followers_ratio`, `follower_growth_rate`,
`target_audience_age`, `target_audience_gender`, `campaign_goal`, `budget_range`.
These come from the user-confirmation step (the *"Is this you? Adjust anything that's wrong"* screen
in `theme3.md`) or post-hackathon data sources.

### Phase C — Cleanup

- Remove unused `classify_tier` imports.
- Fix brand filename slug (full slug, not first word).
- Set `DEFAULT_COMMENT_COUNT = 15` for IG to match what the API actually returns.
- Stop tracking `__pycache__/` (already in `.gitignore`, just untracked).
- Decouple `_parse_post` from comment fetching: parse first, fetch comments separately when requested.

---

## 3. After-fix budget

| Operation                     | Units | Notes |
|-------------------------------|-------|-------|
| Brand URL (cold)              | ~11   | Was 50 |
| Brand URL (cache hit)         | 0     | New |
| Influencer IG (cold, full)    | ~37   | Was 39; was 39u, now ~37 with chunk_size tuning |
| Influencer IG (cache hit)     | 0     | New |
| Influencer TT (cold, full)    | 13    | Same |
| Influencer TT (cache hit)     | 0     | New |
| Quota check                   | 0     | New, called at session start |

A 250u/day free tier becomes:
- **22 brand calls/day** (was 5)
- **6 cold IG influencers + unlimited cache hits** (was 6 cold, no cache)

---

## 4. Implementation order

1. `config.py` — drop token fallback + add cache dir
2. `cache.py` (new) — JSON-on-disk cache
3. `quota.py` (new) — `/customer/get-used-units` wrapper + startup log
4. `utils.py` — TLD→country helper
5. `instagram_collector.py` — `fetch_comments` flag, cache, 495 detection
6. `tiktok_collector.py` — same shape
7. `brand_collector.py` — call socials with `fetch_comments=False, chunk_size=5`; real `posting_frequency`; `brand_collaborations`; TLD-derived country
8. `collector.py` — log quota at session start; better filename slug
9. **Test with new API key** — single brand URL end-to-end
