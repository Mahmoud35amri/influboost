# Engine 1 — Data Collection

> **Audience:** team members who need to understand and pitch Engine 1
> without reading the code. Read this once, then you can answer any judge
> question about what we collect, how, and why it beats Campaygn.

---

## 1. What Engine 1 is, in one paragraph

Engine 1 is the **data ingestion layer** of the platform. It feeds every
other engine. Two completely different pipelines live inside it:

1. **Brand auto-detection** — give it a website URL (and optionally social
   handles), and it builds a complete `BrandProfile` automatically. This is
   the *"zero-effort onboarding"* story from the brief — the small business
   owner who knows nothing about marketing pastes one URL and gets a brand
   DNA profile back in two minutes.
2. **Influencer scraping** — give it a username + platform, and it builds a
   complete `InfluencerProfile` with posts, comments, engagement, and a stack
   of NA-tuned heuristic signals (niche, country, fake-follower ratio,
   audience demographics, language per post).

Both pipelines emit standardised dataclasses defined in `models.py`. Engine 2
(NLP/sentiment), Engine 3 (scoring), and Engine 4 (matching) all read those
JSON files. **Nothing downstream sees the scraping internals.** The contract
is the dataclass shape, not the scraping plumbing.

---

## 2. Why Engine 1 matters for the pitch

Campaygn (Ykone's existing global tool) **already does scraping**. It has 36M
profiles. So scraping itself is not differentiation. The differentiation lives
in **what we extract on top of the raw data** — the North African
intelligence layer that Campaygn cannot do because it's calibrated for
European luxury, not Maghrebi micro-influencers.

The pitchable wins inside Engine 1:

| Feature | Why it's defensible vs Campaygn |
|---|---|
| Brand auto-detection from one URL | Campaygn requires a marketing manager to fill in a form. We do it for the SME owner who can't. |
| Free Facebook + YouTube brand-page scraping | Campaygn charges per platform. We use Playwright headless rendering for the brand side at zero API cost. |
| Niche + country + city auto-inference for influencers | Campaygn shows raw bio text. We classify into the same vocabulary brands use, so matching is apples-to-apples. |
| Fake-follower ratio (heuristic) | Campaygn's equivalent costs $300/mo via Modash/HypeAuditor. Ours is free, computed from data we already scrape. |
| Audience age/gender/country splits (heuristic) | Same — Campaygn's exact splits need a paid tier; ours uses NA-tuned hashtag and language signals. |
| Per-post language tagging (Arabic / Darija / French / English / mixed) | Campaygn's content scanner is Latin-only and cannot read Arabic script at all. |
| Cultural keyword vocabulary (Ramadan, Eid, hijab, couscous, telecom brands) | Campaygn's keyword scanner is built for Latin languages. We ship NA-specific keyword tables. |

---

## 3. The two pipelines

### 3.1 Brand pipeline

**Input:** a brand website URL. Optionally — Instagram handle, TikTok handle,
Facebook page URL, YouTube channel URL, LinkedIn company URL.

**Output:** a single `BrandProfile` JSON file.

**What it does, step by step:**

1. **Loads the website** with Playwright (headless Chromium, JS-rendered).
   Plain `requests` would miss anything React-rendered, which is most modern
   sites — Playwright sees what a real browser sees.
2. **Parses the HTML** with BeautifulSoup. Extracts:
   - `brand_name` — from `<title>`, `og:site_name`, or `h1`
   - `description` — from `<meta name="description">` or visible "about" text
   - `logo_url` — from `og:image`, favicon, or detected `<img>` near the header
   - `keywords` — from meta tags, augmented with hashtags from socials
3. **Detects social links in the page** — IG, TT, YT, FB, LinkedIn icons in the
   footer/header. Extracts handles automatically. The user doesn't have to
   know their own handles.
4. **Infers `target_country`** from three signals: ccTLD (`.tn` → TN, `.ma`
   → MA, etc.), `<html lang>`, and `og:locale`.
5. **Infers `industry`** by scoring the bio + keywords + extracted hashtags
   against the `INDUSTRY_KEYWORDS` table (12 NA-relevant categories — fashion,
   food, telecom, beauty, travel, tech, ecommerce, health, education,
   real estate, automotive, plus tone keywords).
6. **Infers `brand_tone`** the same way, scored against the `TONE_KEYWORDS`
   table — luxury, fun, educational, professional, affordable.
7. **Enriches from social pages** if handles are available:
   - Instagram + TikTok via EnsembleData API (paid, with caching)
   - Facebook + YouTube via Playwright (free, scrape page directly)
   - LinkedIn — link captured, not yet enriched
8. **Aggregates `social_followers`** across every connected platform.
9. **Computes `posting_frequency`** as posts-per-week from real timestamps
   (recent posts ÷ weeks-between-first-and-last-post — not a hardcoded fake).
10. **Infers `target_audience_age` and `target_audience_gender`** by combining
    hashtag content signals (e.g. `gym` → 18–30 male, `hijab` → 18–35 female,
    `famille` → 25–45 all) with platform demographic priors (TikTok skews
    young, LinkedIn skews older).
11. **Sets `auto_detected = True`** and saves the JSON.

The whole thing runs in 5–15 seconds on cold cache, instant on warm cache.

### 3.2 Influencer pipeline

**Input:** a username (without `@`) plus a platform (`instagram` or `tiktok`).

**Output:** a single `InfluencerProfile` JSON file with posts, comments, and
the NA-tuned heuristic enrichment.

**What it does, step by step:**

1. **Calls EnsembleData API** for user info (3 units IG, 1 unit TT). Gets
   followers, following, total posts, bio, full name, etc.
2. **Calls EnsembleData API** for the user's recent posts (~10 IG posts, ~10
   TT posts per "depth"). Each post has likes, comments_count, views, caption,
   media type, date, and hashtags extracted from the caption.
