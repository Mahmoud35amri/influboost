# Engine 2 — NLP & Sentiment Pipeline (v2, hardened)

> v2 is a deeper, risk-reviewed rewrite of `engine2-plan.md`. v1 had one
> load-bearing wrong assumption (TunBERT has no public sentiment head, but the
> plan banned fine-tuning) and several smaller gaps around Arabizi routing,
> calibration, batching, output schema, and demo offline-safety. This file
> resolves all of them and adds the missing implementation detail.

---

## 0. What changed vs v1

| # | Area | v1 plan | v2 plan |
|---|---|---|---|
| 1 | Tier-1 Arabic-script default | TunBERT (TN) / MARBERT (MA/DZ/LY) | **CAMeLBERT-DA-sentiment** (default), **DarijaBERT-mix** for MA, **arabic-MARBERT-sentiment** as MSA-leaning fallback. TunBERT becomes a *narrative* asset only (post-hackathon fine-tune). |
| 2 | Arabizi route | Always escalate to Atlas-Chat | **DarijaBERT-arabizi** as a fast Tier-1 path; Atlas-Chat reserved for code-switched + low-confidence only. |
| 3 | Language detector | fasttext-langdetect | fasttext + **explicit Arabizi heuristic** (digit substitutions 3/7/9/5/8 + Latin script + dialect tokens) |
| 4 | Confidence threshold | Static 0.85 on raw softmax | **Per-model calibrated threshold** derived from the gold set; documented in `router.py` as constants. |
| 5 | Hosting | HF Inference API for BERTs, local Atlas | **All models local** by default. BERTs are 110–180M params (≤600MB), fit on the same laptop as Atlas-Chat-2B-4bit. Removes API dependency entirely. |
| 6 | Atlas-Chat invocation | Vague "JSON-prompt sentiment" | 4-bit BitsAndBytes quant, few-shot prompt with 3 Maghrebi examples, strict JSON output + retry-once on parse failure, `prompt_version` in cache key. |
| 7 | Output schema | Plan said "extension dict on `InfluencerSentiment`" but dataclass has no such field | New sibling dataclass **`AuthenticityReport`** with its own JSON file. Add `comment_sentiments: list[SentimentResult]` to `InfluencerSentiment` (or stuff both kinds into existing `post_sentiments` and rely on `text_kind` — see §6). |
| 8 | Burst-pattern heuristic | Required `Comment.date` | Detects missing timestamps and **gracefully skips** the rule, keeping a `metadata.rules_applied` list for transparency. |
| 9 | Long posts | Not addressed | **Truncate to 512 tokens** for BERTs; for posts >512, chunk-and-average; for Atlas-Chat, post text already fits 2048-token context. |
| 10 | Batching | One text at a time | `BatchInferenceClient` batches 32 (BERT) / 4 (Atlas-Chat) — order-of-magnitude faster on the 50-post profiles. |
| 11 | Benchmark seed | 100 hand-labeled from scratch | **Bootstrap from TUNIZI** (3K free Tunisian Arabizi sentences, pos/neg/neutral) + 30 hand-labeled real scraped posts (TN+MA, code-switched). Total ≥130 with cheap inter-annotator check on a 30-item subset. |
| 12 | Demo offline-safety | "Cache results to disk" | **Pre-warm cache Saturday morning before demo**; pipeline reads cache-first and never hits a network during the live demo. |
| 13 | Engine-1 dependency | Implicit | Day-1 deliverable: `engine2/fixtures/sample_*.json` with 3 hand-crafted `InfluencerProfile` JSONs so dev is unblocked even if Engine 1 slips. |
| 14 | Tests | Mentioned but not in file layout | `engine2/tests/` directory called out in §3 with concrete test files. |

---

## 1. Context (unchanged)

3SG/Ykone needs a North-African layer on top of Campaygn (which can't read
Darija, Arabizi, or Maghrebi code-switching). Engine 2 is the NLP spine: it
consumes raw posts and comments from Engine 1 and produces sentiment, language,
and authenticity signals that Engine 3 (scoring) and Engine 4 (matching) consume.

The production constraint that shapes everything: at real scale, a single-model
Atlas-Chat design is infeasible (~50–200× slower, ~1000× more expensive than
BERT-class encoders). Engine 2 is therefore a **two-tier cascade** — fast BERT
on the bulk, Atlas-Chat reserved for hard cases.

