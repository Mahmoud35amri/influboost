# InfluBoost — How every signal is computed

This file is the single source of truth for the judges' question
**"how do you know that?"**. Every metric we surface goes here, with:

- **Source** — the API field, scraping signal, or input that feeds it.
- **Calculation** — what we do to that source to produce the value we show.
- **Real / inferred** — is this a ground-truth value from an API, or a heuristic?
- **Surface** — where it shows up in the frontend (admin / brand / creator), or
  hidden if we use it internally.

## Pipeline at a glance

```
EnsembleData API   ─►  Engine 1 (collection + heuristic enrichment)
                              │
                              ├─►  engine 1/output/{user}_{platform}.json
                              │
                              ▼
   `python run_pipeline.py`   Engine 2 (NLP — sentiment + authenticity + funnel intent)
                              │   MARBERT + Atlas-Chat fallback. Pre-computed off
                              │   the request path because of the model load.
                              ├─►  engine2/output/{user}_{platform}_sentiment.json
                              ├─►  engine2/output/{user}_{platform}_authenticity.json
                              └─►  engine2/output/{user}_{platform}_funnel.json
                                       │
                                       ▼
   FastAPI  ────────────────►  Engine 3 (scoring) — reads engine 1 + engine 2 from disk
                                                    blends both into 7 components
                              │
                              ├─►  engine3/output/{user}_score.json
                              │
                              ▼
                              Engine 4 (matching) — brand × creator pairing
```

Engine 2 is consumed **opportunistically**: if the JSON files exist on disk
(produced by an earlier `run_pipeline.py` run), Engine 3 picks up the
sentiment, authenticity, and funnel-intent signals automatically. If they
don't exist, Engine 3 falls back to engine-1-only signals — sentiment weight
is redistributed across the other six components, authenticity uses
followers-only, conversion uses keyword v0.

---

## Engine 1 — Profile basics

### `username`
- **Source**: the handle the user typed in the `/influencer` form.
- **Calculation**: trimmed, `@` stripped, lowercased before sending to backend
  (frontend `app/influencer/page.tsx`). Used as primary key on disk
  (`engine 1/output/{username}_{platform}.json`).
- **Real / inferred**: ✅ Real (verbatim user input).
- **Surface**: shown in **every** view — admin index table, admin detail strip,
  brand discovery cards, creator self-view hero.

### `platform`
- **Source**: the segmented control (`instagram` / `tiktok`) on the same form.
- **Calculation**: passed through unchanged; routes to either
  `engine 1/instagram_collector.py` or `tiktok_collector.py`.
- **Real / inferred**: ✅ Real.
- **Surface**: pill on the admin influencer detail strip and the creator
  self-view header.

### `full_name`
- **Source**: EnsembleData `instagram.user_info(username).full_name` (IG) /
  the equivalent TikTok endpoint.
- **Calculation**: direct API field, no transformation.
- **Real / inferred**: ✅ Real (Instagram-canonical display name).
- **Surface**: subtitle on admin detail header and creator self-view; not on
  the index table or brand cards.

### `bio`
- **Source**: EnsembleData `instagram.user_info(username).biography`.
- **Calculation**: direct API field. Used internally as input to
  `infer_niche` and `infer_location`; never shown to the user.
- **Real / inferred**: ✅ Real.
- **Surface**: ❌ **Not displayed** anywhere — we deliberately omit it because
  bios are noisy and the signals we care about (niche, country) are extracted
  out of it via the heuristics below.

### `country` *(heuristic — improved 2026-05-02)*
- **Source**: bio + post hashtags + post captions + `@mentions` from captions.
- **Calculation** (`engine 1/utils.py:infer_location`, resolution order — first
  match wins):
  1. **Phone prefix** in bio or any caption: `+216` → TN, `+212` → MA,
     `+213` → DZ, `+218` → LY, `+20` → EG. Near-zero false-positive rate.
  2. **Country brand handle** in `@mentions` (e.g. `@ooredootunisie`,
     `@biat.tn`, `@delice_danone_tn`, `@inwi`, `@djezzy`). 30+ entries in
     `COUNTRY_BRAND_HINTS`.
  3. **City name** in bio (e.g. "Tunis", "Sousse", "Casablanca", "Algiers").
     The 30-city dictionary covers all four Maghreb countries plus Egypt.
  4. **Country name token** in bio (`tunisia`, `tunisie`, `تونس`, `morocco`,
     `maroc`, `المغرب`, etc.).
  5. **Country brand token** in hashtags or captions (same dictionary as 2).
  6. **Currency code** in bio or captions: `TND` → TN, `MAD` → MA, `DZD` → DZ,
     `LYD` → LY, `EGP` → EG. Multi-letter codes only — short tokens like
     `dt`/`dh` are skipped to avoid false matches.
  7. **City name** in any `@mention` (e.g. `@foiresousse` → Sousse → TN).
  8. **City name** in any caption.
  9. **Country name** in any hashtag/caption.

  TikTok overrides this whenever the API returns a `region` field — that's
  always preferred over the inference (`engine 1/tiktok_collector.py:273`).

- **Real / inferred**: ⚠️ **Heuristic** for Instagram. **Real for TikTok** when
  `region` is set.
- **Surface**: admin detail profile strip, creator self-view "From" field,
  admin index table, brand discovery cards.

### `city` *(heuristic — sparse by design)*
- **Source**: same inputs as `country`.
- **Calculation**: `infer_location` only returns a city when steps 1, 3, 7, or
  8 above hit. Otherwise `""`. We never invent a city from a country guess.
- **Real / inferred**: ⚠️ **Heuristic, often empty** (most creators don't
  name their city in bio or tag local venues).
- **Surface**: admin detail profile strip, creator self-view "From" field
  (joined with country as `City, CC`).

### `niche` *(heuristic — improved 2026-05-02)*
- **Source**: bio + hashtags + post captions + `brand_collaborations`
  (extracted `@mentions` from captions).
- **Calculation** (`engine 1/utils.py:infer_niche`):
  1. Score each industry (fashion, food, beauty, telecom, tech, music, sports,
     comedy, art, …) by counting keyword hits across all three text sources:
     - **bio match** ×1
     - **caption match** ×1
     - **hashtag match** ×2 (creator-curated, intentional signal)
     - **brand-collab match** ×3 (a creator who tags `@yslbeauty +
       @givenchybeauty` is in beauty, full stop). 70+ brand→niche mappings in
       `BRAND_NICHE_HINTS`.
  2. Top-scoring industry wins, **but** must clear a **confidence threshold**
     of ≥3. Below that we return `""` ("unknown") rather than commit to a
     niche on one stray keyword.
- **Real / inferred**: ⚠️ **Heuristic.** A 14-category vocabulary, not free-form
  text classification.
- **Surface**: admin detail strip pill, brand discovery cards, admin index
  table, creator self-view header.

---

## Engine 1 — Reach

### `followers`
- **Source**: EnsembleData `instagram/user/basic-info?user_id=…` → `followers`.
  We hit this endpoint specifically because the cheaper `user_info` call (3
  units) does **not** include follower counts — `basic-info` (4 units) does.
  The fetcher lives at `engine 1/instagram_collector.py:_fetch_basic_info`.
- **Calculation**: direct API field, no transformation. Stored as an `int`.
  Display formatting (`9.7K` / `15.5M`) is done frontend-side via
  `frontend/lib/format.ts:formatFollowers`.
- **Real / inferred**: ✅ Real (Instagram-canonical count, refreshed every
  scrape; cached in `engine 1/.cache/`).
- **Surface**: admin detail profile strip ("Followers" KPI), admin index
  table ("Reach" column), brand discovery cards, creator self-view header
  pill (rounded by the role-scoped serializer in `backend/visibility.py:_round_followers`).

### `following`
- **Source**: same `instagram/user/basic-info` endpoint → `following`.
- **Calculation**: direct API field. Used internally by
  `engine 1/utils.py:infer_fake_follower_ratio` — the followers-to-following
  ratio is one of four signals in the authenticity heuristic (a creator with
  ratio < 1.2 looks like a follow-for-follow account).
- **Real / inferred**: ✅ Real.
- **Surface**: ❌ **Not displayed.** Kept off the dashboard because raw
  counts invite misreading ("they follow 5000 people, weird") when the
  signal we actually care about is already baked into `authenticity_score`.