3. **For each post, calls EnsembleData API** for the top comments (max 15 IG,
   max 30 TT — that's the API ceiling, not our limit). This is the slowest
   and most expensive step, hence the `fetch_comments=False` toggle when
   brand-side enrichment doesn't need them.
4. **Computes engagement rate** as `(avg_likes + avg_comments) / followers × 100`.
5. **Extracts `brand_collaborations`** from `@mentions` in captions, deduped.
6. **Tags every post with a `language`** (Arabic / Darija / French / English /
   mixed) using a script-ratio + dialect-marker heuristic. This routes
   downstream NLP to the right model and saves Engine 2 cost.
7. **Runs the heuristic enrichment block** (see section 4) — niche, country,
   city, audience splits, audience top countries, fake-follower ratio,
   follower growth proxy.
8. **Saves the JSON.**

Cost: roughly 11 units for an influencer with comments, 3 units without. The
EnsembleData free tier is ~250 units/day, so a demo run of ~20 influencers
fits comfortably. **Every API call is disk-cached**, so re-running the same
influencer in dev is free.

---

## 4. The heuristic enrichment layer (the real value)

This is where Engine 1 stops being a wrapper around an API and starts being
the *North African intelligence layer*. Every field below is computed from
data we already pay for — no extra API cost.

### 4.1 `niche` — the influencer's content category

We score the influencer's bio + their post hashtags against the
`INDUSTRY_KEYWORDS` table. Hashtag matches count double versus bio matches
because hashtags are intentional self-classification. The top-scoring industry
becomes the `niche`. Categories cover NA realities: telecom keyword list
includes Ooredoo, Tunisie Telecom, Inwi, Maroc Telecom, Djezzy, Mobilis. Food
includes couscous, tajine, makloub, fricassé. Fashion includes hijab, abaya,
foulard. **A Tunisian fashion blogger gets `niche="fashion"`. A
Moroccan-telecom-accessory creator gets `niche="telecom"`.** Campaygn would
have to rely on raw bio text — we map to a controlled vocabulary that Engine
4 can match against `BrandProfile.industry` directly.

### 4.2 `country` and `city` — where the influencer is

Three resolution levels in priority order:

1. **TikTok provides `region` directly** from their API — strongest signal.
2. **Bio parsing** for known NA city names (Tunis, Sfax, Sousse, Casablanca,
   Marrakech, Rabat, Algiers, Oran, Tripoli, Cairo, ~30 cities total).
3. **Country-name and brand-token fallback** in hashtags or captions
   ("tunisie" / "تونس" / "ooredootn" → TN).

Output ISO code (`TN`, `MA`, `DZ`, `LY`, `EG`) and a city string when
detectable. Engine 3 uses `country` to pick the right `CulturalWeightProfile`
(Tunisia weights are different from Morocco weights for the same engagement
rate). Without this, the cultural pitch is empty words.

### 4.3 `audience_age_split` and `audience_gender_split`

We adapt the existing `AUDIENCE_SIGNALS` table (already used for brand-side
inference) to the influencer's content:

- Each hashtag is mapped to an `(age_range, gender_signal, weight)` triple.
  `gaming` → 16–24 male. `maquillage` → 18–34 female. `famille` → 25–45 all.
  `ramadan` → 18–50 all (broad).
- The platform adds a prior: TikTok center 22 ±8 years, Instagram center 26
  ±10 years, Facebook center 35 ±12 years.
- The industry of the influencer is a fallback when hashtag signals are
  sparse: telecom defaults to 18–45 all, beauty to 18–34 female, etc.

The output is a single age range like `"18-34"` plus a confidence label
(low/medium/high). We then **convert that range into a probability split
across standard age buckets** — `{"18-24": 0.4, "25-34": 0.4, "13-17": 0.05,
"35-44": 0.05, "45-54": 0.05, "55+": 0.05}`. Higher confidence = tighter mass
on the central buckets. Lower confidence = wider spread.

Same approach for gender: a `male`/`female`/`all` signal becomes
`{"male": 0.7, "female": 0.3}` with the skew controlled by confidence.

**This is a heuristic, not ground truth.** Modash and HypeAuditor measure
real audience demographics from logged-in panels — that's a $300/month tier
we don't have. Our pitch line: *"For audience demographics we use a
multi-signal heuristic combining hashtag patterns and platform priors,
calibrated for North African content. Paid platforms like Modash give exact
breakdowns; ours gets directionally right answers from data the API already
returns."*

### 4.4 `audience_top_countries`

Soft probability over NA country codes for who the audience actually is.
Combines:

1. **Prior: the influencer's own country** carries most of the weight (a
   creator in Tunis has a TN-heavy audience by default).