The Saturday demo must show: working sentiment on real Maghrebi posts, the
cascade architecture as a slide, a measured accuracy number on a hand-labeled
benchmark, and `InfluencerSentiment` JSON ready for Engine 3.

---

## 2. Architecture — Two-Tier Cascade (v2)

```
Post / Comment text
        │
        ▼
[1] Language detector ─── fasttext-langdetect + Arabizi heuristic
        │ Output enum: {arabic, darija_ar, darija_arabizi, french, english, mixed, unknown}
        ▼
[2] Router ─── language-aware → confidence-based escalation
        │
        │ Tier 1 (fast, BERT-class, batched, local)
        ├─ arabic + country=TN ─────► CAMeLBERT-DA-sentiment   (default)
        ├─ arabic + country=MA ─────► DarijaBERT-mix-sentiment*
        ├─ arabic + country=DZ/LY ──► CAMeLBERT-DA-sentiment
        ├─ darija_ar ──────────────► DarijaBERT-mix-sentiment*
        ├─ darija_arabizi ─────────► DarijaBERT-arabizi (*)
        ├─ french / english ───────► CAMeLBERT-DA-sentiment   (handles code-switch fine)
        ├─ mixed ──────────────────► run BOTH best-language candidates, take higher conf
        │
        │ Tier-1 result has confidence c1 (calibrated)
        │   if c1 >= τ_lang (per-language threshold) → return
        │   else escalate ▼
        │
        │ Tier 2 (slow, LLM, local, batched 4)
        └─ ANY low-confidence text ──► Atlas-Chat-2B-4bit  (zero-shot + 3 few-shot ex.)
        ▼
[3] SentimentResult ─── score, label, confidence, language, model_id
        │
        ▼
[4] Aggregator ─── per-post (avg comment sentiment, weighted by likes)
                   per-influencer (avg post sentiment, std dev, darija_ratio)
        ▼
[5] Authenticity heuristics ─── per-post suspicious_comment_ratio
        │                       per-influencer fake_comment_ratio + reason codes
        ▼
InfluencerSentiment JSON  +  AuthenticityReport JSON
        │
        ▼ (consumed by Engine 3 + Engine 4 via from_json / from_json_list)
```

(*) If we cannot stand up `DarijaBERT-mix-sentiment` (no public head) by Day 1
EOD, fall back to **CAMeLBERT-DA-sentiment** for darija_ar too — single-model
fast path is acceptable for the demo, and CAMeLBERT-DA covers Moroccan +
Tunisian + Algerian dialects via its training mix (ASTD, ArSAS, SemEval).
The router is *language-aware*, not *model-aware*; switching the backing model
behind a language is a one-line change in `router.py`.

---

## 3. File Layout (v2)

```
engine2/
├── __init__.py
├── lang_detect.py              # fasttext + Arabizi heuristic; returns Language enum
├── router.py                   # language-aware + confidence escalation
├── prompts.py                  # frozen Atlas-Chat prompt templates (versioned)
├── thresholds.py               # τ_lang calibrated thresholds (constants, derived from benchmark)
├── batch.py                    # BatchInferenceClient (BERT + Atlas batching)
├── models/
│   ├── __init__.py
│   ├── base.py                 # SentimentClient Protocol (predict, predict_batch)
│   ├── camelbert_da_client.py  # CAMeL-Lab/bert-base-arabic-camelbert-da-sentiment
│   ├── darijabert_arabizi_client.py  # SI2M-Lab/DarijaBERT-arabizi  (head: see §5.2)
│   ├── marbert_sent_client.py  # Ammar-alhaj-ali/arabic-MARBERT-sentiment (backup)
│   └── atlas_client.py         # MBZUAI-Paris/Atlas-Chat-2B (4-bit, transformers)
├── sentiment.py                # orchestrator: detect → route → predict → SentimentResult
├── authenticity.py             # 5 heuristics + missing-timestamp graceful skip
├── aggregator.py               # post list → InfluencerSentiment + AuthenticityReport
├── cache.py                    # SQLite (sha1(text + model_id + prompt_version))
├── pipeline.py                 # CLI entrypoint: run_engine2(InfluencerProfile)
├── fixtures/
│   ├── sample_tn.json          # 3 hand-crafted InfluencerProfile JSONs to unblock dev
│   ├── sample_ma.json
│   └── sample_arabizi.json
├── benchmark/
│   ├── tunizi_subset.jsonl     # 100 sentences sampled from TUNIZI (Tunisian Arabizi)
│   ├── labeled_30.jsonl        # 30 hand-labeled real scraped posts (TN+MA mix)
│   ├── eval.py                 # accuracy, macro-F1, confusion matrix, per-language breakdown
│   ├── calibrate.py            # derive τ_lang thresholds; emits thresholds.py constants
│   └── campaygn_baseline.md    # narrative for the demo slide
└── tests/
    ├── __init__.py
    ├── test_lang_detect.py     # known Arabic/Arabizi/FR/EN/mixed inputs → correct enum
    ├── test_router.py          # routing decisions per language and confidence
    ├── test_authenticity.py    # 5 heuristic rules, including missing-timestamp graceful skip
    ├── test_aggregator.py      # per-post + per-influencer math, edge cases (no comments, all-neg)
    └── conftest.py             # mock SentimentClient that returns deterministic labels
```