### `total_posts`
- **Source**: EnsembleData `instagram/user/posts` response, top-level `count`
  field (the creator's career-total post count, not just what we fetched).
- **Calculation** (`engine 1/instagram_collector.py:_fetch_user_posts`):
  `profile.total_posts = total_count or len(raw_posts)`. We fall back to the
  number of posts we actually retrieved only when the API omits the count.
- **Real / inferred**: ✅ Real (career total reported by Instagram). Distinct
  from `len(profile.posts)` which is just the recent sample we scraped
  (default 12, capped by `DEFAULT_POST_COUNT`).
- **Surface**: admin detail profile strip ("Posts" KPI). Not shown on the
  brand or creator self-view.

---

## Engine 1 — Engagement

### `avg_likes`
- **Source**: per-post `likes` count from EnsembleData
  `instagram/user/posts` (the `edge_media_preview_like.count` /
  `like_count` fields). Each value is sanitised at parse time —
  `engine 1/instagram_collector.py:_parse_post` clamps negatives to `0`
  because Instagram returns `-1` when the creator hides their like count.
- **Calculation** (`engine 1/instagram_collector.py` ~lines 295–317):
  averaged across **only posts whose likes are visible** (i.e. `likes > 0`),
  not across all parsed posts. A `visible_likes` list is built during the
  parse loop, then `avg_likes = round(sum / len, 2)`. This avoids a creator
  who hides likes on 8 of 10 posts looking like they get 1/5 the engagement
  they actually do.
- **Real / inferred**: ✅ Real per-post values, **filtered average**. If
  every post has likes hidden, `avg_likes` stays `0.0`.
- **Surface**: admin detail "Avg likes / post" KPI in the Content section.
  Also feeds `engagement_rate` (below) and `infer_fake_follower_ratio`
  (the engagement-vs-tier-band signal).

### `avg_comments`
- **Source**: per-post `comments_count` from
  `edge_media_to_comment.count` / `comment_count`.
- **Calculation**: `total_comments / n_posts`, rounded to 2 decimals. No
  visibility filter — IG doesn't let creators hide comment counts the way
  it lets them hide like counts, so every parsed post contributes.
- **Real / inferred**: ✅ Real.
- **Surface**: admin detail "Avg comments / post" KPI in the Content
  section. Also feeds `engagement_rate`.

### `engagement_rate` *(per-post averaged, missing-data aware — upgraded 2026-05-02)*
- **Source**: every parsed post. Per-post inputs:
  - `likes` (clamped — IG `-1` for hidden likes becomes `0`)
  - `comments_count`
  - `views` (populated for IG reels and TikTok)
  - `followers` (denominator fallback)
- **Calculation** (`engine 1/utils.py:compute_engagement_rate_v2`):

  ```
  for each post i:
      numerator   = comments_i + (likes_i if likes are visible else 0)
      denominator = views_i  if views_i > 0  else followers
      ER_i        = numerator / denominator × 100

  engagement_rate = mean(ER_i for posts with denominator > 0)
  ```

  Three things this gets right that the old `(avg_likes + avg_comments) /
  followers × 100` formula didn't:

  1. **Hidden likes don't poison the rate.** A post with hidden likes
     contributes only its comment signal to its own ER — it is **not**
     silently treated as a 0-like post. Before, all-hidden creators got an
     ER ≈ 1/30th of reality.
  2. **Views as denominator for video.** Reels and TikToks are evaluated as
     `(likes + comments) / views`, the same basis brands actually quote for
     video. Photo posts still use followers.
  3. **Per-post averaging.** A single viral post no longer dominates the
     channel rate; each post weighs equally.

  Two sibling fields are written alongside so consumers know what they're
  looking at:

  - `engagement_rate_basis` — `"likes+comments"` (every post had visible
    likes) / `"comments_only"` (every post hid likes — the rate is
    structurally low) / `"mixed"` (some hid, some didn't) / `"no_signal"`
    (no parsed posts at all).
  - `engagement_observed_posts` — int, count of posts that actually
    contributed.

  Tier health bands (`engine 1/utils.py:EXPECTED_ENGAGEMENT_BANDS`) used by
  the authenticity heuristic and Engine 3: nano `2.0–7.0%`, micro
  `1.5–4.0%`, mid `1.0–2.5%`, macro `0.5–1.8%`, mega `0.2–1.2%`.
- **Real / inferred**: ⚙️ **Computed** from real inputs — flagged with
  `engagement_rate_basis` so downstream code never confuses "we didn't
  observe likes" with "the creator gets no likes".
- **Surface**:
  - Admin detail profile strip ("Engagement" KPI in the top-right grid)
  - Admin detail "Engagement rate" KPI in the Content section
  - Audience-quality bullet on admin detail (`"Engagement rate: 1.7% — average"`)
  - Drives the `engagement_score` component in Engine 3 (compared against
    tier-relative bands)
  - Drives one of four signals in `fake_followers_ratio` — **but** when
    `engagement_rate_basis == "comments_only"`, that signal is **dropped**
    and the remaining three (followers/following ratio, comment quality,
    bio quality) are renormalised. This is the missing-at-random principle
    applied: hiding likes shouldn't cascade-penalise authenticity.

---

## Engine 1 — Quality

### `fake_followers_ratio` *(heuristic, 0.0–1.0 — refined 2026-05-02)*
- **Source**: derived from `followers`, `following`, `engagement_rate`,
  `engagement_rate_basis`, the parsed `comments` from recent posts, and
  `bio`. Everything is already on the `InfluencerProfile` by the time we
  compute this — no new API calls.
- **Calculation** (`engine 1/utils.py:infer_fake_follower_ratio`). Four
  candidate signals, **renormalised over only those that produced a
  trustworthy reading** (missing-at-random discipline). Base weights:

  | Signal | Weight | Logic | When it's set to **None** (excluded + renormalised) |
  |---|---|---|---|
  | **Engagement-vs-tier band** | 40% | Compare `engagement_rate` to the tier's `EXPECTED_ENGAGEMENT_BANDS` (nano `2.0–7.0%` … mega `0.2–1.2%`). Above healthy → 0. Below suspect → 1. Linear in between. | `engagement_rate_basis == "comments_only"` (every post hides likes — comments alone read 5–10× lower than likes+comments and would falsely flag the creator). |
  | **Followers / following ratio** | 20% | `ratio > 5` → 0 (normal). `ratio < 1.2` → 1 (F4F / bot smell). Linear in between. | **Nano tier** (followers < 1K). A 200-following / 100-follower nano isn't a bot — that's just early-stage organic behaviour. |
  | **Comment quality** | 30% | `comment_quality_score(comments)` — share of comments that are empty, ≤ 3 chars, single emoji, or in the **multilingual** `LOW_QUALITY_COMMENTS` set (English + French + Arabic + Darija + Arabizi + emoji-only — 100+ tokens covering `nice`, `super`, `merci`, `bravo`, `حلو`, `ماشاء الله`, `mashallah`, `tbark`, `🔥`, `❤️` …). | No comments fetched at all — 0 comments give zero information; we don't pretend they're "clean". |
  | **Bio quality** | 10% | Empty bio with > 50K followers → 0.4 (mildly suspect). Empty bio with smaller account → 0.2. Any bio → 0. *(Softened from 0.7 / 0.3; many legit creators leave bios empty.)* | Never excluded. |

  After dropping any `None` signal, the remaining weights are normalised
  to sum to 1. So a nano with hidden likes and 0 fetched comments is
  scored on bio alone (10% → 100% normalised); a mid-tier creator with
  visible likes and a populated comment sample is scored on all four.

  **Multilingual lexicon coverage** is the most user-visible upgrade:
  Tunisian creators get heavy French + Darija + Arabic comments, and the
  old English-only set ("nice", "wow", "love", …) under-counted bot-flavour
  engagement by missing tokens like `merci`, `bravo`, `top`, `حلو`,
  `روعة`, `mashallah`, `sahha`, `ya7la`. The new set has ~120 entries.

  This is **not forensic analysis**. It's a directional flag for Engine 3's
  `authenticity_score`.

- **Real / inferred**: ⚠️ **Heuristic estimate, 0.0–1.0**. Stored as a raw
  ratio so the dashboard can present it as `1 - ratio` ("Authentic
  followers") rather than the loaded "fake followers" framing.
- **Surface**:
  - Admin detail audience-quality bullet:
    `"Authentic followers — {authenticPct(fake_followers_ratio)} estimated organic"`
  - Admin index table — `Authentic` column (formatted via
    `frontend/lib/format.ts:authenticPct`: `0.05 → "95.0%"`).
  - Engine 3's `authenticity_score` blends this 60% with **Engine 2's
    `AuthenticityReport.fake_comment_ratio`** (40%) when Engine 2 has run
    for this creator. The Engine 2 signal is smarter — it uses rule-based
    detectors (length anomaly, duplication, bot-handle pattern,
    zero-engagement bursts) instead of just keyword matching.
  - **Never shown to brands or the creator self-view.** Per the visibility
    spec in `theme3.md`: handing a brand `fake_followers_ratio: 0.34` makes
    them panic-Google. They see the verdict band ("Authentic" / "Mixed" /
    "Risk"), not the number.

### `follower_growth_rate` *(deferred — gauge dropped from frontend 2026-05-02)*

- **What we tried**: an engagement-velocity proxy
  (`engine 1/utils.py:infer_growth_rate_proxy`) that compared the median
  engagement of the 3 oldest vs the 3 most-recent posts, capped at ±15%,
  with noise checks that return `0.0` when one viral outlier dominated.
- **Why it's deferred**: in practice the proxy returns `0.0` for most
  creators (noise filter triggers, or sample too small), and even when it
  does fire it's measuring engagement velocity — almost orthogonal to
  actual follower growth. A creator can be losing followers while recent
  posts still hit better than older ones.
- **Engine 3 baked-in caveat**: `w_growth = 0.0` in every cultural-weight
  profile (`engine3/weights.py`). The component is still computed and
  reported but **contributes 0 to `overall_score`** until we have real
  longitudinal data (e.g. Social Blade or 30-day repeat scrapes).
- **Frontend decision**: dropped from the 7-component gauge grid on the
  admin detail page and from the creator self-view "Where you stand"
  list. It was misleading to show a "Growth" gauge that always read ~50
  and contributed zero to the overall score. The field stays on the
  dataclass and in the admin debug paths so re-enabling is a one-line
  change once we have real data.
- **Surface**: ❌ **Not displayed anywhere** in the user-facing frontend.
  Still written to `engine3/output/{user}_score.json` for completeness.

---

## Engine 1 — Audience demographics

**Important honesty up front**: EnsembleData does **not** expose
audience demographics for free Instagram or TikTok endpoints. Real panel
data (Modash, HypeAuditor) costs ~$300/mo. We inform these three fields
from **content signals** instead — what the creator posts, what platform
they're on, what industry they're in, and what language their captions are
in. This is acknowledged in `theme3.md` as the deliberate "next-best"
approach for North African creators where panel measurement is sparse
anyway.

The signals **are well-engineered** (multi-source, weighted, calibrated
against industry priors), but they're inferred — never present them to a
brand as if they came from a measurement panel.

### `audience_age_split` *(refined 2026-05-02 — empty on insufficient signal)*
- **Source**: post hashtags + creator's `platform` + inferred `niche`.
- **Calculation** (two-step):
  1. **`engine 1/utils.py:infer_audience`** votes a single age range:
     - **Hashtag signals** from a 40-tag dictionary (`AUDIENCE_SIGNALS`)
       where each tag votes a `(age_range, gender, weight)` tuple. E.g.
       `#gaming` → `(16-24, male, 2)`, `#hijab` → `(18-35, female, 2)`,
       `#famille` → `(25-45, all, 1.5)`.
     - **Platform priors** (`PLATFORM_AGE_PROFILE`) add a soft vote: TikTok
       centres at 22±8, Instagram at 26±10, LinkedIn at 38±10.
     - **Industry fallback** (`INDUSTRY_DEFAULTS`) only fires when no
       hashtag voted: e.g. `tech → (18-35, male)`, `fashion → (18-34,
       female)`.
     - Returns `{"age": "18-34", "gender": "all", "confidence": "high|medium|low",
       "no_signal": bool}`. Confidence = `high` ≥ 5 hashtag signals,
       `medium` ≥ 2, else `low`. **`no_signal: True` when there's zero
       hashtag signal AND no matching industry default** — platform priors
       alone don't count, since they'd produce the same answer for every
       IG/TT creator.
  2. **`split_age_range_to_buckets`** converts the single range string to
     a probability distribution over **6 standard buckets**:
     `13-17 / 18-24 / 25-34 / 35-44 / 45-54 / 55+`. Buckets that overlap
     the inferred range get the bulk of the mass; remaining probability
     "leaks" outward, with the leak amount scaled by confidence (10% on
     `high`, 35% on `low`). Final dict normalised to sum to 1.0.
  3. **Empty-on-no-signal**: when `infer_audience(...)["no_signal"]` is
     `True`, the collector writes `audience_age_split = {}` instead of
     calling the bucket converter. Engine 4 then **skips** the
     audience-age cosine dimension instead of matching against a default
     uniform-ish guess. This is the missing-at-random discipline applied
     at the audience layer — admit ignorance rather than pretend.
- **Real / inferred**: ⚠️ **Heuristic** — no real audience panel data.
- **Surface**:
  - Admin detail "Audience breakdown" — middle column, rendered as a
    `HBar` (one bar per bucket, value as % of audience). Empty dict
    triggers the "No data" empty state.
  - Engine 4 matching: `_dist_to_vector(profile.audience_age_split, AGE_BUCKETS)`
    → cosine similarity against the brand's `target_audience_age` for the
    audience-age dimension of the match score.

### `audience_gender_split` *(refined 2026-05-02 — comment-author name signal)*
- **Source**: post hashtags + **comment-author handles**.
- **Calculation** (`engine 1/utils.py:derive_audience_gender_split`).
  Two-side blend:
  1. **Creator-side signal** — same hashtag voting as before via
     `gender_signal_to_split` (skewed 60/70/80% by confidence). Reflects
     the *creator's* posting choices.
  2. **Audience-side signal** — `infer_gender_from_authors(comments)`
     iterates each comment's `author` handle, splits it on non-letter
     boundaries (`mohamed.karim_92` → `["mohamed", "karim"]`), and
     looks up each token in a curated **300-name** Tunisian-Arabic +
     French + English first-name dictionary (`MALE_NAMES`,
     `FEMALE_NAMES`). First match per author wins. Returns
     `{"male": p, "female": 1-p, "n_named": int}`.
  3. **Blend**: author weight scales **0% → 60% as named-commenter
     count goes 0 → 10+** (linear). Hashtag weight is the complement.
     Net effect: with ≥10 named commenters we trust the audience-side
     signal more than the creator's hashtag pattern.

  This catches the classic male-fitness-creator-with-female-audience
  case: hashtags say male-coded, but 84% of named commenters are
  female → final split favours female. Without this, the heuristic
  would have said the audience was 80% male (wrong direction).

  Fallback to pure hashtag split when zero comments or zero named
  authors are observed; empty dict when both inputs are blank.
- **Real / inferred**: ⚙️ **Mixed** — hashtag side is creator-side
  inference, name side is **audience-side observation**. The name lookup
  isn't perfect (handles like `lifestyle_x__` produce no match), but
  every named author *is* a real person with a clear gender signal —
  that's why we weight it up to 60%.
- **Surface**:
  - Admin detail "Audience breakdown" — right column, rendered as a
    `MiniDonut` (single donut + side legend). Empty dict triggers
    the empty state.
  - Engine 4 matching: vectorised against brand's `target_audience_gender`.

### `audience_top_countries` *(the most signal-rich of the three)*
- **Source**: bio + post captions + post hashtags + comment texts +
  the creator's own inferred `country` (used as a prior).
- **Calculation** (`engine 1/utils.py:infer_audience_countries`). A
  weighted vote across **TN / MA / DZ / LY / EG / other** with **soft cap**
  to prevent monolithic distributions:

  1. **Prior** — creator's own country gets weight `3.0`. North-African
     neighbours (per `NA_NEIGHBOURS` map) get `0.4` spillover each — a
     TN creator's audience is never 0% MA/DZ in real life. `"other"`
     baseline gets `0.5` for international diaspora.
  2. **Country-name tokens** in bio/captions/hashtags (`tunisia`,
     `tunisie`, `تونس`, `morocco`, `maroc`, `المغرب`, etc.) → +1.5 per
     match.
  3. **Brand tokens** in the same blob (`ooredoo`, `inwi`, `djezzy`, …)
     → +1.0 per match.
  4. **Comment-text scan**: country-name tokens → +0.7, city tokens
     → +0.4. Why lower than (2)/(3)? Comments are noisier — could be
     anyone in the world commenting.
  5. **Caption language mix**:
     - `arabic_ratio > 0.2` → +0.5 to the creator's own country, +0.2 to
       its top 2 NA neighbours.
     - `french_signal > 0.1` → +0.4 to `"other"` (FR diaspora) +0.2 to
       NA cousins.
     - Letter-only ratios (emojis/hashtag-`#`/mention-`@` characters
       excluded from the denominator).
  6. **Engine 2 audience-side Darija signal** *(added 2026-05-02)* —
     when the backend has loaded `InfluencerSentiment` from
     `engine2/output/`, it passes `comment_darija_ratio` (per-comment
     Darija detection from MARBERT + rules) into the inference. Above
     5% triggers a linear ramp; saturates at 30%+. Adds **+1.5 ramp**
     to the creator's primary country and **+0.5 ramp** to its top 2
     NA neighbours. This is a far more reliable Maghreb-audience
     signal than the caption-side language scan in (5), because it's
     the *audience itself* writing in Darija — not the creator. The
     backend (`backend/services.py:ingest_influencer`) re-runs
     `infer_audience_countries` with this signal whenever Engine 2
     outputs exist, then writes the enriched profile back to disk so
     Engine 4 sees it on the next match cycle.
  7. **Normalise** to sum to 1.
  8. **Soft cap**: no single country may exceed `0.75`. Excess is
     redistributed — 60% across NA neighbours, 40% to `"other"`. A hard
     `1.0` is treated as a tell that the heuristic ran out of signal,
     not as a real fact.
  9. **Prune** entries below 2% (always keep `"other"` and any capped
     country in the output).
- **Real / inferred**: ⚠️ **Heuristic, but the most defensible of the
  three** — it has six independent signal sources and refuses to commit
  to a single-country audience.
- **Surface**:
  - Admin detail "Audience breakdown" — left column, rendered as `HBar`
    sorted descending, top 6 entries.
  - Audience-quality bullet on the same page:
    `"Audience aligned to {primary} — {top_share}%"`.
  - Engine 3 `cultural_relevance_score` reads
    `audience_top_countries.get(target_country, 0.0)` and adds up to
    +30 pts to the score for a perfect target-country match.
  - Engine 4 matching: vectorised against brand's `target_country` for
    the audience-country dimension of the match score, with a soft
    override that lets the influencer pass the country filter if ≥30%
    of their audience is in the target country (`engine4/filters.py:54`).

---

## Engine 1 — Brand fit

### `brand_collaborations` *(union of caption regex + structured tags — upgraded 2026-05-02)*
- **Source** — three parallel signals, unioned per-post then deduped
  across the recent-post window:
  1. **Caption regex** — every `@mention` in the post text. Pulled by
     `engine 1/utils.py:extract_mentions` using
     `MENTION_RE = r"@([A-Za-z0-9_.]{2,30})"`.
  2. **IG structured tag fields** *(new)* — pulled by
     `engine 1/instagram_collector.py:_extract_structured_mentions`:
     - `edge_media_to_tagged_user.edges[].node.user.username` — in-photo
       user tags (the overlay accounts, separate from caption text).
     - `edge_media_to_sponsor_user.edges[].node.sponsor.username` — IG's
       declared paid-partnership sponsors.
     - `coauthor_producers[].username` — IG co-authored posts.
  3. **TT structured tag fields** *(new)* — pulled by
     `engine 1/tiktok_collector.py:_extract_structured_mentions`:
     - `text_extra[]` entries with `type == 1` (user mentions; `type == 0`
       is hashtags, parsed separately).
     - `branded_content_accounts[].username` — TT's branded-content
       declaration.

  Why all three: caption regex misses `@`-handles applied via the IG
  tag overlay (a creator who only tags brands by photo-tag without
  typing them in captions used to read as zero collabs). Structured
  fields catch those. Caption regex still matters because IG tag overlay
  is sparse — most North African creators name brands in captions
  rather than tag them visually.
- **Calculation**:
  1. **Per-post extraction** during the parse loop —
     `engine 1/instagram_collector.py` (~line 305) and
     `engine 1/tiktok_collector.py` (~line 254) call both
     `extract_mentions(post.text)` and `_extract_structured_mentions(raw)`,
     extending the same `all_mentions` list.
  2. **Dedupe preserving order** — first occurrence wins, lowercase,
     trailing dot stripped. Dots inside the handle stay
     (`@delice_danone_tn`, `@nestle.tunisie`).
  3. The deduped list is stored on `InfluencerProfile.brand_collaborations`
     (`models.py:67`).
- **Real / inferred**: ⚠️ **Real text + API extraction, no brand
  verification.** Even with structured fields, IG/TT don't tell us "this
  is a brand vs a person" — that classification still happens
  downstream via `EXCLUDED_COLLAB_HANDLES` and `BRAND_NICHE_HINTS`.
  Featured artists, friends, production labels, and personal
  collaborators all still show up here.
- **Surface**:
  - Admin detail "Brand mentions detected · N · Counted · M · Sponsored · K"
    card (`frontend/app/admin/influencers/[username]/page.tsx:443`) —
    three numbers shown side by side: raw mentions, the post-filter
    "real brand" count, and the count of posts flagged as sponsored
    (see `sponsored_posts_count` below). Body still renders each
    handle as a `@pill`.
    - `Counted` is computed server-side in
      `backend/visibility.py:_count_brand_collabs_filtered`, mirroring
      Engine 3's exclusion logic so the dashboard and the score never
      disagree on what "counts" as a brand.
  - Backend brand visibility payload
    (`backend/visibility.py:96`) exposes the array under
    `profile.brand_collaborations` so brand-side discovery views can
    surface "creators who already work with X". *(Currently consumed by
    the admin payload only — the brand-facing card has not been built.)*
  - **Not shown to the creator self-view** — the creator already knows
    who they tagged; no signal to display back.
  - Feeds **Engine 1 `niche` inference** (`utils.py:842`): each handle
    is looked up in `BRAND_NICHE_HINTS` (70+ brand→niche mappings) and
    contributes ×3 weight to that industry's score. This is the
    strongest niche signal — heavier than hashtags (×2) or bio (×1) —
    because tagging `@yslbeauty` is a deliberate brand affiliation
    choice, not a casual keyword.
  - Feeds **Engine 3 `past_collab` sub-signal** (15% of `conversion_score`,
    see below).

### `sponsored_posts_count` *(per-profile count of disclosed sponsored posts — added 2026-05-02)*
- **Source** — set per-post in `_parse_post` for both platforms, summed
  on the profile in the collector loop. A post is flagged
  `is_sponsored = True` if **any** of these fire:
  1. **IG `is_paid_partnership`** flag (creator declared the sponsorship
     in-app, the strongest possible signal).
  2. **IG `edge_media_to_sponsor_user.edges`** non-empty (the actual
     paid-partnership tag IG shows on the post).
  3. **TT `is_ads`** = True (paid TikTok promoted post).
  4. **TT `commerce_info.branded_content_type`** ≠ 0 (creator declared
     branded content via TT's disclosure UI).
  5. **TT `branded_content_accounts`** non-empty.
  6. **Caption hashtag** matches `engine 1/utils.py:SPONSORED_HASHTAGS` —
     a multilingual set of disclosure tags: `#ad #ads #sponsored #partner
     #paidpartnership #partenariat #publicite #pub #patrocinado #anuncio
     #اعلان #شراكة` (plus several variants — ~25 entries). Matched via
     **token-based regex** (`#[\w...]+` → membership in the set), so
     `#advertising` no longer false-matches `#ad` and
     `#sponsored_lol` no longer false-matches `#sponsored`.
- **Calculation**: `sum(1 for p in parsed if p.is_sponsored)`. No tier
  weighting, no recency weighting. Stored as
  `InfluencerProfile.sponsored_posts_count` (`models.py:68`).
- **Real / inferred**: ⚙️ **Mostly real** for IG/TT structured flags,
  ⚠️ **heuristic** for the hashtag fallback — creators sometimes use
  `#ad` as a joke. False-positive risk is bounded because the bonus is
  capped (see below) and the hashtags are concrete disclosure
  conventions.
- **Surface**:
  - Admin detail brand-mentions card — third number ("Sponsored · K").
  - Engine 3 `past_collab_subscore` (see next section) — adds a bonus on
    top of the brand-handle count.

### `past_collab_subscore` *(Engine 3, 0–100 — sponsored bonus added 2026-05-02)*
- **Source**: `profile.brand_collaborations` after exclusion filtering,
  combined with `profile.sponsored_posts_count`.
- **Calculation** (`engine3/components.py:337`) — two-component sum
  capped at 100:
  1. **Handle component** — `min(100, n × 20)` where `n` is the count
     after:
     - **Self-mention strip**: drop the creator's own handle.
     - **Excluded-handle strip**: drop entries in
       `EXCLUDED_COLLAB_HANDLES` (`engine3/components.py:239`) — a
       hand-curated v0 list of known **non-brand** handles (production
       labels like `@playdmfofficial`, `@virginmusicin`; featured
       artists like `@nehakakkar`, `@shehnaazgill`; personal
       collaborators). Without this filter, an artist like Saad
       Lamjarred would score ~100 from featuring 5+ co-artists — false
       signal for brand-conversion readiness.
     0 → 0, 1 → 20, 3 → 60, 5+ → 100.
  2. **Sponsored bonus** — `min(30, sponsored_posts_count × 10)`. Adds
     up to +30 on top of the handle component. A creator who never tags
     brand handles but explicitly discloses 3+ sponsored posts (`#ad`,
     `paid_partnership`, branded content) still scores 30 — the
     disclosure itself is ground truth that paid work happened.
  3. **Final**: `min(100, handle_score + sponsored_bonus)`.

  Examples:
  - 3 brands + 0 sponsored → 60 + 0 = 60
  - 0 brands + 3 sponsored → 0 + 30 = 30 *(creator discloses but doesn't
    tag — gets credit for the disclosure alone)*
  - 3 brands + 2 sponsored → 60 + 20 = 80
  - 5 brands + 5 sponsored → 100 + 30, capped at 100

  The 30-cap on the bonus is intentional: `#ad` hashtags are real signal
  but lower fidelity than IG/TT's structured paid_partnership flag (and
  some creators stuff `#ad #sponsored` defensively even on organic
  posts). The handle count remains the dominant factor.
- **Real / inferred**: ⚙️ **Computed from real extraction + heuristic
  exclusion list + multilingual disclosure-hashtag detection.** The
  exclusion list is still the obvious v0 weakness — enumerated
  per-creator instead of resolved against a brand database.
  v1 hook: cross-reference an Engine 1 brand directory (handle → "is
  this an actual brand?") and drop the per-creator carve-outs.
- **Surface**:
  - Admin detail "Conversion sub-signals" card — listed as `past collab`
    (the underscore is rendered as a space). Hidden in the
    show-verdict-hide-math role view.
  - Contributes 15% to `conversion_score`
    (`engine3/components.py:226`). When `past_collab = 0` (no detected
    mentions AND zero sponsored posts), the weight is **not**
    redistributed — zero is treated as a real signal here, unlike
    `comment_intent` where insufficient data triggers `None` and
    renormalisation.
- **Known caveats**:
  - Music creators are still over-represented in raw
    `brand_collaborations` (featured artists show up via the structured
    `coauthor_producers` field too). The "Counted" metric on the admin
    card now makes this discrepancy visible: e.g. a creator with 7
    detected mentions and 2 counted is honestly displayed as such,
    instead of looking like 7 brand affiliations.
  - The mention extraction still doesn't cover **bio mentions or
    stories** — only post captions and post-level structured tags.
  - Sponsored detection has a known false-positive surface: creators
    who write `#ad` jokingly. The 30-cap on the bonus bounds the
    damage; future work would diff caption-only `#ad` against the
    structured `paid_partnership` flag and weight them differently.

---

## Engine 1 — Per-post fields

Each `Post` (`models.py:28`) is the unit-of-record for everything that
later runs on a creator: engagement, sentiment, conversion intent,
language mix, sponsored disclosure. Defaults exist on every numeric
field so a partial API response never crashes the pipeline.

### `post_id`
- **Source**: IG `node.id` (numeric pk, string) / TikTok `id` or `aweme_id`.
- **Calculation**: parsed in `_parse_post` and cast to `str`. If empty,
  `_parse_post` returns `None` and the caller skips that post — we
  refuse to ingest a post we can't address by ID.
- **Real / inferred**: ✅ Real (platform-canonical primary key).
- **Surface**: ❌ Not displayed. Used internally as the join key
  between Engine 1 posts, Engine 2 sentiment results
  (`SentimentResult.parent_post_id`), and Engine 3 per-post breakdowns.

### `post_url` *(added 2026-05-02)*
- **Source**:
  - **IG**: `node.shortcode` (the human-readable post slug, e.g.
    `Cabc123XYZ`), distinct from `node.id` (the numeric pk we use for
    the comments API). Composed into `https://www.instagram.com/p/{shortcode}/`.
  - **TT**: built in the collector loop as
    `https://www.tiktok.com/@{username}/video/{aweme_id}` because
    `_parse_post` doesn't have the username in scope.
- **Calculation**: empty string when shortcode/aweme_id is missing,
  rather than a half-built URL.
- **Real / inferred**: ✅ Real platform deep-link.
- **Surface**:
  - Admin detail posts card — rendered as a "View →" link aligned
    right in the meta line, opens in a new tab. Hidden when the URL
    is empty.
- **Honest gap**: the on-disk JSONs scraped before 2026-05-02 don't
  have `shortcode` saved (only the numeric pk), so existing IG samples
  read `post_url = ""` and the link is hidden. Re-scraping populates
  it; no migration needed.

### `text`
- **Source**: IG `edge_media_to_caption.edges[0].node.text` with
  fallback to `caption.text` (Instagram has both shapes depending on
  the API path) / TikTok `desc`.
- **Calculation**: direct API field, no transformation. Empty string
  when the post has no caption.
- **Real / inferred**: ✅ Real.
- **Surface**:
  - Admin detail "Posts collected" card — shown verbatim, line-clamped
    in the UI (`frontend/app/admin/influencers/[username]/page.tsx:493`).
  - Brand visibility payload trims it to 160 chars for the
    `recent_captions` preview (`backend/visibility.py:97`).
  - Drives `hashtags`, `language`, `is_sponsored`, `brand_collaborations`
    extraction, and is the input text for Engine 2 sentiment + funnel
    classification.

### `media_type`
- **Source**: IG — derived from two flags on the post node; TikTok —
  hardcoded.
- **Calculation**:
  - **IG** (`engine 1/instagram_collector.py:_parse_post`):
    `is_video → "video"` else `__typename == "GraphSidecar" → "carousel"`
    else `"image"`. Reels read as `"video"` (they have `is_video=True`).
  - **TikTok**: always `"video"` — the platform doesn't surface
    photo-mode posts via the public posts endpoint we use.
- **Real / inferred**: ⚙️ Real for IG (computed from real flags),
  ⚠️ **incomplete for TikTok** (TT photo-mode/slideshow posts would
  mis-label, but our cached samples have none).
- **Surface**:
  - Admin detail posts card — short label ("Video" / "Carousel" /
    "Image") rendered in the meta line via `MEDIA_TYPE_BADGE`
    (`page.tsx`). Hidden when type is unknown.
  - `engagement_rate_v2` indirectly uses it via `views` — videos use
    views as denominator, photos use followers.

### `likes`
- **Source**: IG `edge_media_preview_like.count` or `like_count` /
  TikTok `stats.diggCount` or `digg_count`.
- **Calculation** (`engine 1/instagram_collector.py:_parse_post`):
  `likes = max(0, raw_likes)` — Instagram returns `-1` when the
  creator hides their like count. Clamping to 0 means hidden-like
  posts read as "no observed likes" rather than "negative likes",
  which preserves the missing-at-random discipline downstream
  (`avg_likes` averages only over `likes > 0`, `engagement_rate_v2`
  flags the basis as `comments_only` if all posts hid likes).
- **Real / inferred**: ✅ Real when visible, **structurally absent
  when hidden** (the `-1` → `0` clamp makes the absence detectable).
- **Surface**:
  - Admin detail posts card — `{likes.toLocaleString()} ♥`
    (`frontend/app/admin/influencers/[username]/page.tsx:485`).
  - Feeds `avg_likes`, `engagement_rate`, `engagement_rate_basis`,
    and the `engagement_quality_subscore` comment-to-like ratio.

### `comments_count`
- **Source**: IG `edge_media_to_comment.count` or `comment_count` /
  TikTok `stats.commentCount` or `comment_count`. The total count of
  comments on the post, not the count of comments we actually fetched
  (which is `len(post.comments)`, capped by `DEFAULT_COMMENT_COUNT`).
- **Calculation**: direct API field. Instagram doesn't let creators
  hide comment counts the way it lets them hide likes, so no clamp.
- **Real / inferred**: ✅ Real.
- **Surface**:
  - Admin detail posts card — `{comments_count} comments`
    (`page.tsx:488`).
  - Feeds `avg_comments`, `engagement_rate_v2`, and the
    `engagement_quality_subscore` comment-to-like ratio.

### `shares`
- **Source**: TikTok `stats.shareCount` or `share_count`. **Not
  exposed by Instagram's public endpoints** — IG `_parse_post` hardcodes
  `shares=0`.
- **Calculation**: direct API field on TikTok; structural zero on IG.
- **Real / inferred**: ✅ Real for TikTok, ❌ **always 0 for IG**
  (limitation, not a real signal).
- **Surface**: ❌ **Not displayed anywhere.** Stored for completeness
  but the cross-platform 0 makes it unsafe to use in any score
  component without an `if platform == 'tiktok'` guard. Future work:
  a TT-specific virality bonus that reads `shares / views`.

### `views`
- **Source**: IG `video_view_count` (only populated for reels/videos;
  absent on photo posts) / TikTok `stats.playCount` or `play_count`.
- **Calculation**: direct API field. `0` for IG photo posts and any
  post where the API omitted the count.
- **Real / inferred**: ✅ Real when present, **structurally 0** for
  IG photos.
- **Surface**:
  - Admin detail posts card — `{views.toLocaleString()} views` rendered
    in the meta line (only when `views > 0`, so IG photos and view-less
    posts skip it cleanly).
  - **Critical for `engagement_rate_v2`**: per-post denominator is
    `views if views > 0 else followers`. This is why a viral reel with
    1M views on a 100k-follower account doesn't read as "1000%
    engagement" — the denominator switches to views, which puts video
    posts on the same basis brands actually quote.

### `date` *(UTC tz-aware as of 2026-05-02)*
- **Source**: IG `taken_at_timestamp` (Unix seconds) / TikTok
  `createTime` or `create_time`.
- **Calculation**: `engine 1/utils.py:timestamp_to_iso` converts the
  Unix timestamp to a UTC-anchored ISO 8601 string via
  `datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()` —
  always emits a `+00:00` suffix so the value is interpretable on any
  host. Returns `""` on parse failure.
  - **Earlier behaviour (pre-2026-05-02)**: produced naive strings in
    the dev box's local tz, which silently shifted dates ±1h between
    Tunis-time and UTC machines. Fixed because
    `infer_growth_rate_proxy`'s "30 days ago" cutoff drifted
    cross-machine.
- **Real / inferred**: ✅ Real (platform-canonical post timestamp,
  now safely UTC-anchored).
- **Surface**:
  - Admin detail posts card — sliced to `YYYY-MM-DD`
    (`page.tsx`: `post.date?.slice(0, 10)`). Slice is safe with the
    new `+00:00` suffix because the date portion is unchanged.
  - Used by `infer_growth_rate_proxy` to order posts oldest-to-newest
    (the engagement-velocity proxy is currently deferred — see
    `follower_growth_rate` above).
  - Used by `engine2/authenticity.py` and `engine3/components.py` for
    timestamp-clustering rules — both call `datetime.fromisoformat`
    which accepts the new tz-aware strings without changes.

### `hashtags`
- **Source**: extracted from `text` via
  `engine 1/utils.py:extract_hashtags` (`re.findall(r"#(\w+)", text)`),
  plus on TikTok the structured `text_extra[].hashtagName` entries
  unioned in (catches hashtags that appear visually but might be
  encoded as separate tokens by the API).
- **Calculation**: regex returns the tag without the `#` prefix.
  Order-preserving, **not deduped at the post level** (a creator who
  writes `#tunis #love #tunis` keeps two `tunis` entries — dedupe
  happens only when we aggregate across posts for niche/audience
  inference).
- **Real / inferred**: ✅ Real text extraction. **Not** a curated
  topic list — we keep whatever the creator typed.
- **Surface**:
  - Admin detail posts card — first 8 shown joined with spaces
    (`page.tsx:495–497`).
  - Aggregated across posts to feed:
    - `infer_niche` (×2 weight, "creator-curated, intentional signal")
    - `infer_audience` age/gender voting (40-tag dictionary)
    - `infer_audience_countries` country-name + brand token scan
    - `infer_location` country/city extraction.

### `language`
- **Source**: derived from `text` via
  `engine 1/utils.py:detect_language`. Set in the collector loop
  (`for post in parsed: post.language = detect_language(post.text)`),
  not in `_parse_post` itself, so the field is always populated post-parse.
- **Calculation**: letter-only ratio (emojis, `#`, `@` excluded from
  the denominator) of Arabic vs Latin characters, plus a Darija marker
  regex (`واش`, `mashallah`, `tbark`, `ya7la`, …) and a French signal.
  Returns one of: `"ar"`, `"darija"`, `"fr"`, `"en"`, `"mixed"`, or
  `""` for empty/no-letters captions.
  - Both scripts present (≥4 chars each, 15–85% Arabic ratio) → `"mixed"`
  - Arabic ratio ≥ 60% with Darija markers → `"darija"`, else `"ar"`
  - French signal > 0.15 → `"fr"`
  - Latin chars ≥ 3 → `"en"`
- **Real / inferred**: ⚙️ **Heuristic** — cheap rule-based pass, not
  a learned classifier. Good enough for the routing decisions
  (Engine 2 picks MARBERT for Arabic/Darija, Atlas-Chat fallback for
  French/Mixed) and the dashboard donut.
- **Surface**:
  - Admin detail posts card — shown after `comments` in the meta
    line: `{language || "—"}` (`page.tsx:489`).
  - Admin detail Content section — drives the post-language
    distribution donut (`langDistribution(p.posts)` at `page.tsx:181`).
  - Engine 2 routing — picks the right model per post.

### `is_sponsored` *(added 2026-05-02)*
- **Source**: see `sponsored_posts_count` above for the full rule set
  (IG `is_paid_partnership`, IG `edge_media_to_sponsor_user`, TT
  `is_ads`, TT `commerce_info.branded_content_type`, TT
  `branded_content_accounts`, multilingual `#ad`/`#sponsored`/
  `#partenariat` hashtag set).
- **Calculation**: set per-post inside `_parse_post` for both
  platforms; `True` if any of the six signals fires, else `False`.
- **Real / inferred**: ⚙️ **Mostly real** for the structured flags,
  ⚠️ **heuristic** for the hashtag fallback (`#ad` written
  jokingly). Aggregates to `InfluencerProfile.sponsored_posts_count`,
  which feeds the bonus on Engine 3's `past_collab_subscore`.
- **Surface**:
  - Admin detail posts card — sponsored posts get a small `#ad` pill
    in the meta line (accent-coloured), so reviewers can see at a
    glance *which* posts were disclosed.
  - Aggregate count also shows on the brand-fit card as
    `Sponsored · K`.

---

## Engine 1 — Per-comment fields

Each `Comment` (`models.py:19`) is the audience-side signal — what
real users say in response to a post. Engine 2 runs sentiment +
funnel-intent classification on every comment; Engine 3 reads those
labels for `conversion_score`; Engine 1's `comment_quality_score`
sub-signal feeds `fake_followers_ratio`. Read the sampling caveat
first — every per-comment metric is biased by it.

### Sampling, sort bias, and counts — read this first
- **How many we fetch**: `DEFAULT_COMMENT_COUNT = 15` per post
  (`engine 1/config.py:30`). The cap matches what IG's popular-sort
  endpoint actually returns; setting it higher would just slice the
  same 15 results.
- **What we fetch from**: `_attach_comments` only calls the comments
  endpoint when `post.comments_count > 0` — no API calls on
  zero-comment posts.
- **Sort order — IG**: `sorting="popular"`
  (`engine 1/instagram_collector.py:139`). This is **not a random
  sample** — it returns the comments with the highest engagement,
  which biases:
  - **Sentiment ratios upward** — popular comments are
    over-represented by enthusiastic fans; negative or neutral
    audience reactions are systematically under-sampled. Engine 2's
    `avg_comment_sentiment` is therefore an **upper-bound estimate**
    of audience sentiment, not the median.
  - **Funnel-intent ratios** — high-intent comments (`BUFO`, `MUFO`)
    that drew their own replies tend to surface; off-topic spam stays
    further down the list. This works *for* us when classifying
    purchase intent.
  - **Authenticity ratios slightly downward** — bot/spam comments
    rarely accumulate likes, so popular-sort under-represents them
    relative to a chronological pull. The `comment_quality_score`
    sub-signal is therefore a **lower-bound** on bot density.
- **Sort order — TikTok**: API default (chronological with engagement
  weighting). Less skewed than IG popular-sort but not a uniform
  sample either.
- **Implication**: every per-comment metric we compute is "popular
  comments only" by construction. We accept this because alternatives
  (paginate to 100s, hash-sample) cost 5–20× more API units for what
  is, on a 12-post sample, still a noisy panel. Honest framing on the
  dashboard would say "audience sentiment among engaged commenters",
  not "audience sentiment".

### `comment_id`
- **Source**: IG `node.pk` (with `id` as fallback) / TikTok `cid`.
- **Calculation**: parsed in `_parse_comment` and cast to `str`.
  Worth noting on IG: GraphQL puts the comment id under `pk`; the
  `id` field is sometimes absent or holds the **author's user_id**
  instead. Reading `id` first would silently misidentify comments —
  hence the explicit `pk`-first preference at
  `engine 1/instagram_collector.py:171`.
- **Real / inferred**: ✅ Real (platform-canonical primary key).
- **Surface**: ❌ Not displayed. Used as the join key for
  `SentimentResult.text_id` so Engine 2's per-comment sentiment +
  funnel-intent labels link back unambiguously to the comment they
  classified.

### `author`
- **Source**: IG `owner.username` (fallback `user.username`) / TikTok
  `user.unique_id` (fallback `user.nickname`).
- **Calculation**: direct API field. Empty string when both candidates
  miss.
- **Real / inferred**: ✅ Real, ⚠️ TikTok fallback to `nickname`
  produces a display-name string (e.g. "Saad ❤️") rather than a
  handle when the API omits `unique_id`. Downstream code that
  expects a handle for matching (e.g. follow-graph correlation)
  would need to filter these.
- **Surface**:
  - Admin detail posts card — `@{author}:` prefix in the comments
    expandable section.
  - **Audience-side gender inference** (`utils.py:derive_audience_gender_split`):
    each comment's author handle is split on non-letter boundaries
    (`mohamed.karim_92 → ["mohamed", "karim"]`) and looked up in a
    300-name TN-Arabic + French + English first-name dictionary. With
    ≥10 named commenters, the audience-side signal weights up to 60%
    against the creator-side hashtag signal. This is the strongest
    use of `author` we have today.
  - **Authenticity heuristics** (`engine2/authenticity.py`): scans
    handles for bot patterns (long random suffixes, all-numeric
    tails). Author handle alone never flips the bit — combined with
    text and timestamp signals.

### `text`
- **Source**: IG `node.text` / TikTok `text`. Direct API field.
- **Calculation**: no transformation. Stored verbatim including
  emojis, mentions, and Arabic combining marks.
- **Real / inferred**: ✅ Real.
- **Surface**:
  - Admin detail posts card — shown verbatim under each post in the
    comments expandable.
  - **Engine 2 NLP pipeline** — primary input for sentiment
    classification (MARBERT for Arabic/Darija, Atlas-Chat fallback
    for French/Mixed) and funnel-intent classification (BUFO/MUFO/TUFO
    rules + model fallback).
  - **`comment_quality_score`** (`utils.py:1115`) — feeds the fake-
    follower heuristic. A comment is "low quality" if:
    1. Empty or ≤3 characters
    2. Strips to nothing once `[\W_]+` is removed (emoji-only)
    3. Lowercased text or stripped form matches the multilingual
       `LOW_QUALITY_COMMENTS` set (~120 tokens — EN/FR/AR/Darija
       low-effort comments like `nice`, `merci`, `حلو`, `mashallah`,
       `tbark`, `🔥`, `❤️`)
    Returns the share (0.0–1.0) of low-quality comments. 30%
    contribution to `fake_followers_ratio` when the comment sample
    is non-empty (renormalised to zero when no comments fetched —
    missing-at-random discipline).
  - **Engine 3 `comment_intent_subscore`** — keyword-classified
    (v0) or Engine-2-labelled (v1 path) into high/medium/no buy
    intent, weighted into `conversion_score`.

### `likes`
- **Source**: IG `edge_liked_by.count` (fallback `like_count`) /
  TikTok `digg_count`.
- **Calculation**: direct API field. Defaults to 0 when missing —
  not currently clamped because comments don't have a "hidden likes"
  state the way posts do.
- **Real / inferred**: ✅ Real.
- **Surface**: ❌ **Not displayed.** Stored on the dataclass for
  future use. Could power an "audience-validated comments" feature
  (filter to comments with ≥1 like — those are the ones the audience
  itself surfaced) but no consumer reads `comment.likes` today.
  Honest gap: we fetch this field on every comment and never use it.

### `date`
- **Source**: IG `node.created_at` / TikTok `create_time`. Both
  Unix-second timestamps.
- **Calculation**: same `timestamp_to_iso` helper as `Post.date` — UTC
  tz-aware ISO 8601 strings as of 2026-05-02. Empty string on parse
  failure.
- **Real / inferred**: ✅ Real (platform-canonical comment timestamp,
  UTC-anchored).
- **Surface**: ❌ Not displayed.
  - **`engine2/authenticity.py:125`** clusters per-author timestamps
    to detect rapid-fire posting (a flag in the bot-handle pattern
    rules). Reads `c.date` via `datetime.fromisoformat`.
  - **Engine 3 `engagement_quality_subscore`** — currently doesn't
    use comment timestamps but could (response latency from post
    timestamp → comment timestamp would correlate with audience
    attention).

---

## Engine 2 — NLP outputs

Engine 2 turns raw post and comment text into three structured reports
that Engine 3 / Engine 4 can blend into scores. Owned by Mahmoud, run
off the request path via `python run_pipeline.py`, and read by Engine 3
**opportunistically** — if the JSON files exist on disk, sentiment +
authenticity + funnel signals are wired in; if not, Engine 3 falls
back to engine-1-only signals. Outputs live under `engine2/output/`:

```
engine2/output/{user}_{platform}_sentiment.json      → InfluencerSentiment
engine2/output/{user}_{platform}_authenticity.json   → AuthenticityReport
engine2/output/{user}_{platform}_funnel.json         → FunnelReport
```

### Two-tier model architecture

Every per-text classification (sentiment + intent) follows the same
pattern:

- **Tier 1 (cheap, fast)**: a specialist model or rule pass
  - Sentiment: **MARBERT** (`Ammar-alhaj-ali/arabic-MARBERT-sentiment`)
    — Arabic-script specialist, runs CPU-only.
  - Intent: **lexicon rules** in `engine2/intent_lexicon.py` — curated
    Arabic + Arabizi + French + English trigger sets.
- **Tier 2 (capable, expensive)**: **Atlas-Chat-2B**
  (`MBZUAI-Paris/Atlas-Chat-2B`) — a Maghreb-fluent LLM, 4-bit
  quantised. Few-shot JSON-extraction prompts.
- **Routing decision** (`engine2/router.py`, thresholds in
  `engine2/thresholds.py`): language-detect first, send to Tier 1 if the
  text is Arabic-script, escalate to Tier 2 when Tier-1 confidence is
  below the language-specific threshold (0.78 for Arabic / Darija_AR;
  0.99 for Arabizi / French / Mixed / Unknown — i.e. **always
  escalate** for non-Arabic-script text, since MARBERT wasn't trained
  on those).

This split is the cost story: Atlas-Chat is the expensive component, so
keeping Tier 1 effective for the bulk of the comments (Arabic-script
Maghreb posts) is what makes Engine 2 affordable at all.

---

## Engine 2 — Per-text fields (`SentimentResult`)

One `SentimentResult` is emitted per post and per comment. `text_kind`
discriminates the two; `parent_post_id` lets us join comments back to
their post. Stored on `InfluencerSentiment.post_sentiments` and
`.comment_sentiments`.

### `sentiment_score` *(float, -1.0 to +1.0)*
- **Source**: MARBERT softmax (Tier 1) or Atlas-Chat JSON output (Tier 2),
  produced by `engine2/router.py:route()`.
- **Calculation**:
  - **Tier 1 (MARBERT)**: model returns one of `{positive, negative,
    neutral}`; mapped to `{+1.0, -1.0, 0.0}` and weighted by the
    softmax confidence so a low-confidence "positive" lands closer to
    0 than a confident one.
  - **Tier 2 (Atlas-Chat)**: a few-shot prompt asks for a JSON
    `{label, score, confidence}`; the score is parsed and clamped to
    `[-1, 1]`.
  - **Postprocess overrides** (`engine2/postprocess.py`) — applied to
    both tiers:
    - Emoji-only text → `+0.95` (a 🔥-only comment is positive
      regardless of what the model said).
    - Mention-only text (`@someone` and nothing else) → `0.0` (no
      semantic signal).
    - Brand-mention captions classified neutral get bumped to `+0.65`
      (creators don't tag brands they hate).
- **Real / inferred**: ⚙️ **Model-derived.** Real signal, but any
  classifier output should be read as an estimate, not ground truth.
- **Surface**: read by `aggregator.aggregate()` to produce
  `avg_post_sentiment` / `avg_comment_sentiment`, which Engine 3
  blends into `sentiment_score` (`engine3/components.py:189–190`).

### `sentiment_label` *("positive" / "negative" / "neutral")*
- **Source**: same pass as `sentiment_score`.
- **Calculation**: direct model label (Tier 1) or extracted JSON field
  (Tier 2), with the same postprocess overrides — emoji-only forced
  to `"positive"`, mention-only forced to `"neutral"`, branded neutral
  captions promoted to `"positive"`.
- **Real / inferred**: ⚙️ Model-derived.
- **Surface**: ❌ Not displayed directly; consumed alongside
  `sentiment_score` by the aggregator.

### `confidence` *(float, 0.0–1.0)*
- **Source**: MARBERT softmax probability for the chosen class
  (Tier 1) or `confidence` field in Atlas-Chat's JSON response
  (Tier 2), clamped to `[0, 1]`.
- **Calculation**: this is the **routing decision input**: if
  `confidence < threshold[language]` after Tier 1, Engine 2 escalates
  to Atlas. Postprocess rules can override to `0.99` when an emoji /
  mention / brand-caption shortcut fired (those are deterministic, not
  model guesses).
- **Real / inferred**: ⚙️ Real model output, used as a routing knob.
- **Surface**: ❌ Not displayed; debugging signal in the saved JSONs.

### `language_detected`
- **Source**: `engine2/lang_detect.py:detect()` runs **before** routing.
- **Calculation** — heuristic with optional FastText:
  - Arabic-script ratio ≥ 60% → `ARABIC`, upgraded to `DARIJA_AR` if
    Darija marker tokens present.
  - Latin chars + digit-substitutes (`3 5 6 7 8 9` for Arabic phonemes)
    → `DARIJA_ARABIZI` (e.g. `7youati`, `mab3doch`).
  - Mixed script (30–60% each) → `MIXED`.
  - Latin-majority → FastText if available, else French / English
    marker heuristics.
  - Empty text → `UNKNOWN`.
- **Real / inferred**: ⚙️ Heuristic + optional model. FastText is an
  optional dependency; missing it falls back silently to the
  heuristic.
- **Surface**: ❌ Not displayed per-text. Aggregated into
  `darija_ratio` and `comment_darija_ratio` (below).

### `intent_label` *("TUFO" / "MUFO" / "BUFO" / "complaint" / "off_topic" / "none" / "")*
- **Source**: `engine2/intent.py:_classify_one()` → Tier 1 rules
  (`intent_rules.classify`) or Tier 2 Atlas-Chat fallback. **Posts
  always have `intent_label = ""`** — intent is a comment-only
  signal. The funnel stages:
  - **TUFO** = top-of-funnel (awareness, affinity)
  - **MUFO** = mid-funnel (consideration, questions)
  - **BUFO** = bottom-of-funnel (explicit buy intent: "where to buy",
    "code", price asks)
  - **complaint** = product / service grievance
  - **off_topic** = follow-back, tag-spam, unrelated
  - **none** = genuinely unclassifiable
- **Calculation**:
  - **Rules pass** (`engine2/intent_rules.py`): lexicon match in
    priority order **BUFO > complaint > MUFO > TUFO > off_topic**
    (catches buy-intent first so a comment like "where to buy 🔥"
    routes to BUFO, not TUFO). Word-boundary anchors for Latin
    languages, substring match for Arabic.
  - **Special cases**: emoji-only → `TUFO` (confidence 0.75) —
    affinity signal but not buy intent. Mention-only → `off_topic`
    (confidence 0.99).
  - **Atlas fallback**: if rules return `None`, the comment goes to
    Atlas with a few-shot funnel-stage prompt.
- **Real / inferred**: ⚙️ Mostly **rule-derived** for the Maghreb
  audience (the lexicon is curated for Darija + French + Arabizi);
  Atlas-Chat fallback fills the long tail.
- **Surface**: aggregated into `bufo_ratio` / `mufo_ratio` / `tufo_ratio`
  / `complaint_ratio` / `off_topic_ratio` / `none_ratio` and the
  top-example lists below. Per-comment label is also surfaced via
  `conversion_intent_label` for Engine 3.

### `intent_confidence` *(float, 0.0–1.0)*
- **Source**: stage-base confidence from
  `intent.STAGE_BASE_CONFIDENCE` (rules) or Atlas-Chat JSON field
  (model).
- **Calculation**: rule-side per-stage anchors —
  `BUFO 0.85, complaint 0.82, MUFO 0.80, TUFO 0.75, off_topic 0.95`.
  Multi-word phrase match (e.g. "how much is this") adds **+0.05**
  bonus, capped at 0.99. Atlas-fallback default when Atlas is
  unavailable: `0.30`.
- **Real / inferred**: ⚙️ Rule-anchor + model output.
- **Surface**: ❌ Not displayed per-comment; used to **rank**
  comments for the `top_*_examples` lists.

### `intent_source` *("rules" / "model" / "model_fallback")*
- **Source**: explicit tracking inside `_classify_one()` —
  - `"rules"` if the lexicon hit
  - `"model"` if Atlas-Chat returned a label
  - `"model_fallback"` when Atlas was unavailable and a default was
    emitted
- **Calculation**: trivial, but matters for honesty: separates "we
  matched a high-confidence rule" from "Atlas guessed".
- **Real / inferred**: ✅ Real provenance flag.
- **Surface**: ❌ Not directly; aggregated into `rules_only_count`
  vs `model_fallback_count` in the FunnelReport.

### `conversion_intent_label` *("high" / "medium" / "no" / "")*
- **Source**: `engine2/aggregator.py` collapses the funnel vocabulary
  into a binary view that Engine 3 can consume without knowing funnel
  stages. Mapping:
  - `BUFO → "high"`
  - `MUFO → "medium"`
  - `TUFO / complaint / off_topic / none / "" → "no"`
- **Calculation**: 1:1 mapping per comment.
- **Real / inferred**: ⚙️ Derived from `intent_label`.
- **Surface**: read by Engine 3's `comment_intent_subscore` (v1 path,
  `engine3/components.py:288–297`) — when present, Engine 3 prefers
  Mahmoud's labels over its own keyword classifier.

---

## Engine 2 — Aggregated sentiment (`InfluencerSentiment`)

Produced by `engine2/aggregator.py:aggregate()` from the per-text
results above. Stored at `engine2/output/{user}_{platform}_sentiment.json`.

### `avg_post_sentiment` *(float, -1.0 to +1.0)*
- **Source**: arithmetic mean of `sentiment_score` across all post
  results.
- **Calculation**: simple `_mean(post_scores)`. Posts whose text was
  empty are skipped. Empty list → `0.0`.
- **Real / inferred**: ⚙️ Aggregate of model outputs.
- **Surface**: Engine 3 `sentiment_score` blends this with
  `avg_comment_sentiment` (`engine3/components.py:189`):
  `creator_score = (avg_post_sentiment + 1) / 2 → 0..1`, then 100×.

### `avg_comment_sentiment` *(float, -1.0 to +1.0)*
- **Source**: per-post comment-mean, then mean across posts.
- **Calculation**: for each post, mean of its comments' sentiment
  scores; then mean of those per-post means. The two-step mean is
  deliberate — it prevents a single viral post with 1k comments from
  dominating the channel-level sentiment. Optional `weighted=True`
  parameter exists (uses `log10(likes + 10)` weighting) but the
  default path is equal-weight per post.
- **Real / inferred**: ⚙️ Aggregate.
- **Surface**: Engine 3 `sentiment_score`
  (`engine3/components.py:190`): `audience_score = (avg_comment_sentiment + 1) / 2`,
  then blended 50/50 with creator_score.

### `sentiment_consistency` *(float, 0.0+)*
- **Source**: sample standard deviation (n-1 denominator) of post
  sentiment scores.
- **Calculation**: `_stdev(post_scores)`. With <2 posts → returns
  `0.0` (undefined). Higher value = more volatile sentiment across
  posts; lower = consistent voice.
- **Real / inferred**: ⚙️ Aggregate.
- **Surface**: Engine 3 sentiment volatility bonus
  (`engine3/components.py:193–196`) — only fires when
  `sentiment_consistency` is populated. Lower volatility nudges the
  sentiment score up, recognising creators with a stable tone.

### `darija_ratio` *(float, 0.0–1.0)*
- **Source**: share of post results whose `language_detected` is in
  `{DARIJA_AR, DARIJA_ARABIZI}`.
- **Calculation**: `count / len(post_results)`. **Excludes** `MIXED`
  posts unless they were classified as pure Darija — a deliberate
  conservative choice, otherwise every code-switched post would
  inflate the ratio.
- **Real / inferred**: ⚙️ Heuristic-derived from a heuristic
  language detector — read as a directional Maghreb-content signal,
  not a precise percentage.
- **Surface**: Engine 3 `cultural_relevance_score` — Darija-heavy
  creators get a cultural-fit boost when matched against TN / MA /
  DZ / LY brands.

### `comment_darija_ratio` *(float, 0.0–1.0)*
- **Source**: same as `darija_ratio` but over the comment results.
- **Calculation**: `count / len(comment_results)`.
- **Real / inferred**: ⚙️ Same caveat — heuristic over a
  popular-sort-biased comment sample (see Engine 1 per-comment
  sampling notes).
- **Surface**:
  - Engine 1 `infer_audience_countries` reads it back (the audience-side
    Darija signal we documented earlier — backend re-runs country
    inference with this signal when Engine 2 outputs exist).
  - Engine 3 `cultural_relevance_score` (`engine3/components.py:115`):
    a high `comment_darija_ratio` is the strongest "this audience is
    actually Maghrebi" signal we have, since it's audience-side
    behaviour, not creator-side posting.

---

## Engine 2 — Authenticity (`AuthenticityReport`)

Produced by `engine2/authenticity.py:analyze()`. Smarter than Engine
1's `fake_followers_ratio` because it operates on the **comments
themselves** rather than tier-band engagement heuristics. Stored at
`engine2/output/{user}_{platform}_authenticity.json`.

### `fake_comment_ratio` *(float, 0.0–1.0)*
- **Source**: `flagged_count / total_comments` after running 5
  parallel rule scans.
- **Calculation** — five rules, any hit flags the comment:
  1. **Length anomaly** — text < 5 chars or emoji-only
     (`[\W_]+`-stripped to nothing).
  2. **Duplication** — verbatim identical text appearing from ≥2
     different authors.
  3. **Burst pattern** — ≥5 comments from the same author within a
     60-second window. Skipped if timestamps missing.
  4. **Bot-handle pattern** — author handle matches bot regexes
     (long random suffixes, `user_\d+` shape, ≥5 trailing digits).
  5. **Zero-engagement duplicates** — repeated text on posts with
     near-zero engagement (engagement-farming pattern).
- **Real / inferred**: ⚙️ **Heuristic ensemble.** Calibrated against
  obvious bot patterns; will miss sophisticated bots (paraphrased
  duplicates, organic-looking handles).
- **Surface**: Engine 3 `authenticity_score`
  (`engine3/components.py:74–75`) — `(1 − fake_comment_ratio) × 100`
  forms the comment-side signal, which is then blended **40%** with
  Engine 1's `fake_followers_ratio` (60%) for the final authenticity
  number. Comment-side is preferred-but-not-dominant because comment
  forensics are stronger than follower-tier guesses but the comment
  sample is small (~15 popular per post).

### `suspicious_comment_count` *(int)*
- **Source**: numerator behind `fake_comment_ratio`.
- **Calculation**: count of comments flagged by **any** rule. Rules
  are not mutually exclusive — one comment can hit multiple rules
  but is only counted once in the suspicious total.
- **Real / inferred**: ⚙️ Heuristic.
- **Surface**: ❌ Not displayed; debugging only.

### `total_comments` *(int)*
- **Source**: `sum(len(post.comments) for post in profile.posts)` —
  the comment sample size that fed the analysis (popular-sort
  biased, ~15 per post on IG, up to 30 on TT).
- **Calculation**: simple count. Empty `Comment` objects are still
  counted if present in the list.
- **Real / inferred**: ✅ Real count.
- **Surface**: ❌ Not displayed; denominator behind the ratios.

### `rules_applied` *(list[str])*
- **Source**: `engine2/authenticity.py` — explicit log of which
  rules ran on this profile.
- **Calculation**: hardcoded list `["length_anomaly", "duplication",
  "bot_handle", "zero_engagement_duplicate"]`, plus
  `"burst_pattern"` **if** any comment had a timestamp.
- **Real / inferred**: ✅ Real provenance log.
- **Surface**: ❌ Not displayed; transparency record in the saved
  JSON for "did this rule run?" debugging.

### `rules_skipped` *(list[str])*
- **Source**: same module — what was **not** run due to missing data.
- **Calculation**: appends `"burst_pattern_missing_timestamps"` when
  comments have empty `date` fields. Other rules don't have a
  data-skip path (they degrade gracefully on empty input).
- **Real / inferred**: ✅ Real provenance log.
- **Surface**: ❌ Not displayed. Important for honesty: a profile
  with `rules_skipped = ["burst_pattern_missing_timestamps"]` had
  4-of-5 rules run, not 5-of-5, so its `fake_comment_ratio` is a
  slightly weaker signal than a profile with all rules applied.

### `per_post_ratios` *(dict[post_id → float])*
- **Source**: per-post breakdown of `suspicious_count / comments_count`.
- **Calculation**: dict keyed by `post_id`. A post with 0 comments
  gets `0.0` (no signal).
- **Real / inferred**: ⚙️ Heuristic-per-post.
- **Surface**: ❌ Not displayed today; available for a "which
  specific posts have suspicious comment patterns" admin drill-down
  if we ever build it.

---

## Engine 2 — Funnel (`FunnelReport`)

Produced by `engine2/intent.py:analyze()`. Aggregates per-comment
`intent_label`s into channel-level funnel ratios + ranked example
lists. Stored at `engine2/output/{user}_{platform}_funnel.json`.

### `bufo_ratio` / `mufo_ratio` / `tufo_ratio` / `complaint_ratio` / `off_topic_ratio` / `none_ratio` *(float, 0.0–1.0 each)*
- **Source**: per-stage counts from `_classify_one()` divided by
  `total_comments_classified`.
- **Calculation**: for each comment, the funnel stage is added to a
  counter; ratios are `stage_count / total`. **Sum to ~1.0** (modulo
  rounding). Empty comments are skipped before any classification —
  they don't contribute to any stage.
- **Real / inferred**: ⚙️ Aggregate of rule + model classifications.
- **Surface**: ❌ Not directly on the dashboard yet; available in the
  saved JSON. The headline `buy_intent_score` (below) is the field
  Engine 3 actually consumes.

### `buy_intent_score` *(float, ~0.0–1.0)*
- **Source**: explicit weighted sum: **`bufo_ratio + 0.5 × mufo_ratio`**.
- **Calculation**: BUFO comments count fully (a comment asking "where
  do I buy this?" is the strongest possible audience-side conversion
  signal), MUFO comments at half weight (consideration questions —
  warm but not bottom-funnel), other stages ignored.
- **Real / inferred**: ⚙️ Aggregate.
- **Surface**: this is the **headline conversion signal** Engine 3's
  conversion sub-signals can read when wired in (currently
  `comment_intent_subscore` reads per-comment
  `conversion_intent_label`s, but `buy_intent_score` is the same
  signal at the profile level — useful for explanation strings on
  Engine 4 brand-creator match cards).

### `total_comments_classified` *(int)*
- **Source**: counter over comments with non-empty `text.strip()`.
- **Calculation**: simple count; denominator for all funnel ratios
  above.
- **Real / inferred**: ✅ Real.
- **Surface**: ❌ Not displayed.

### `rules_only_count` / `model_fallback_count` *(int each)*
- **Source**: counters incremented based on `intent_source` per
  comment — `"rules"` increments `rules_only_count`; `"model"` and
  `"model_fallback"` both increment `model_fallback_count`.
- **Calculation**: trivial counters; their ratio `rules_only_count /
  total_comments_classified` is the **Tier-1 hit rate** — a quality
  metric for the lexicon (lower = more comments needed Atlas, costs
  more, also means the lexicon is missing patterns).
- **Real / inferred**: ✅ Real provenance counts.
- **Surface**: ❌ Not displayed; Engine 2 internal health metric.

### `per_post_funnel` *(dict[post_id → dict[stage → ratio]])*
- **Source**: per-post breakdown of the same stage counts.
- **Calculation**: each post gets all 6 stage keys (BUFO, MUFO, TUFO,
  complaint, off_topic, none), values sum to 1.0. Posts with zero
  comments get `{stage: 0.0}` everywhere.
- **Real / inferred**: ⚙️ Aggregate.
- **Surface**: ❌ Not displayed today; useful for an Engine 4 match
  explanation that says "post X drove buy-intent comments but post Y
  drove complaints" — not built yet.

### `top_bufo_examples` / `top_mufo_examples` / `top_complaint_examples` *(list[dict])*
- **Source**: top-K (K=5) comments for each high-signal stage, sorted
  by `intent_confidence` descending.
- **Calculation**: each entry is `{comment_id, post_id, text[:140],
  confidence, source}`. Text truncated to 140 chars to keep payloads
  small. Confidence rounded to 3 decimals. Includes both rule and
  model classifications.
- **Real / inferred**: ⚙️ Top-confidence picks from the funnel
  classifier.
- **Surface**:
  - Engine 4 brand-creator match cards — these examples are the raw
    material for the "Why this match works" explanation strings (the
    BUFO list shows brands that the audience already wants to buy
    from this creator; the complaint list shows risk).
  - Honest caveat: confidence ranking inflates rule examples
    (rule confidences cluster at 0.80–0.95 anchors) over Atlas
    examples (which can land anywhere). Mahmoud's design choice —
    rules are higher precision so prioritising them is fine.

### `lexicon_version` *("v1")*
- **Source**: `engine2/intent_lexicon.py:LEXICON_VERSION` — hardcoded
  string.
- **Calculation**: bumped manually when the lexicon trigger sets
  change.
- **Real / inferred**: ✅ Real.
- **Surface**: ❌ Not displayed; cache-busting key for downstream
  consumers (Engine 3, frontend caches) so they know when funnel
  labels become stale and need a re-run.

---

## Engine 3 — Scoring (`InfluencerScore` + result dict)

Produced by `engine3/scorer.py:score_one(profile, sentiment=None, auth=None, funnel=None, weight_profile_name="tunisia_default", target_country="")`. Reads Engine 1 (`InfluencerProfile` JSON) + Engine 2 (`InfluencerSentiment` / `AuthenticityReport` / `FunnelReport` JSONs) from disk and emits a single combined payload at `engine3/output/{user}_score.json`.

The dataclass `InfluencerScore` is what Engine 4 consumes. Around it, `score_one` returns a richer dict with verdicts, provenance, audience examples and confidence flags — that's what the FastAPI / dashboard consume. Both shapes are documented below.

**Show-verdict-hide-math principle**: brand and creator views show `verdicts[component].label` + `text` only; admin sees the raw `score` dataclass numbers + provenance. Same data, role-gated rendering.

### Pipeline contract

- Engine 2 outputs are loaded via `services.py:_load_engine2_outputs()` (and `engine3/cli.py:_load_engine2_outputs()`) — three siblings: `*_sentiment.json`, `*_authenticity.json`, `*_funnel.json`. Each can independently be `None` if missing or unreadable. The scorer degrades gracefully:
  - **No sentiment** → `sentiment_score=None`, weight redistributed pro-rata across the other axes via `weights.py:redistribute_when_no_sentiment`.
  - **No authenticity** → falls back to `profile.fake_followers_ratio` only.
  - **No funnel** → `comment_intent_subscore` falls back to per-comment `conversion_intent_label` (v1 path) or vocabulary keyword match (v0 path); brand-risk discount is skipped.

### `score.tier` *("nano" | "micro" | "mid" | "macro" | "mega")*
- **Source**: `components.py:classify_tier(profile.followers)`.
- **Calculation**: thresholds <1k → nano, <10k → micro, <100k → mid, <1M → macro, ≥1M → mega. Same banding used by Engine 1's `EXPECTED_ENGAGEMENT_BANDS`.
- **Real / inferred**: ⚙️ Bucketing of `profile.followers`.
- **Surface**: pill on admin detail strip and creator self-view header. Brand cards filter by tier.

### `score.engagement_score` *(0–100)*
- **Source**: `components.py:engagement_score(profile)` — returns `(score, meta)`. The score lands in the dataclass; the meta lands in `engagement_meta` at the top level (see below).
- **Calculation**:
  1. Compute the rate to use:
     - **TikTok**, when ≥3 posts have `views > 0`: `avg_views / followers * 100` against `TIKTOK_VIEW_BANDS` (nano 10/60, micro 8/50, mid 5/35, macro 3/25, mega 2/15). Basis tag = `"views"`. TT engagement is reach-based; using likes/followers under-scores TT creators with high views and modest likes.
     - **Otherwise** (IG/YT, or TT with no view data): use the **organic ER** when ≥3 non-sponsored posts contribute, else fall back to `profile.engagement_rate`. Score against `EXPECTED_ENGAGEMENT_BANDS` (nano 2/7, micro 1.5/4, mid 1/2.5, macro 0.5/1.8, mega 0.2/1.2). Basis tag = `"likes_comments"` or `"likes_comments_fallback"`.
  2. `_bands_score`: 0 → 5; below `suspect` → linearly mapped to 10–30; `suspect..healthy` → 30–75; `healthy..1.5×healthy` → 75–95; ≥1.5×healthy → 95.
  3. Add `_shares_lift` — bounded 0–10 from average `Post.shares / followers` per post (saturates at 0.5%). Needs ≥3 posts with non-zero shares; else 0.
  4. **Confidence cap**: if `engagement_confidence` is `"low"` (see below), the final value is capped at 70. We won't certify a creator on noisy data.
- **Real / inferred**: ⚙️ Heuristic with multiple signals.
- **Surface**: brand-card tile, admin "Engagement" gauge, weakest-component selector. Verdict text in `verdicts.engagement.text` ("healthy" ≥75, "average" ≥45, "concern" <45).

### `engagement_meta` *(top-level dict alongside `score`)*
- **Source**: returned alongside the score by `engagement_score(profile)`.
- **Calculation**: dict with:
  - `basis` — `"views"` (TT view-rate path) | `"likes_comments"` (organic-ER path) | `"likes_comments_fallback"` (TT fell back).
  - `confidence` — `"high" | "medium" | "low" | "unknown"` from `_engagement_confidence`:
    - `"high"`: `engagement_rate_basis == "likes+comments"` AND `engagement_observed_posts ≥ 10`.
    - `"medium"`: `likes+comments`/`mixed`/`comments_only` basis with ≥5 observed posts.
    - `"low"`: `no_signal` basis OR fewer than 5 observed posts.
  - `rate_used`: the actual ER (or view rate) fed into the bands.
  - `organic_er`: `_organic_engagement_rate(profile)` — ER recomputed across `is_sponsored=False` posts only. `null` when fewer than 3 organic posts contribute. Sponsored posts often have lower organic engagement (the algorithm sees `paid_partnership` and clamps reach), so excluding them gives a fairer reading of the creator's organic conversion power.
  - `total_er`: `profile.engagement_rate` for transparency.
  - `shares_lift`: the additive bonus from step 3 above.
  - `tier`: same as `score.tier`, repeated for convenience.
- **Real / inferred**: ⚙️ Provenance dict.
- **Surface**: ❌ Not displayed yet; available in admin JSON for "why is this score what it is?" debugging. The dashboard can pick up `confidence` next pass to show a low-confidence chip.

### `engagement_confidence` *(top-level field, "high" | "medium" | "low" | "unknown")*
- **Source**: copy of `engagement_meta.confidence` lifted to the top level so the dashboard can render it without unpacking the nested dict.
- **Real / inferred**: ⚙️.
- **Surface**: ❌ Not displayed yet; targeted for an admin-side chip ("low confidence — re-scrape").

### `score.authenticity_score` *(0–100)*
- **Source**: `components.py:authenticity_score(profile, auth)`.
- **Calculation**:
  1. **Follower signal**: `(1 - clamp(profile.fake_followers_ratio, 0, 1)) * 100`.
  2. **Follow-pattern penalty**: `_follow_pattern_penalty(profile)` subtracts up to 10. Logic:
     - Skip when `followers < 500` (noise floor) or `following == 0`.
     - `+5` penalty when `following ≥ 7500` (follow-spam threshold).
     - `+min(10, (ratio - 1.0) * 14 + 3)` when `following / followers ≥ 1.0` (a follow-back farm has more outgoing follows than incoming).
     - Capped at 10.
  3. **Comment signal** (when Engine 2 authenticity present and `fake_comment_ratio ≥ 0`): `(1 - clamp(auth.fake_comment_ratio, 0, 1)) * 100`. Final score = `0.6 × follower_signal + 0.4 × comment_signal`.
  4. Else: just the follower signal (post-penalty).
- **Real / inferred**: ⚙️ Heuristic blend.
- **Surface**: brand-card tile, creator's "Trust" gauge, weakest-component selector. Verdict bands at 75 / 45.

### `score.cultural_relevance` *(0–100)*
- **Source**: `components.py:cultural_relevance_score(profile, target_country, sentiment)`. Re-anchored 2026-05-02 — baseline dropped 50 → 25 so generic creators no longer get a free "moderate" verdict; bonus tracks now sum to up to +75 so a perfect Maghreb fit still hits 100.
- **Calculation** (additive, clamped to 0–100):
  - **Baseline** = 25.
  - **3a. Audience-country alignment** (up to +35):
    - With `target_country`: `audience_top_countries.get(target_country, 0) * 35`.
    - Without: `+22` flat if `profile.country in {TN, MA, DZ, LY, EG}`.
  - **3b. Post-language signal** (up to +20): `na_lang_posts / total_posts * 20` where `na_lang_posts` = posts with `language in {darija, ar, mixed}`.
  - **3c. Engine 2 creator-side Darija** (up to +5): `min(5, sentiment.darija_ratio * 10)`. 50%+ Darija posts saturates this track.
  - **3d. Engine 2 audience-side Darija** (up to +15): `min(15, sentiment.comment_darija_ratio * 45)`. 33%+ Darija comments saturates this track. Audience-side language is a stronger Maghreb-fit signal than creator-side: a TN creator who posts in French still has an audience commenting in Darija.
- **Real / inferred**: ⚙️ Heuristic stack.
- **Surface**: brand-card tile, creator's "Cultural fit" gauge, Engine 4 dimension. Verdict bands at 70 / 45.

### `score.consistency_score` *(0–100)*
- **Source**: `components.py:consistency_score(profile)`.
- **Calculation**:
  - Baseline 50, `-15` if `profile.niche` is empty.
  - **Cadence variance**: needs ≥4 dated posts. Compute gaps in days between sorted post dates; coefficient of variation = stddev/mean. CV <0.5 → +30, <1.0 → +20, <2.0 → +10, ≥2.0 → -10.
  - **Hashtag re-use**: `unique_tags / total_tag_uses`. <0.4 → +15, <0.7 → +5, ≥0.7 → 0. Heavy re-use signals niche commitment.
- **Real / inferred**: ⚙️ Heuristic.
- **Surface**: brand-card tile, creator's "Consistency" gauge. Verdict bands at 65 / 40.

### `score.sentiment_score` *(0–100, may be 0.0 with `sentiment_available=false`)*
- **Source**: `components.py:sentiment_score(sentiment)` — returns `None` if no Engine 2 sentiment.
- **Calculation**:
  - `creator = (avg_post_sentiment + 1) / 2` (rescale −1..+1 → 0..1).
  - `audience = (avg_comment_sentiment + 1) / 2`.
  - `blended = 0.4 × creator + 0.6 × audience` — audience reactions outweigh the creator's own tone (we care more about how people respond than how the creator framed it).
  - **Consistency bonus**: only applied when `sentiment.sentiment_consistency` is populated; `bonus = max(0, 1 - sentiment_consistency) * 0.1`. A `None` consistency means "no signal" — we add zero rather than silently rewarding 0.1 per creator.
  - Final = `min(100, (blended + bonus) * 100)`.
- **Real / inferred**: ⚙️ Aggregate of Engine 2 sentiment.
- **Surface**: brand-card tile, creator's "Audience" gauge. Verdict bands at 70 / 45. When `sentiment_available=false`, the dashboard hides the gauge and the weight redistributes silently.

### `score.conversion_score` *(0–100)*
- **Source**: `components.py:conversion_score(profile, sentiment, funnel)` — returns `(score, provenance)`. Six sub-signals weighted, then a funnel-derived **brand-risk discount** applied.
- **Calculation**:
  - **Sub-weights** (`CONVERSION_SUB_WEIGHTS`): `comment_intent` 0.35, `cta_presence` 0.20, `past_collab` 0.15, `engagement_quality` 0.15, `niche_bias` 0.10, `profile_signals` 0.05.
  - **Sub-signal redistribution**: any sub-signal returning `None` (typically `profile_signals` until Playwright bio-scrape ships, or `comment_intent` when fewer than 5 comments exist) has its weight redistributed pro-rata across the others. The effective weights ship in `provenance.sub_weights_effective`.
  - **`pre_risk_score` = Σ(effective_weight × subscore)`.
  - **Brand-risk discount**: only when `funnel` is present AND `funnel.total_comments_classified ≥ 5`. `final = pre_risk_score × (1 - complaint_ratio)`. A 25% complaint rate clips conversion by 25% — a creator with high BUFO + 20% complaint comments is a brand-safety landmine and we refuse to score them as high-converting.
  - Final clamped to 0–100.
- **Real / inferred**: ⚙️ Multi-source heuristic.
- **Surface**: index-table column, brand-card hero tile, "the metric brands pay for". Verdict bands at 60 / 30 with bespoke labels (`high_intent_audience` / `browsing_audience` / `vanity_engagement_only`).

#### Conversion sub-signal: `comment_intent` *(0–100, may be `null`)*
- **Source**: `components.py:comment_intent_subscore(profile, sentiment, funnel)`.
- **Calculation** — preference order:
  1. **v2 (preferred)**: `funnel.buy_intent_score * 100` when `funnel.total_comments_classified ≥ 5`. This is `BUFO + 0.5 × MUFO` already aggregated by Engine 2's funnel classifier and version-tagged via `lexicon_version`. Single source of truth.
  2. **v1 (fallback)**: per-comment `sentiment.comment_sentiments[].conversion_intent_label` (collapsed `high|medium|no` view of E2's funnel labels). Score = `100 × (high_count + 0.5 × medium_count) / total`.
  3. **v0 (final fallback)**: `conversion_vocabulary.classify_comment_intent` keyword match across all comment texts. Returns `None` if fewer than 5 non-empty comments — the weight redistributes rather than emit a spurious zero.
- **Real / inferred**: ⚙️ Aggregate.
- **Surface**: ❌ Internal sub-signal, surfaces only in admin `conversion_provenance.subscores.comment_intent`.

#### Conversion sub-signal: `cta_presence` *(0–100)*
- **Source**: `components.py:cta_presence_subscore(profile)`.
- **Calculation**: `posts_with_cta / total_posts × 100`, where `has_cta` (from `conversion_vocabulary`) returns true if the caption contains at least one CTA token (link in bio, code XYZ, DM to order, …). A creator who never drops CTAs converts low even if their audience would buy — they're not enabling the purchase path. Multiple CTAs in one caption count as one to avoid over-rewarding spammy posters.
- **Real / inferred**: ⚙️ Keyword classifier.
- **Surface**: admin provenance only.

#### Conversion sub-signal: `past_collab` *(0–100)*
- **Source**: `components.py:past_collab_subscore(profile)`.
- **Calculation**:
  - Filter `profile.brand_collaborations` to remove the creator's own handle and the hand-curated `EXCLUDED_COLLAB_HANDLES` non-brand list (Saad's production label, featured artists, etc.).
  - **Handle component**: `min(100, len(filtered) × 20)` — 1 collab → 20, 3 → 60, 5+ → 100.
  - **Sponsored bonus**: `min(30, profile.sponsored_posts_count × 10)` — capped at 30 so explicit `paid_partnership` / `is_ads` disclosures lift the score but can't single-handedly max it out.
  - Final = `min(100, handle + bonus)`.
- **Real / inferred**: ⚙️ Brand-handle detection + per-post sponsored flag.
- **Surface**: admin posts-card "Sponsored: K" stat (the per-post `is_sponsored` count) ties back to this sub-signal.

#### Conversion sub-signal: `engagement_quality` *(0–100)*
- **Source**: `components.py:engagement_quality_subscore(profile)`.
- **Calculation**: 60/40 blend of two sub-signals:
  - **A — comment-to-like ratio** (post-level avg, only posts with `likes ≥ 20` to filter micro-post noise). 0 → 30, 0.02 (healthy) → 70, ≥0.05 → 95. A high comments-per-like ratio means active discussion vs passive likes.
  - **B — medium-intent comment share**: comments classified as "medium" intent by `classify_comment_intent` divided by total comments. ≥5 comments needed; else neutral 50. 0% → 0, 25%+ → 100, linear between.
- **Real / inferred**: ⚙️ Composite.
- **Surface**: admin provenance only.

#### Conversion sub-signal: `niche_bias` *(0–100)*
- **Source**: `components.py:NICHE_CONVERSION_BIAS` lookup.
- **Calculation**: static priors per niche derived from public influencer-marketing benchmarks (HypeAuditor, Influencer Marketing Hub). fashion/ecom 85, beauty 80, food 75, fitness 65, lifestyle 60, automotive/tech 55, travel/sports 50, education 45, art 40, comedy 30, music 25, news 20, politics 15. Default 50.
- **Real / inferred**: ⚙️ Static lookup.
- **Surface**: admin provenance only. Tunable per market.

#### Conversion sub-signal: `profile_signals` *(0–100, currently `null` for everyone)*
- **Source**: `components.py:profile_signals_subscore(profile)`.
- **Calculation**: bio-derived (visible email, link-in-bio target, "DM to order" / `للطلب` markers). Returns `None` if `profile.bio` is empty — currently true for every creator because EnsembleData privacy-limits the bio field. Will light up when the Playwright public-page scrape lands in v2; until then the 0.05 weight redistributes pro-rata.
- **Real / inferred**: ⚙️ Bio keyword scan.
- **Surface**: admin provenance only.

### `score.growth_score` *(0–100, currently always 0.0)*
- **Source**: `components.py:growth_score(profile)` — deprecated stub returning `0.0`.
- **Calculation**: every weight profile has `w_growth = 0.0`, so the axis contributes nothing to `overall_score`. `profile.follower_growth_rate` is also 0 for every account in our dataset (Engine 1's `infer_growth_rate_proxy` needs ≥6 dated posts and low variance to emit a non-zero value). Rather than ship a misleading neutral 50, growth is parked at 0 in the dataclass for back-compat (Engine 4 doesn't read it) but excluded from the components dict, verdicts, and `weakest_component` so it doesn't pollute the dashboard.
- **Real / inferred**: 🚧 Deprecated.
- **Surface**: ❌ Hidden everywhere. Re-introduce when a real growth signal lands (Social Blade integration, longitudinal scrape diff).

### `score.overall_score` *(0–100)*
- **Source**: weighted sum in `scorer.py:score_one`.
- **Calculation**: `Σ w_i × component_i` over the active `CulturalWeightProfile`. Sentiment is excluded when `sentiment_available=false` (its weight redistributes via `weights.py:redistribute_when_no_sentiment`). Growth is always excluded (w=0). The remaining axes are engagement, authenticity, cultural_relevance, consistency, sentiment (when present), conversion.
- **Real / inferred**: ⚙️ Weighted blend.
- **Surface**: index-table primary column, brand-card hero, creator's main number on the self-view. Verdict bands at 70 / 50 / 30 with labels `strong` / `promising` / `developing` / `needs_work`.

### `verdicts` *(top-level dict[component → {label, text, score_band}])*
- **Source**: `verdicts.py:to_verdict(component, score)` per component.
- **Calculation**: per-component score → label/text via `VERDICT_BANDS`. `score_band ∈ {high, medium, low, unknown}` for traffic-light coloring without exposing raw numbers. `growth` is no longer emitted (excluded from the components dict before verdict mapping).
- **Real / inferred**: ⚙️ Lookup.
- **Surface**: brand and creator views render `text` directly. Admin sees both numbers + verdict text.

### `weakest_component` *(string)*
- **Source**: `verdicts.py:weakest_component(scores)`.
- **Calculation**: lowest-scoring axis among the components actually scored (excludes `overall` and any `null` component, including the dropped `growth` axis). Drives the "what to improve" tip pulled from `backend/visibility.py:WEAKEST_TIPS`.
- **Real / inferred**: ⚙️ Argmin.
- **Surface**: creator self-view "First focus" panel.

### `weight_profile_used` *(string)*
- **Source**: `weights.py:get_profile(name)` resolves the requested name; falls back to `tunisia_default`. The string returned is the resolved profile's `.name` attribute, with suffix `_no_sentiment` appended when `redistribute_when_no_sentiment` fired.
- **Real / inferred**: ✅ Real (config tag).
- **Surface**: admin transparency strip ("scored using `tunisia_default_no_sentiment`").

### `sentiment_available` / `funnel_available` *(bool each)*
- **Source**: `components.sentiment is not None` / `funnel is not None`.
- **Calculation**: trivial. Drives KPI `sentiment_coverage` in `services.py:kpi_summary` and is the gate the dashboard uses to hide the sentiment gauge / funnel-driven explanations when the data isn't there.
- **Real / inferred**: ✅ Real (presence flag).
- **Surface**: admin transparency strip; controls UI gating elsewhere.

### `conversion_provenance` *(dict)*
Returned by `conversion_score(...)`. The full breakdown of what fed into `conversion_score`.

- **`subscores`**: `{comment_intent, cta_presence, past_collab, engagement_quality, niche_bias, profile_signals}` — raw sub-signal values (0–100 or `null` if the sub-signal fell back).
- **`sub_weights_effective`**: the post-redistribution weights actually used in the blend. Sums to 1.0 across `present` keys.
- **`fell_back`**: list of sub-signal names that returned `null` and had their weight redistributed.
- **`vocabulary_version`**: `conversion_vocabulary.VOCABULARY_VERSION` — bumped when the v0 keyword lexicon changes.
- **`lexicon_version`**: `funnel.lexicon_version` when funnel is present, else `null`. Lets us detect drift between Engine 2's intent lexicon and the conversion blend's expectations.
- **`pre_risk_score`**: `Σ(effective_weight × subscore)` *before* the brand-risk discount — useful for "the audience is buy-ready but the complaint rate dragged us down" explanations.
- **`complaint_ratio`**: `funnel.complaint_ratio` (clamped 0–1) when funnel has ≥5 classified comments, else `null`.
- **`risk_discount_applied`**: the `complaint_ratio` value that was multiplied through (or 0.0 when no funnel / sparse data).
- **Surface**: admin provenance panel only. Brand and creator views never see this.

### `audience_examples` *(dict)*
- **Source**: copied (truncated) from `FunnelReport.top_*_examples` when funnel is present; `{}` otherwise.
- **Calculation**: `{bufo: top 3, mufo: top 3, complaint: top 3, lexicon_version}`. Each example carries the original Engine 2 fields (`comment_id`, `post_id`, `text` truncated to 140 chars, `confidence`, `source`).
- **Real / inferred**: ⚙️ Top-confidence picks from the funnel classifier, surfaced unchanged.
- **Surface**: ❌ Not displayed yet; staged for the admin "Why this conversion score?" drilldown and Engine 4 match-explanation strings ("audience says: 'kifeh n'commande?'").

---

## Engine 3 — Cultural Weight Profiles (`CulturalWeightProfile`)

Defined in `engine3/weights.py`. Different weight configs per market/season — the pitch hook is "plug in a seasonal weight profile, scores rebalance". `w_growth` is `0.0` in every profile (see growth_score above). All other weights sum to ~1.0; `w_sentiment` redistributes pro-rata when Engine 2 sentiment is absent.

### `tunisia_default`
- **Weights**: engagement 0.1784, authenticity 0.1459, **cultural 0.2162**, consistency 0.1216, sentiment 0.1216, **conversion 0.2162**, growth 0.
- **Why those numbers**: cultural and conversion tie as the highest single weights — cultural is the moat (the thing global tools can't read in NA), conversion is "what brands pay for". Engagement third because it's still the headline scrub-test for brands.
- **Surface**: default profile used by both `engine3/cli.py` and `backend/services.py`.

### `tunisia_ramadan`
- **Weights**: engagement 0.1423, authenticity 0.1423, **cultural 0.2339**, consistency 0.0948, **sentiment 0.1739**, conversion 0.2127, growth 0.
- **Why**: during Ramadan, audiences are less tolerant of off-tone content (sentiment ↑) and cultural fit matters more (cultural ↑). Engagement timing shifts dramatically (post-iftar window) so we lower its weight to avoid penalising creators on a normal-week curve.
- **Surface**: opt-in via `--profile tunisia_ramadan` on the CLI.

### `morocco_default`
- **Weights**: same shape as `tunisia_default`; the `country` tag is `MA` for Engine 4 routing.
- **Why**: Tunisia and Morocco share the same cultural-fit dynamics; we keep the weights identical and rely on `target_country` to pick the right `audience_top_countries` slice in `cultural_relevance_score`.
- **Surface**: opt-in via `--profile morocco_default`.

### `all_default`
- **Weights**: engagement 0.2201, authenticity 0.1322, cultural 0.1132 (lower), consistency 0.1322, sentiment 0.1762, conversion 0.2261, growth 0.
- **Why**: when `target_country` is unknown, the cultural axis can't cleanly match any country, so we drop its weight and let engagement / conversion carry more of the score.
- **Surface**: fallback when no country routing is available.

### `redistribute_when_no_sentiment(profile)` / `redistribute_when_no_conversion(profile)`
- **Source**: `weights.py`.
- **Calculation**: when sentiment (or conversion) can't be computed, multiply every other weight by `1 + (missing_weight / others_total)` so the active axes still sum to ~1.0. Returns a new `CulturalWeightProfile` with the suffix `_no_sentiment` / `_no_conversion` appended to its name — that's what `weight_profile_used` exposes to admin.
- **Real / inferred**: ⚙️ Math; preserves total.
- **Surface**: admin transparency strip surfaces the suffix so it's clear the score was computed in degraded mode.

---

## Engine 4 — Matching (`MatchResult` + result dict)

Produced by `engine4/matcher.py:match_brand(brand, profiles, scores, *, funnel_lookup, sentiment_lookup, engagement_confidence_lookup, goal_override=None, role="brand", multi_country=False, multi_tier=False, top_n=10, min_score=30.0)`. Reads Engine 1 (`InfluencerProfile` + `BrandProfile`), Engine 2 (`InfluencerSentiment`, `FunnelReport`) and Engine 3 (`InfluencerScore` + `engagement_confidence`) from in-memory lookups (the FastAPI / CLI loaders walk the on-disk JSONs once per call) and emits a ranked list of match results plus a structured `rejected[]` log.

The dataclass `MatchResult` is the brand-facing shape (one row per ranked creator). Around it the matcher returns a richer dict per result with cosines, contributions, risk components, ROI confidence, and the weight profile used — these power the admin radar / explanation surfaces.

**Show-verdict-hide-math principle**: brand sees the explanation prose + tile values + radar; admin sees raw cosines, contributions, weight profile, dropped signals. Influencer never sees match output (it's a brand-side view).

### Pipeline contract — what Engine 4 reads

- `BrandProfile` (Engine 1): `industry`, `target_country`, `target_audience_age`, `target_audience_gender`, `campaign_goal`, `budget_range`, `excluded_handles` (T2.7 — competitor list).
- `InfluencerProfile` (Engine 1): `niche`, `country`, `audience_age_split`, `audience_gender_split`, `audience_top_countries`, `engagement_rate`, `followers`, `brand_collaborations` (for competitor overlap).
- `InfluencerScore` (Engine 3): `overall_score`, `conversion_score`, `engagement_score`, `sentiment_score`, `cultural_relevance`, `authenticity_score`, `tier`.
- `FunnelReport` (Engine 2, optional): `buy_intent_score`, `complaint_ratio`, `tufo_ratio`, `top_bufo_examples`, `top_complaint_examples`. **When missing**, the matcher zero-weights the funnel dims and pro-rata redistributes via `weights.py:redistribute_when_no_funnel`.
- `InfluencerSentiment` (Engine 2, optional): `sentiment_consistency` for risk volatility component.
- `engagement_confidence` (Engine 3 top-level): `"high" | "medium" | "low" | "unknown"` — drives the ROI clamp.

### `MatchWeightProfile` *(per-goal weight presets, `engine4/weights.py`)*

Each preset names twelve weights summing to ~1.0 across these dims: `industry`, `country`, `audience_age`, `audience_gender`, `audience_country`, `score_overall`, `score_conversion`, `score_engagement`, `score_sentiment`, `funnel_buy_intent`, `funnel_safety`, `funnel_tufo`. Pulled by `get_profile_for_goal(brand.campaign_goal)`.

#### `sales_default` (`campaign_goal == "sales"`)
- **Heavies**: `score_conversion 0.20`, `industry 0.18`, `funnel_buy_intent 0.15`, `audience_country 0.10`.
- **Why**: a sales brief pays for closed loops. The audience must already be showing buy-intent (BUFO comments) and the creator must score high on Engine 3's conversion axis. Demographics (age/gender) get small weights because the proven-buyer audience matters more than its theoretical fit.
- **Surface**: `--goal sales` on the CLI; auto-selected when the brand JSON sets `campaign_goal: "sales"`.

#### `awareness_default` (`campaign_goal == "awareness"`)
- **Heavies**: `audience_country 0.20`, `country 0.15`, `score_engagement 0.10`, `funnel_tufo 0.08`.
- **Why**: top-of-funnel briefs trade conversion proof for raw cultural reach. The TUFO signal (top-of-funnel comments — "love this", "queen") becomes a real positive feature instead of dead weight, and `score_conversion` drops to 0.04 (tiebreaker only).
- **Surface**: `--goal awareness`.

#### `engagement_default` (`campaign_goal == "engagement"`)
- **Heavies**: `score_engagement 0.18`, `audience_country 0.12`, `industry 0.12`, `score_sentiment 0.10`.
- **Why**: comments-and-replies briefs prioritise the creator's native engagement axis and a warm audience tone (sentiment). Cultural balance stays meaningful but conversion drops to 0.05.
- **Surface**: `--goal engagement`.

#### `default` (fallback when `campaign_goal` is empty/unknown)
- **Weights**: legacy DIMENSION_WEIGHTS shape — `industry 0.20`, `audience_country 0.15`, `country 0.12`, `audience_age 0.10`, `score_overall 0.10`, `score_conversion 0.10`. Small `funnel_buy_intent 0.04` slot so Engine 2 isn't entirely wasted in unconfigured brands.
- **Why**: brands ingested via the auto-detection flow often arrive without a goal. The default profile is a balanced fallback that doesn't punish them.

#### `redistribute_when_no_funnel(profile)`
- **Source**: `weights.py`.
- **Calculation**: when no `FunnelReport` is on disk for a creator, sum the three `funnel_*` weights and multiply every remaining weight by `1 + (drop_total / others_total)` so the active dims still sum to ~1.0. Returns a new profile with `_no_funnel` suffix on its name.
- **Real / inferred**: ⚙️ Math; preserves total.
- **Surface**: admin sees `weight_profile_used` field with the suffix — that's how we honestly say "this match was scored without funnel data".

#### `redistribute_when_no_score(profile, missing)`
- Same logic for `score_*` dims when the underlying Engine 3 component returned 0 (e.g. `score_sentiment` when sentiment never ran). Caller-driven: ranker passes `["score_sentiment"]` when `score.sentiment_score == 0` and the active profile has weight on it.

### `match.match_score` *(0–100)*
- **Source**: `ranker.py:compute_match_score()`.
- **Calculation**:
  1. Build per-dim values: cosines for `industry/country/audience_*`, normalised scalars for `score_*` and `funnel_*` (e.g. `score_conversion / 100`, `funnel_safety = 1 - complaint_ratio`).
  2. Drop any dim with no signal (e.g. funnel_* when `funnel is None`, `score_sentiment` when 0). Track the dropped names in `dropped_signals` and pass them to `redistribute_when_no_*`.
  3. Pull weights from the goal-resolved `MatchWeightProfile`.
  4. Weighted sum normalised by the *present* dims' total weight: `match_raw = Σ (w_dim × dim_value) / Σ w_dim`. The normalisation matters — without it, a brand whose funnel data is missing gets a smaller raw number than the same brand with funnel, which would unfairly punish creators in degraded mode.
  5. Add `noise = clamp(engagement_rate / 1000, 0, 0.01)` as a tiebreaker on identical cosines.
  6. Final = `clamp((match_raw + noise) * 100, 0, 100)`.
- **Real / inferred**: ⚙️ Heuristic blend with goal-aware weights.
- **Surface**: top-of-modal big number on the brand match modal; admin radar tile.

### `match.cultural_fit` *(0–100)*
- **Source**: `score.cultural_relevance` from Engine 3 — directly forwarded, *not* recomputed (T1.5 fix).
- **Why the change**: pre-T1, Engine 4 computed `0.4*country_cosine + 0.6*audience_country_cosine`. That duplicated Engine 3's much richer formula (which also includes Engine 2 Darija ratios) and the two implementations drifted. Now there's one source of truth: Engine 3 computes it, Engine 4 forwards it. The brand-side cosines still feed the radar so the visualisation isn't impacted.
- **Surface**: brand modal "Cultural" tile; admin gauge.

### `match.niche_fit` *(0–100)*
- **Source**: `cosines["industry"] * 100`.
- **Calculation**: cosine of one-hot `INDUSTRIES[brand.industry]` × `INDUSTRIES[creator.niche]`. Returns 100 when the niche tag matches exactly, 0 when they're orthogonal. Industries shared: `fashion, beauty, food, tech, telecom, ecommerce, health, education, real_estate, automotive, travel, music, sports, comedy, art`. Anything outside the list collapses to 0 — by design, we don't want fuzzy industry matching across tagged taxonomies (a `lifestyle` creator should NOT map to `telecom`).
- **Surface**: brand modal "Niche" tile.

### `match.risk_score` *(0–100, lower = safer)*
- **Source**: `ranker._composite_risk(score, funnel, sentiment)` — composite (T1.4 fix).
- **Calculation** (each component clipped to 0..100, weights renormalise when components missing):
  1. `authenticity_inverse = 100 - score.authenticity_score` — base weight 0.5, always present.
  2. `complaint = funnel.complaint_ratio * 100` — base weight 0.3, present only when `FunnelReport` exists.
  3. `sentiment_volatility = sentiment.sentiment_consistency * 100` — base weight 0.2, present only when sentiment present and consistency > 0. Note: `sentiment_consistency` is std-dev style (higher = more volatile = more risky), so we don't invert it.
  4. Tier penalty: if `score.tier ∈ {macro, mega}`, multiply by 1.1 (capped at 100). Higher-tier creators are higher-stakes for brands.
- **Provenance**: `match_breakdown.risk_components = {components: {...}, effective_weights: {...}, tier_penalty_applied: bool}` is surfaced in the admin JSON for "which axis is dragging risk up?" debugging.
- **Real / inferred**: ⚙️ Heuristic blend.
- **Surface**: brand modal "Risk" tile; admin sees the component breakdown via JSON. Explainer (T3.14) calls out the dominant failing component instead of the generic "elevated authenticity risk".

### `match.predicted_roi` *(0–100, directional)* + `roi_tier` + `roi_confidence`
- **Source**: `compute_match_score()`.
- **Calculation**:
  1. Base: `engagement_rate * log10(followers + 1) * (match_score / 100) * 8`, clipped to 100. The ×8 is a magic constant kept from the v0 ranker — calibrated so that a healthy macro-tier match lands in 30–60 range.
  2. **Confidence clamp** (T1.6): when Engine 3's `engagement_confidence == "low"`, cap `predicted_roi` at 50. Surfaces a "ROI capped — small sample" hint in the UI.
  3. `roi_tier` thresholds: ≥50 High, ≥20 Medium, else Low. The raw ROI number is fake-precise; the tier is what the UI shows in copy.
  4. `roi_confidence` mirrors Engine 3's `engagement_confidence` ("high" / "medium" / "low" / "unknown") — propagated through the matcher so the brand can see whether the ROI projection is built on solid data or a tiny sample of dated posts.
- **Real / inferred**: ⚙️ Directional heuristic — *not* a calibrated forecast. The `roi_tier` is the honest surface; `predicted_roi` is for the admin gauge only.
- **Surface**: brand modal "ROI tier" pill + adjacent confidence chip; admin sees the raw number.

### `match.explanation` *(1–2 sentence prose)*
- **Source**: `explainer.py:explain(brand, profile, breakdown, score, funnel=None, role="brand", goal_override=None)`.
- **Calculation**:
  - **Lead** (T3.12): `LEAD_TEMPLATES[goal][strength]` matrix selects "Strong sales fit", "Strong awareness fit", etc. `goal` resolved from `goal_override` (CLI `--goal`) > `brand.campaign_goal` > empty (generic "Strong fit"). `strength` band: ≥80 excellent, ≥65 strong, ≥50 moderate, ≥35 weak, else poor.
  - **Lead suffix**: picks the dim with the largest weighted *contribution* (not the largest raw cosine) to call out the strongest signal. Special phrasings:
    - `funnel_buy_intent` strongest + `goal == "sales"` → "audience showing real buy-intent".
    - `funnel_tufo` strongest + `goal == "awareness"` → "wide top-of-funnel reach".
    - `score_engagement` strongest + `goal == "engagement"` → "strong native engagement".
    - Else: niche / cultural / regional lead based on the same thresholds as v0.
  - **Signals** (second sentence): cultural alignment, engagement-band phrase (healthy/moderate/low for tier), and the risk callout.
  - **Risk warning** (T3.14): when `risk_score > 60`, identify the worst component. Brand-facing copy says "elevated audience complaint signal"; admin role unlocks the percentage ("8% audience complaint rate").
  - **BUFO quote pull-through** (T3.13): when `funnel_buy_intent` is the strongest dim AND `goal == "sales"` AND a `top_bufo_examples` entry exists, quote it: `audience says: "where to buy?"`. Truncated to 100 chars.
  - **Complaint quote** (admin only): when complaint is the worst risk component, also pull a `top_complaint_examples` quote. Brands never see specific complaint text — they see the generic "elevated complaint signal" line above.
- **Real / inferred**: ⚙️ Templated.
- **Surface**: brand modal "Why this works" card; admin pre-formatted (CLI `match` command also dumps it inline).

### `match_breakdown.dimensions` / `cosines` / `contributions` *(admin transparency)*
- **`dimensions`**: every per-dim value used in the score (cosines + scalars normalised to 0..1).
- **`cosines`**: subset of `dimensions` — just the five demographic/niche cosines that drive the radar chart on the brand modal.
- **`contributions`**: per-dim *weighted contribution* (`w_dim × dim_value`). What the explainer uses to pick the strongest signal. Sums to roughly the post-noise raw match.
- **Surface**: admin JSON only. Frontend reads `cosines` for the 5-axis radar (T3.17).

### `match_breakdown.weight_profile_used` / `dropped_signals`
- `weight_profile_used`: the resolved profile name with redistribution suffix, e.g. `"sales_default_no_funnel"` when running `--goal sales` against a creator without funnel data.
- `dropped_signals`: list of dims dropped due to missing inputs (`funnel_buy_intent`, `funnel_safety`, `funnel_tufo`, optionally `score_sentiment`).
- **Why**: the user's "missing-at-random" principle — we don't silently zero a missing input. We flag it and renormalise. Engine 4 surfaces both fields so the admin can audit "why did this match score change after Engine 2 ran?".
- **Surface**: visible at the bottom of the brand match modal as small print; admin CLI prints the profile name in the header line.

### Hard filters (`engine4/filters.py`)

Filters run BEFORE ranking and reject creators outright. Each rejection is a structured record `{kind, message, value?}` — admin sees the structured form, brand UI renders the `message`.

#### `hidden_by_admin`
- Triggered when `engine 1/output/admin_state.json[username].hidden == True`. Pre-existing.

#### `competitor_collab` *(T2.7)*
- **Calculation**: lowercase + `@`-strip both `brand.excluded_handles` and `creator.brand_collaborations`. Reject if any overlap.
- **Why**: most actionable rejection signal — a fashion brand doesn't want a creator who just ran a sponsored post for a competitor.
- **Surface**: brand modal red card; admin sees the matched handle in `value`.

#### `budget_tier_mismatch` *(T2.8)*
- **Calculation**: `BUDGET_ALLOWED_TIERS[brand.budget_range]` defines per-budget allowed creator tiers — `low: {nano, micro}`, `medium: {micro, mid}`, `high: {mid, macro, mega}`, empty: all. Rejected if `creator.tier ∉ allowed`. Pass `multi_tier=True` (CLI `--multi-tier`) to bypass this for big brands experimenting cross-tier.
- **Why**: a low-budget Tunisian SME can't afford a 15M-follower mega creator; surfacing them as matches is noise.

#### `below_min_score` (renamed from `below_min_score_30.0`)
- **Calculation**: `score.overall_score < min_score` (default 30). Same gate as v0; just structured rejection now.

#### `below_conversion_score_gate` / `below_engagement_score_gate` *(T2.9)*
- **Calculation**: `GOAL_SCORE_GATES[goal]` adds an extra threshold on top of `min_score` per goal. `sales` requires `score.conversion_score ≥ 50`; `engagement` requires `score.engagement_score ≥ 50`; `awareness` adds nothing (reach is the brief).
- **Why**: a generic 50-overall creator might qualify for a brand but they shouldn't qualify for a *sales* campaign if their conversion axis is weak.

#### `country_mismatch`
- **Calculation**: when `creator.country != brand.target_country`, fall back to `audience_top_countries[brand.target_country]` audience-share. Goal-aware threshold (T2.10): `awareness 0.15`, `engagement 0.25`, `sales 0.40`, default 0.30. Bypass with `multi_country=True`.
- **Why**: an awareness brand can accept smaller diaspora audience signal than a sales brand needing concentrated buyer geography.

### `format_rejection(rejection)` *(T3.15)*
- **Source**: `explainer.py`.
- **Calculation**: returns the `message` field from the structured rejection. Falls back to `kind.replace("_", " ").capitalize()` when message is missing (legacy strings).
- **Surface**: CLI rejection log + brand modal red card. The frontend reads `rejection.message` directly.

### CLI ergonomics *(T3.18)*
- `python -m engine4.cli match --brand <slug> --goal sales` — override `brand.campaign_goal` for what-if analysis. Re-uses the same brand JSON; only the weight profile changes.
- `python -m engine4.cli match --brand <slug> --multi-tier` — bypass `budget_tier_mismatch` filter.
- `python -m engine4.cli match --brand <slug> --multi-country` — bypass `country_mismatch` filter.
- Outputs `engine4/output/match_<slug>_top<N>.json` with: results array (each with match + cosines + contributions + risk_components + dropped_signals + roi_confidence + weight_profile_used), top-level `weight_profile_used`, structured `rejected[]` log.

### API ergonomics
- `POST /api/match` body: `{brand_slug, influencer_username, goal_override?, role?}`. Returns the single-pair match result with all the new fields (or `rejected: true` + structured rejection).
- `GET /api/brands/{slug}/matches?top=10&multi_country=&multi_tier=&goal=&role=` — same shape, brand-side top-N.

### Frontend surface *(T3.17)*
- **Brand match modal** (`/brand/<slug>`):
  - Goal what-if selector strip above the creator grid (`Brand default` / `Sales` / `Awareness` / `Engagement`) — re-runs the matcher with `goal_override` per click.
  - 4 KPI tiles (Match / Cultural / Niche / Risk) — unchanged.
  - ROI tier pill + adjacent confidence chip with "ROI capped — small sample" hint when `roi_confidence == "low"`.
  - 5-axis radar (`MatchRadar` component, recharts) showing the demographic + niche cosines (Niche / Country / Age / Gender / Audience), 0..100 scale.
  - "Why this works" prose card.
  - Profile + dropped-signals strip at the bottom — small print so the brand can see honest-mode renormalisation flags.
  - Structured rejection card (when filtered out) — kind as the title, message as the body, no raw `reason` string.

### What is intentionally NOT done in Engine 4
- **ML ranking** — kept as transparent heuristics so the explainer can name the load-bearing dim.
- **`_diversify` rewrite** — current implementation is a no-op on small datasets; rewriting before data scales is premature.
- **Hyperlocal city matching** — Engine 1's city signal is too sparse; fix upstream first.
- **Brand-keyword × post-text overlap** — cheap but redundant once `industry × conversion_score` is correctly weighted.
- **Multi-touch attribution / real conversion measurement** — needs real campaign data we don't have.
- **Creator availability filter** — needs campaign-state data outside our scope.

### Validation matrix *(2026-05-02 smoke test)*

After enhancement work, ran `python -m engine4.cli match-all --top 5` against the three test fixtures (eya.naccache + haninerahal + saadlamjarred1) for both brand fixtures (eshop + ishri):
- Default goal → `default_no_funnel` profile picked (brand JSONs lack `campaign_goal`).
- `--goal sales` → all three creators correctly rejected: `Sales brief requires conversion ≥ 50; got 30.8 / 30.6 / 10.3`. Confirms T2.9 gate fires.
- `--goal awareness` → 2 matched, saad rejected on country (`6% of audience in TN, awareness brief requires ≥ 15%`). Confirms T2.10 threshold.
- haninerahal jumped 58.17 → 67.1 between default and awareness profiles (audience-country dominates awareness). Confirms goal-tuned weights re-rank visibly.

---