2. **Country tokens in bio + captions + hashtags** — direct mentions of
   "tunisie", "maroc", brand names like "ooredoo", "inwi".
3. **Comment text and author signals** — country/city tokens in what
   commenters write.
4. **Caption language mix** — heavy Arabic script tilts toward primary
   country; presence of French tilts toward TN/MA/DZ (those countries have
   strong French audiences); English-only tilts more toward "other".

Output looks like `{"TN": 0.90, "MA": 0.07, "DZ": 0.03, "other": 0.0}` and
sums to 1. Engine 4 uses this to compute audience-overlap with the brand's
`target_country`. Without this, every influencer looks identical to a brand
targeting Tunisia vs Morocco.

### 4.5 `fake_followers_ratio` — heuristic 0.0 to 1.0

The most pitchable single number. Combines four signals, no extra API cost:

| Signal | Weight | What it catches |
|---|---|---|
| Engagement vs expected band for tier | 0.40 | A "macro" creator (100K–1M followers) with 0.3% engagement is suspicious — healthy macros sit at 1.0–1.8%. |
| Followers/following ratio anomaly | 0.20 | Real creators have followers ≫ following (5:1+). Follow-for-follow farms sit at 1:1. |
| Comment text quality | 0.30 | Ratio of low-effort comments — single emoji, ≤3 chars, generic strings ("nice", "🔥", "ok"). High ratio = bot engagement. |
| Bio quality flag | 0.10 | Empty bio with a huge follower count is a known buy-followers tell. |

Output is a single float 0.0–1.0. Engine 3's `authenticity_score` reads it
directly. **The expected engagement bands are tier-aware** — what's healthy
for a nano (<1K) is suspicious for a mega (>1M):

| Tier | Healthy ER | Suspect ER |
|---|---|---|
| nano (<1K) | 7%+ | <2% |
| micro (1K–10K) | 4–8% | <1.5% |
| mid (10K–100K) | 2–5% | <1% |
| macro (100K–1M) | 1–3% | <0.5% |
| mega (1M+) | 0.5–2% | <0.2% |

This is the same logic Modash uses internally, just with publicly known
industry bands instead of their proprietary panel.

### 4.6 `follower_growth_rate` — engagement-velocity proxy

Real follower growth needs two snapshots over 30 days. We don't have time.
Honest proxy: compare the average engagement (likes + comments) of the 3
most recent posts vs the 3 oldest posts in the sample, capped at ±50%. Not
the same thing as actual follower growth, but it tracks creator momentum.
**Code clearly labels this as an engagement-velocity proxy, not measured
follower change.** Engine 3 should weight it lower than the other signals.