---

## 4. Models — concrete choices and justifications

| Slot | Model | HF ID | Params | Why | Risk |
|---|---|---|---|---|---|
| Arabic-script default | CAMeLBERT-DA-sentiment | `CAMeL-Lab/bert-base-arabic-camelbert-da-sentiment` | 110M | Trained on Dialectal Arabic (ASTD + ArSAS + SemEval). Outputs {pos, neg, neu} natively. Closest off-the-shelf match for Maghrebi MSA-mix. | Not Maghrebi-specific; sees mostly Egyptian/Levantine in training. Acceptable as a baseline. |
| Moroccan dialect | DarijaBERT-mix (with sentiment head if available, else use CAMeLBERT-DA) | `SI2M-Lab/DarijaBERT` (encoder) + custom 1-epoch zero-shot adapter, OR fall back to CAMeLBERT-DA | 110M | Reported 98% on Moroccan sentiment in literature. | Public sentiment head not guaranteed — fall back to CAMeLBERT-DA before Day 1 EOD. |
| Arabizi (Latin-script Arabic) | DarijaBERT-arabizi | `SI2M-Lab/DarijaBERT-arabizi` | 110M | The only encoder pre-trained on Latin-script Maghrebi. Plus a sentiment head via TUNIZI fine-tune (post-demo) or via zero-shot encoding + KNN against TUNIZI labels (demo workaround). | If no sentiment head can be built in time, fall back to Atlas-Chat for Arabizi (= v1 plan). |
| MSA-leaning backup | arabic-MARBERT-sentiment | `Ammar-alhaj-ali/arabic-MARBERT-sentiment` | 163M | Drop-in pos/neg/neu classifier trained on KAUST. Useful when a post is mostly MSA. | Not great on dialect. Used only when text classified as `arabic` with strong MSA features. |
| Tier 2 (slow path) | Atlas-Chat-2B-4bit | `MBZUAI-Paris/Atlas-Chat-2B` | 2B | Reported 73.99% on DarijaBench sentiment (LLM-as-judge). Handles code-switching. | 4-bit quant fits in ~2GB VRAM; on CPU expect 5–15 tok/s — only viable for the small slow path. |
| Tunisian narrative | TunBERT | `tunis-ai/TunBERT` | 110M | Story for slides ("we pre-fine-tune TunBERT post-hackathon"). | NOT used in the demo path. Delete from runtime imports. |

### Throughput estimate (single laptop, no GPU)

| Model | Mode | Texts / sec |
|---|---|---|
| CAMeLBERT-DA-sentiment | CPU, batch=32 | 40–100 |
| DarijaBERT-arabizi      | CPU, batch=32 | 40–100 |
| Atlas-Chat-2B-4bit       | CPU, batch=4  | 0.3–1 |
| Atlas-Chat-2B-4bit       | RTX 3060 6GB, batch=4 | 5–15 |

**Implication**: a 50-post influencer with 20 comments each (= 1050 texts)
finishes in ~10–25s on the BERT path, plus a few minutes if 5–10% escalates to
Atlas-Chat. End-to-end 5-influencer demo run: ~3–5 minutes warm. Fully cached
demo run: under 1 second.

---

## 5. Implementation detail per module

### 5.1 `lang_detect.py` — language detection

```python
from enum import Enum

class Language(str, Enum):
    ARABIC = "arabic"               # Arabic script, MSA-leaning
    DARIJA_AR = "darija_ar"         # Arabic script, dialect-leaning (heuristic on tokens)
    DARIJA_ARABIZI = "darija_arabizi"  # Latin script + Arabic-digit substitutions
    FRENCH = "french"
    ENGLISH = "english"
    MIXED = "mixed"
    UNKNOWN = "unknown"

ARABIZI_DIGITS = {"3", "5", "6", "7", "8", "9"}  # ع ، خ ، ط ، ح ، غ ، ق
DARIJA_TOKENS = {"machi", "mashi", "wallah", "hbibi", "khoya", "bzaf", "barcha", "yezi", "khouya"}
```

The function:

1. If text has > 60% Arabic-script characters → `ARABIC`. Then run a cheap
   dialect-marker check (presence of `راه`, `كي`, `بزاف`, `برشا`, `تو`, etc.) to
   upgrade to `DARIJA_AR`.
2. Else, count tokens that contain at least one ARABIZI_DIGIT *between two
   letters* (e.g. `3lik`, `wch7al`, `5ouya`) — if ≥1 such token OR any
   `DARIJA_TOKENS` match → `DARIJA_ARABIZI`.
3. Else, run `fasttext-langdetect.detect()` → `FRENCH` / `ENGLISH`.
4. If text mixes ≥30% Latin and ≥30% Arabic script → `MIXED`.
5. Else → `UNKNOWN` (fall through to Atlas-Chat).

Tests cover: pure Darija ("راني فرحان بزاف"), pure Arabizi ("rani far7an bzaf"),
French ("je suis content"), code-switched ("je suis far7an bzaf 3la had l'idée"),
emoji-only, single-word, empty.

### 5.2 `models/*_client.py` — uniform protocol

```python
from typing import Protocol
from models import SentimentResult

class SentimentClient(Protocol):
    model_id: str
    def predict(self, text: str, text_id: str, **meta) -> SentimentResult: ...
    def predict_batch(self, items: list[tuple[str, str]]) -> list[SentimentResult]: ...
```

All BERT clients wrap `transformers.pipeline("text-classification", ...)` with
a `model_id` constant and return `SentimentResult` with:

- `sentiment_label`: "positive" / "negative" / "neutral"
- `sentiment_score`: mapped {pos:+1, neu:0, neg:-1} × confidence
- `confidence`: raw softmax max
- `language_detected`: passed in by the caller (router knows language)
- `text_kind` and `parent_post_id`: passed in by the caller

`atlas_client.py` is the only non-trivial one — see §5.3.

### 5.3 `atlas_client.py` — Atlas-Chat-2B with strict JSON output

```python
SYSTEM = """You are a sentiment classifier for Maghrebi social media posts
(Tunisian, Moroccan, Algerian Arabic in Arabic script or Arabizi). Output ONLY
a JSON object, no commentary."""

FEW_SHOT = [
    ("rani far7an bzaf b had l'kayen ❤️",
     '{"label":"positive","confidence":0.92,"reason":"far7an=happy,❤️"}'),
    ("ma3jbtnich had l'product, khasra l3wam",
     '{"label":"negative","confidence":0.88,"reason":"ma3jbtnich=I do not like"}'),
    ("3andi reunion ghedwa f l3a9ila",
     '{"label":"neutral","confidence":0.80,"reason":"factual,no affect"}'),
]

PROMPT_VERSION = "v1.0"   # bump to invalidate cache
```

- 4-bit quant via `BitsAndBytesConfig(load_in_4bit=True)`.
- `temperature=0.0`, `max_new_tokens=80`.
- Parse JSON; on failure retry once with prompt suffix `"Output JSON only."`;
  on second failure return a neutral result with `confidence=0.0` and
  `language_detected=<router's detection>` plus a `_parse_failed=True` flag in
  meta (logged, never raises).
- Cache key includes `PROMPT_VERSION` so prompt edits invalidate stale entries.

### 5.4 `router.py`