### 4.7 Per-post `language`

Lightweight script-ratio + dialect-marker classifier. No external dependency:

- **Arabic Unicode block ratio > 30%** + presence of Darija markers (بزاف,
  كيفاش, شنوا, نحب, مزيان, باراكا, بصح, وش, علاش, فاش...) → `darija`
- **Arabic ratio > 30%, no Darija markers** → `ar`
- **French diacritics + French stopwords** → `fr`
- **Both scripts in meaningful amounts** → `mixed`
- **Latin only with English markers** → `en`

Engine 2 uses this to **route each post to the right sentiment model** —
Darija posts to DarijaBERT, MSA Arabic to CAMeLBERT, French to a Latin model.
Without this routing, every post would have to go through the slowest model
(Atlas-Chat), which is 50–200× slower than BERT. **This single field is the
reason Engine 2's cascade architecture is feasible at all.**

---

## 5. The North African intelligence vocabulary

Engine 1 ships several keyword tables in `utils.py`. These are the
hand-curated NA-specific knowledge that lets every other engine speak the
right language. Listed here so you can name them in the pitch:

| Table | What's in it | Used by |
|---|---|---|
| `INDUSTRY_KEYWORDS` (12 categories) | NA-relevant industry terms in EN/FR/AR/Darija — couscous, tajine, hijab, foulard, Ooredoo, Tunisie Telecom, Inwi, etc. | Niche detection (influencer + brand) |
| `TONE_KEYWORDS` (5 tones) | luxury, fun, educational, professional, affordable — in EN + FR | Brand tone detection |
| `AUDIENCE_SIGNALS` (~40 entries) | Hashtag → (age range, gender, weight). Includes Arabic and Darija tags. | Brand and influencer audience inference |
| `NORTH_AFRICAN_CITIES` (~30 cities) | Tunis, Sfax, Casablanca, Marrakech, Algiers, Oran, Tripoli — with country code | Influencer location detection |
| `COUNTRY_NAME_HINTS` | English/French/Arabic country names → ISO code | Country detection in bio/captions/comments |
| `COUNTRY_BRAND_HINTS` | Telecom and major brand handles → country | Country detection from hashtags |
| `EXPECTED_ENGAGEMENT_BANDS` | Per-tier healthy/suspect engagement rate ranges | Fake-follower heuristic |
| `DARIJA_MARKERS` | Arabic-script Darija tokens (بزاف, كيفاش, etc.) | Per-post language detection |
| `FRENCH_STOPWORDS` | Lightweight French stopword set | Per-post language detection |
| `LOW_QUALITY_COMMENTS` | Generic / spammy comment strings | Fake-follower comment-quality signal |

When Campaygn says they support "Arabic content," they mean the script. We
support **the actual vocabulary North African creators use, in the actual
mix of languages they use it in.**

---

## 6. Cost discipline (the "why we can run a demo" story)

EnsembleData has no rate limit but a **hard daily unit cap** (error 495).
Without discipline, three brand collections eat the whole free tier. We
shipped four pieces to keep cost down:

1. **Disk cache** — every API response is hashed by `(endpoint, params)` and
   written to `engine 1/.cache/`. Re-running the same influencer or brand
   in development is free. Demo day: pre-warm cache the night before, run
   offline.
2. **`fetch_comments=False` mode** — brand-side enrichment doesn't need
   per-comment text, only follower count + hashtags. Skipping comments
   drops a brand call from ~50 units to ~11 units (the original audit doc
   has the math).
3. **Quota-tracking module** — at session start, calls a free EnsembleData
   endpoint to log current quota. Cheap visibility into how much budget
   remains.
4. **Explicit `QuotaExhaustedError`** on 495 — surfaces the real cause
   instead of a cryptic "API failed" message. Easier to handle in higher
   layers (e.g. fall back to fixtures for the demo).

**One brand call after Phase A: ~11 units. One IG influencer with comments:
~37 units. Cache hits: 0 units.** A 250-unit free day = ~22 brand calls or
~6 cold influencer scrapes plus unlimited cache hits.

---

## 7. Output contracts — what other engines see