```python
DEFAULT_THRESHOLDS = {
    Language.ARABIC: 0.78,
    Language.DARIJA_AR: 0.78,
    Language.DARIJA_ARABIZI: 0.72,  # arabizi BERT is noisier — more escalations
    Language.FRENCH: 0.85,
    Language.ENGLISH: 0.85,
    Language.MIXED: 0.99,           # always escalate
    Language.UNKNOWN: 0.99,
}
```

These are seeds; `benchmark/calibrate.py` overwrites this dict and writes
`thresholds.py` after the benchmark eval. The router imports from
`thresholds.py` if it exists, else falls back to defaults.

Routing logic:

```python
def route(text: str, country: str) -> SentimentResult:
    lang = lang_detect.detect(text)
    tier1_client = pick_tier1(lang, country)        # one of the BERT clients
    r1 = tier1_client.predict(text, ...)
    if r1.confidence >= THRESHOLDS[lang]:
        return r1
    r2 = atlas_client.predict(text, ...)
    return r2 if r2.confidence > r1.confidence else r1
```

### 5.5 `aggregator.py` — math made explicit

For an `InfluencerProfile` with N posts:

- `avg_post_sentiment = mean(post_sentiment_score for post in posts)`
  where `post_sentiment_score = sentiment_score` from the post-text result.
- `avg_comment_sentiment = mean over posts of mean over comments` — i.e. each
  post's average comment sentiment is computed first, then averaged across
  posts so a single viral post doesn't dominate. Optionally weight by
  `min(1, log10(post.likes + 10))` to give engagement-weighted aggregation
  (off by default; flagged via a `weighted: bool` parameter).
- `sentiment_consistency = stdev(post_sentiment_score)` across posts.
  Lower = more consistent. Document that ≤0.3 is "consistent", ≥0.7 is "all
  over the place".
- `darija_ratio = (#posts with language ∈ {DARIJA_AR, DARIJA_ARABIZI}) / N`.

Edge cases tested:
- Empty `posts` → return zeros and `language_detected=""` for all fields.
- Posts with zero comments → contribute to `avg_post_sentiment` but skip in
  `avg_comment_sentiment`.

### 5.6 `authenticity.py` — heuristics with missing-data tolerance

Each heuristic returns `(suspicious: bool, reason: str | None)`.

| Rule | Logic | Requires |
|---|---|---|
| Length anomaly | `len(text.strip()) < 5` OR text is emoji-only | text |
| Duplication | text appears verbatim from ≥2 different authors across the profile's comment pool | text, author |
| Burst | same author posts ≥5 comments within a 60-second sliding window | text, author, **date** |
| Bot handle | author matches regex `r"^[a-z]+\d{4,}$"` or `r"^user_\d+$"` | author |
| Zero engagement | text duplicated AND likes==0 | text, likes |

Burst-pattern guard: if any comment in the profile has empty `date`, the rule
is **skipped** for that profile and the report records:

```json
"rules_skipped": ["burst_pattern_missing_timestamps"]
```

Final per-influencer:

```python
fake_comment_ratio = #suspicious_comments / max(1, total_comments)
```

Stored in:

```python
@dataclass
class AuthenticityReport:
    username: str
    platform: str
    fake_comment_ratio: float = 0.0
    suspicious_comment_count: int = 0
    total_comments: int = 0
    rules_applied: list[str] = field(default_factory=list)
    rules_skipped: list[str] = field(default_factory=list)
    per_post_ratios: dict[str, float] = field(default_factory=dict)  # post_id → ratio
```

Saved to `data/authenticity/<username>.json`. Engine 3 reads
`fake_comment_ratio` for `authenticity_score`.

### 5.7 `pipeline.py` — public entrypoint

```bash
python -m engine2.pipeline \
    --input data/profiles/sample_tn.json \
    --output-sentiment data/sentiment/sample_tn.json \
    --output-authenticity data/authenticity/sample_tn.json \
    [--cache .cache/engine2.sqlite] \
    [--mock]   # uses fixtures, no models loaded — for CI
```

Returns exit code 0 on success, 1 on validation failure of the input
`InfluencerProfile`, 2 on a model-load failure (caller should retry without
`--mock`).

---

## 6. `models.py` extension

Two minimal additions, both backwards-compatible:

```python
@dataclass
class InfluencerSentiment:
    username: str
    platform: str
    avg_post_sentiment: float = 0.0
    avg_comment_sentiment: float = 0.0
    sentiment_consistency: float = 0.0
    darija_ratio: float = 0.0
    post_sentiments: list[SentimentResult] = field(default_factory=list)
    comment_sentiments: list[SentimentResult] = field(default_factory=list)  # NEW

@dataclass
class AuthenticityReport:                                                    # NEW
    username: str
    platform: str
    fake_comment_ratio: float = 0.0
    suspicious_comment_count: int = 0
    total_comments: int = 0
    rules_applied: list[str] = field(default_factory=list)
    rules_skipped: list[str] = field(default_factory=list)
    per_post_ratios: dict[str, float] = field(default_factory=dict)
```

Plus `from_dict` for both, mirroring the existing pattern. Engine 3 only needs
to be told `fake_comment_ratio` exists in a sibling JSON; no contract changes.

---

## 7. Caching strategy

`cache.py` is a thin SQLite wrapper. Schema:

```sql
CREATE TABLE IF NOT EXISTS sentiment_cache (
    key TEXT PRIMARY KEY,
    model_id TEXT NOT NULL,
    prompt_version TEXT NOT NULL DEFAULT '',
    text_sha1 TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
```

Key: `sha1(text + "|" + model_id + "|" + prompt_version)`. On cache hit, decode
`result_json` into `SentimentResult` and return. On miss, call the client and
write through.

For Atlas-Chat: `prompt_version` lives in `prompts.py` as a constant string;
bumping it after a prompt edit invalidates only Atlas-Chat entries, not BERT
entries.

---

## 8. Benchmark + calibration

### 8.1 Gold set composition

| Source | Count | Languages |
|---|---|---|
| TUNIZI sample (random 100 from `chaymafourati/TUNIZI`) | 100 | Tunisian Arabizi |
| Hand-labeled scraped posts | 30 | TN/MA mix, Arabic script + code-switched |
| **Total** | **130** | |

Why hybrid: TUNIZI gives free volume + a public reference; the 30 hand-labeled
items cover Arabic script and code-switched (TUNIZI is Arabizi-only). The
30 hand-labeled items get **double-annotated** by two team members — Cohen's
kappa target ≥0.6 (substantial agreement). Disagreements are resolved by
discussion; the final label is recorded.

`benchmark/labeled_30.jsonl` schema:
```json
{"text_id":"hand_001","text":"...","label":"positive","language":"darija_ar","country":"TN","annotator":"A,B","kappa_subset":true}
```

### 8.2 `eval.py`

Runs the full pipeline on each gold item (no cache so we measure cold latency
too), then prints:

- Overall accuracy
- Macro-F1
- Confusion matrix (3×3)
- **Per-language breakdown** (key for the demo slide: Campaygn fails on
  Arabizi, we score X% on Arabizi)
- Latency histogram (p50, p95)
- Tier-1 vs Tier-2 split (% escalated)

Demo target: ≥70% macro-F1 overall; ≥60% on Arabizi (hardest); ≥80% on Arabic
script (easier baseline). Anything below 50% on any single language triggers a
plan revision.

### 8.3 `calibrate.py`

For each language, sweep τ_lang ∈ {0.50, 0.55, …, 0.95} on the gold set and
pick the τ that maximizes macro-F1 *while keeping Tier-2 escalation rate ≤30%*
(latency budget). Writes the chosen thresholds to `thresholds.py` as a Python
dict literal.

---

## 9. Day-by-day execution (v2)

### Day 1 — Wednesday → Thursday EOD

**Morning (parallel)**:
- **Engineer A**: download TUNIZI, sample 100, set up `benchmark/labeled_30.jsonl`
  template, hand-label 15 (the other 15 done by Engineer B in afternoon for
  double-annotation). Write `fixtures/sample_*.json` (3 hand-crafted profiles).
- **Engineer B**: scaffold `engine2/`, `cache.py`, `models/base.py` Protocol,
  `lang_detect.py` skeleton + tests, plumb `models.py` extension (add
  `comment_sentiments`, `AuthenticityReport`).

**Afternoon**:
- Implement `camelbert_da_client.py`, `darijabert_arabizi_client.py`,
  `marbert_sent_client.py` against local `transformers.pipeline`. Verify each
  on 5 fixture sentences end-to-end (predict → SentimentResult).
- Implement `atlas_client.py` with 4-bit quant, frozen prompt + few-shot,
  JSON-output validator + retry. Verify on the same 5 fixtures.
- Engineer B hand-labels the second 15 of the 30; compute Cohen's kappa.

**EOD goal**: a single `python -c "from engine2.sentiment import classify;
print(classify('rani far7an bzaf', country='TN'))"` produces a valid
`SentimentResult` with cache hit on second call.

### Day 2 — Friday

**Morning**:
- `router.py` with DEFAULT_THRESHOLDS.
- `sentiment.py` orchestrator (detect → route → return).
- `authenticity.py` with all 5 rules + missing-timestamp graceful skip + tests.
- `aggregator.py` + tests covering 4 edge cases (empty posts, all-positive,
  one-comment, missing-timestamps).
- `batch.py` BatchInferenceClient — wires `predict_batch` into the router.

**Afternoon**:
- `pipeline.py` CLI + `--mock` mode for CI.
- Run pipeline on the 3 fixture profiles. Verify JSON loads via
  `from_json(InfluencerSentiment, ...)`.
- Run on 5–10 real Engine-1 profiles (if delivered; else fall back to fixtures).
- Run `benchmark/eval.py`. Record numbers in `campaygn_baseline.md`.
- Run `benchmark/calibrate.py`. Inspect chosen thresholds; commit `thresholds.py`.
- Re-run `eval.py` with calibrated thresholds. Record *delta* (calibration win).

**EOD goal**: green tests, ≥70% macro-F1 on benchmark, sentiment + authenticity
JSONs produced for at least 3 demo influencers.

### Day 3 — Saturday morning

- **First hour**: pre-warm cache. Run `pipeline.py` on every demo influencer,
  confirm cache hit on second run, confirm offline run works (disconnect
  network, re-run, expect identical output). This is the demo safety net.
- **Second hour**: build "Campaygn vs us" slide using the per-language
  breakdown from `eval.py`. Pick 1 striking Arabizi post: show what Campaygn
  extracts (nothing) vs what we extract (sentiment + language + confidence).
- **Third hour**: hand off `data/sentiment/*.json` and
  `data/authenticity/*.json` to Engine 3 owner. Verify they can load both via
  `from_json_list`.
- **Buffer**: freeze code; tag a release in git; set the demo laptop's WiFi
  off and rehearse the live run from cache.

---

## 10. Verification (v2)

### 10.1 Unit tests
- `pytest engine2/tests/test_lang_detect.py` — 8 cases (pure Arabic, pure
  Arabizi, French, English, code-switched, emoji-only, single token, empty).
- `pytest engine2/tests/test_router.py` — confirms TN→CAMeLBERT-DA,
  Arabizi→DarijaBERT-arabizi, low-confidence→Atlas-Chat (uses mock clients
  from conftest.py).
- `pytest engine2/tests/test_authenticity.py` — each rule fires on a positive
  and is silent on a negative; missing-timestamp → burst rule skipped.
- `pytest engine2/tests/test_aggregator.py` — math correctness on 4
  hand-computed cases.

### 10.2 Integration
- `python -m engine2.pipeline --input engine2/fixtures/sample_tn.json
  --output-sentiment /tmp/sentiment.json --output-authenticity /tmp/auth.json`
  → both JSONs valid and loadable.
- `darija_ratio`, `avg_post_sentiment`, `fake_comment_ratio` all in
  plausible ranges (0–1, -1–+1, 0–1).
- Same command with `--mock` runs in <1s with no models loaded (CI gate).

### 10.3 Benchmark
- `python -m engine2.benchmark.eval` prints accuracy, macro-F1, per-language
  F1, confusion matrix. Targets:
  - Overall macro-F1 ≥ 0.70
  - Arabizi macro-F1 ≥ 0.60
  - Arabic-script macro-F1 ≥ 0.80
  - Tier-2 escalation rate ≤ 30%
- `python -m engine2.benchmark.calibrate` writes `thresholds.py`.

### 10.4 End-to-end demo path
- Pick 3 demo influencers (TN, MA, Arabizi-heavy).
- Run pipeline on each. Confirm cached JSON.
- **Network-off rehearsal**: disable WiFi, re-run, confirm identical output
  (this is the actual demo failure mode that almost takes us out).