Both pipelines emit JSON files via `models.to_json()`. The dataclass shapes
are defined in `/models.py` and are the only contract Engine 2/3/4 depend on.
**Engine 1's scraping internals are private.** Anyone consuming our output
just calls `from_json(InfluencerProfile, "path/to/file.json")`.

### `InfluencerProfile` — the keys downstream cares about

| Field | What it is | Who reads it |
|---|---|---|
| `username`, `platform`, `full_name`, `bio` | Identity | Everyone |
| `followers`, `following`, `total_posts` | Volume | Engine 3 (engagement_score, tier classification) |
| `engagement_rate`, `avg_likes`, `avg_comments` | Engagement | Engine 3 |
| `niche` | Content category | Engine 3 (consistency_score), Engine 4 (matching) |
| `country`, `city` | Location | Engine 3 (cultural weight profile selection) |
| `audience_age_split`, `audience_gender_split`, `audience_top_countries` | Audience demographics | Engine 4 (audience overlap with brand target) |
| `fake_followers_ratio` | Authenticity heuristic | Engine 3 (authenticity_score) |
| `follower_growth_rate` | Velocity proxy | Engine 3 (growth_score, weighted lower) |
| `brand_collaborations` | Past brand mentions | Engine 4 (collaboration history feature) |
| `posts[].text`, `posts[].hashtags` | Caption + tags | Engine 2 (sentiment text), Engine 4 (hashtag overlap) |
| `posts[].language` | Per-post lang tag | Engine 2 (model routing) |
| `posts[].comments[].text` | Comment text | Engine 2 (audience sentiment) |
| `scraped_at` | Timestamp | Engine 3 (freshness) |

### `BrandProfile` — same idea on the brand side

Symmetric to InfluencerProfile but brand-shaped. Industry, target audience
age/gender/country, content categories, brand tone, posting frequency,
content style, social followers aggregated, logo URL. Engine 4's matching is
literally `cosine(brand_vector, influencer_vector)` over fields that exist
on both sides.

---

## 8. What's deliberately out of scope

Things judges might ask about that we *consciously* don't do, and the
answer for each:

| Field / feature | Why it's out of scope |
|---|---|
| Real audience demographics (panel-measured age/gender/country) | Needs Modash or HypeAuditor (~$300/mo). Heuristic is the next-best thing and is honest about it. |
| True follower growth over 30 days | Needs longitudinal scraping. Hackathon is 48 hours. Proxy is honest about being a proxy. |
| YouTube *influencer* scraping | Brand-side YouTube page scraping is shipped. Influencer YouTube scraping is a 1-hour add we deprioritised — IG + TikTok cover the demo creators. |
| LinkedIn *influencer* scraping | LinkedIn isn't where North African creators live. Brand-side LinkedIn capture is enough. |
| Instagram Story metrics, saves, sends | Not in any free API. Industry-wide gap, not ours specifically. |
| Sarcasm and irony detection | Engine 2's plan flags this as future work. |
| Real-time streaming | Batch-only by design. |