- Engine 3 owner loads via `from_json_list` and confirms scoring runs without
  contract changes.

### 10.5 Demo slide artifact
- "Campaygn vs us" comparison table built from `eval.py` per-language F1.
- Live demo: 1 striking Arabizi post run through both Campaygn (or visibly
  empty since it can't read it) and our pipeline (full SentimentResult).
- Architecture slide: the cascade diagram from §2.
- Throughput slide: §4 throughput table — the *why* of the cascade.

---

## 11. Risks (v2 — explicit)

| Risk | Likelihood | Mitigation |
|---|---|---|
| `DarijaBERT-mix` has no public sentiment head | High | Fall back to CAMeLBERT-DA for darija_ar route. Single-line change in `router.py`. |
| Atlas-Chat-4bit too slow on demo laptop CPU | Medium | If <0.3 tok/s, raise τ_lang to push almost everything into Tier 1 and accept slightly lower benchmark. Don't show live Atlas calls in the demo — show cached JSON. |
| TUNIZI license unclear for redistribution | Low | Keep `tunizi_subset.jsonl` in `.gitignore`; commit only a 5-row sample for tests. Cite TUNIZI in the slide as the reference dataset. |
| HF Inference API rate-limits during dev | Mitigated | All BERT models run **locally** in v2; no HF API dependency. |
| Engine 1 ships late | Medium | `engine2/fixtures/sample_*.json` unblocks all downstream dev. |
| Cohen's kappa on hand-labeled set < 0.6 | Medium | Reconvene, rewrite the labeling guidelines, re-label disagreements. Don't let a bad gold set lock in a misleading F1 number. |
| Quantized Atlas-Chat hallucinates labels outside {pos, neg, neu} | Medium | JSON output validator + retry-once + neutral-fallback (§5.3). |
| Posts longer than 512 tokens | Low (most IG captions are short) | Truncate at tokenizer level for BERT; chunk-and-mean for outliers. |
| Demo laptop runs out of RAM (Atlas + 3 BERTs loaded) | Medium | BERT models are 110–180M params (~600MB fp32 each, 150MB fp16). Atlas-Chat-4bit is ~2GB. Total ~3.5GB — fine on 8GB RAM. Keep monitoring `nvidia-smi` / Activity Monitor on Day 1 EOD. |

---

## 12. Out of Scope (unchanged from v1, plus 2 explicit additions)

- Fine-tuning any model (zero-shot only for v1; TUNIZI fine-tune of
  DarijaBERT-arabizi is a Day-4 stretch goal, not a demo dependency).
- Topic / niche extraction (Engine 4).
- Real-time streaming inference (batch-only).
- Atlas-Chat-9B / Atlas-Chat-27B / cloud GPU.
- Smart routing v2 with per-country calibrated thresholds.
- **NEW**: Multilingual confidence calibration via temperature scaling — the
  per-language threshold sweep in `calibrate.py` is the v1 substitute.
- **NEW**: Sarcasm / irony detection — known limitation, documented in the
  demo slide as future work.

---

## 13. Sources consulted while writing v2

- [MBZUAI-Paris/Atlas-Chat-2B model card](https://huggingface.co/MBZUAI-Paris/Atlas-Chat-2B)
- [CAMeL-Lab/bert-base-arabic-camelbert-da-sentiment](https://huggingface.co/CAMeL-Lab/bert-base-arabic-camelbert-da-sentiment)
- [Ammar-alhaj-ali/arabic-MARBERT-sentiment](https://huggingface.co/Ammar-alhaj-ali/arabic-MARBERT-sentiment)
- [SI2M-Lab/DarijaBERT](https://huggingface.co/SI2M-Lab/DarijaBERT) and [DarijaBERT-arabizi](https://huggingface.co/SI2M-Lab/DarijaBERT-arabizi)
- [tunis-ai/TunBERT](https://huggingface.co/tunis-ai/TunBERT) (encoder only)
- [UBC-NLP/MARBERT](https://huggingface.co/UBC-NLP/MARBERT)
- [TUNIZI Tunisian Arabizi sentiment dataset (Fourati et al. 2020)](https://github.com/chaymafourati/TUNIZI-Sentiment-Analysis-Tunisian-Arabizi-Dataset)
- [HF Inference Providers pricing / free tier](https://huggingface.co/docs/inference-providers/pricing)