The brand-side onboarding screen ("Is this you? Adjust anything that's
wrong" — theme3 line 24) is where the user fills in fields we can't measure:
campaign goal, budget range, plus corrections to our auto-detection. **The
heuristics are the starting point, not the final answer.**

---

## 9. Pitch hooks — direct talking points

Drop these into any pitch deck or judge Q&A.

### When asked "what's the differentiation vs Campaygn?"

> Campaygn is a Ferrari built for European highways — luxury fashion brands,
> Latin-script Instagram, English-and-French content. We built a Land Rover
> for North African terrain. Same category, completely different vehicle.
> Engine 1 is the chassis: it reads Darija, it knows Tunisian cities and
> Moroccan telecom brands, it tracks Ooredoo and Inwi, it tags every post in
> the language it's actually written in. Campaygn's keyword scanner is built
> for Latin languages and cannot do any of that.

### When asked "how do you score influencer authenticity without paying for HypeAuditor?"

> Three signals, all from data the public API already returns. One: real
> creators have engagement rates inside known industry bands per tier — a
> macro creator with 0.3% engagement is suspicious, healthy macros sit at
> 1.0–1.8%. Two: real creators have followers ≫ following (5:1 or higher).
> Follow-for-follow farms sit at 1:1. Three: real comments have content —
> bot engagement is mostly emoji-only or single-word generics. We weight
> these 40/20/30 plus a small bio-quality signal and ship a fake-follower
> ratio between 0 and 1. It's heuristic, not forensic, but it's free, and
> it correlates with what Modash measures with their paid panel.

### When asked "how do you handle Darija and Arabizi when global tools can't?"

> Engine 1 tags every post with a language label — Arabic, Darija, French,
> English, mixed — using a script-ratio plus dialect-marker classifier. We
> ship a hand-curated list of Darija markers in Arabic script (بزاف, كيفاش,
> شنوا, مزيان, نحب) and Latin script (bzaf, mashi, wallah, khoya). That tag
> routes the post to the right sentiment model in Engine 2. Without that
> routing, every post would have to go through Atlas-Chat, which is 50–200
> times slower than BERT-class encoders. Engine 1's language tagging is what
> makes the entire NLP cascade economically feasible.

### When asked "how does the brand auto-detection actually work?"

> One URL in. Playwright opens the website with a real headless browser,
> sees what JavaScript renders. We extract title, description, logo, social
> links, country from the TLD. We hit the brand's Instagram and TikTok via
> EnsembleData, scrape Facebook and YouTube pages directly with Playwright
> at zero API cost. We score the bio and hashtags against a North African
> industry vocabulary — fashion includes hijab, food includes couscous,
> telecom includes Ooredoo and Inwi. We infer audience age and gender from
> hashtag patterns plus platform priors. The whole thing finishes in 5–15
> seconds and produces the same brand DNA fields a marketing manager would
> spend an hour writing by hand.

### When asked "what stops you scraping more?"

> Quota discipline. We cache every API response on disk by (endpoint,
> params) hash. Demo runs are pre-warmed the night before, so live-demo
> scraping cost is zero. We also have a fetch_comments toggle so brand-side
> enrichment skips per-comment calls — drops a brand collection from 50 API
> units to 11. We track quota usage at session start through a free
> EnsembleData endpoint. We can run roughly 22 brand collections or 6 cold
> influencer scrapes per free-tier day, plus unlimited cached re-runs.

### When asked "what data does the influencer dashboard show?"

> Public metrics — followers, engagement, niche, country, posts. Inbound
> brand interest. Commercial inputs the influencer controls — rate card,
> availability, brand exclusions, accepted niches. **What we deliberately
> hide from the influencer:** their fake-follower ratio, their internal
> score, the audience splits we inferred. Those are proprietary trade
> secrets and would invite gaming. The influencer's leverage isn't *"here's
> why we scored you 67/100."* It's *"here are 3 brands that match you, set
> your rate, accept or decline."* Genuine two-sided marketplace, without
> exposing the scoring engine. Same principle on the brand side: brand
> owners see the match score and a plain-language explanation, not the raw
> heuristic numbers underneath, because they'd misinterpret them.

---

## 10. File map (where each thing lives)

So your teammate can navigate the code if they want to — but everything in
this doc explains the *what* and *why*, no code reading required.

| File | Role |
|---|---|
| `engine 1/collector.py` | CLI entry + orchestration (influencer / brand / batch) |
| `engine 1/instagram_collector.py` | IG pipeline — API calls, parsing, enrichment block |
| `engine 1/tiktok_collector.py` | TT pipeline — same shape as IG |
| `engine 1/brand_collector.py` | Brand auto-detection from URL + socials |
| `engine 1/utils.py` | All shared helpers + the NA keyword tables and heuristics |
| `engine 1/cache.py` | Disk cache for EnsembleData responses |
| `engine 1/quota.py` | Quota tracking + `QuotaExhaustedError` |
| `engine 1/config.py` | API token, defaults, output paths, logger |
| `engine 1/__init__.py` | Lazy imports so brand_collector works without ensembledata installed |
| `engine 1/output/` | Where JSON results land |
| `engine 1/.cache/` | Disk cache (gitignored) |
| `engine 1/plan/engine1-audit-and-fixes.md` | The original audit + Phase A/B/C plan |
| `models.py` (project root) | `InfluencerProfile`, `BrandProfile` dataclasses + JSON helpers |

---

## 11. One-line summary for the elevator pitch

> Engine 1 turns one URL or one username into a culturally-intelligent
> profile that Campaygn cannot produce — North African industry vocabulary,
> Darija detection, fake-follower heuristics, audience demographics inferred
> from hashtag and language signals. Same engine reads brands and reads
> influencers. Both sides become vectors that Engine 4 can match.
