# Engine 2 — NLP & Sentiment Pipeline (3SG / Ykone Hackathon)

## Context

3SG/Ykone needs a North-African layer on top of Campaygn (which can't read Darija, Arabizi, or Maghrebi code-switching). Engine 2 is the NLP spine: it consumes raw posts and comments from Engine 1 and produces sentiment, language, and authenticity signals that Engine 3 (scoring) and Engine 4 (matching) consume.

**The production constraint that shapes everything:** at real scale, influencer data is large and Atlas-Chat (LLM) is ~50–200× slower and ~1000× more expensive than BERT-class encoders. A single-model design (Atlas-Chat on every post) is infeasible. So Engine 2 is built as a **two-tier cascade**: fast BERT handles the bulk, Atlas-Chat is reserved for hard cases (Arabizi, code-switching, low BERT confidence).

The demo on Saturday must show: working sentiment on real Maghrebi posts, the cascade architecture as a slide, a measured accuracy number on a hand-labeled benchmark, and `InfluencerSentiment` JSON ready for Engine 3.

---

## Architecture — Two-Tier Cascade

```
Post / Comment text
        │
        ▼
[1] Language detector  ──►  fasttext-langdetect + script heuristic
        │                   output: {arabic, darija, arabizi, french, english, mixed}
        ▼
[2] Router  ───────────────  language-aware + confidence-based
        │
        ├─ Arabic-script + country=TN  ──►  TunBERT       ┐
        ├─ Arabic-script + country=MA/DZ/LY ──► MARBERT   │  Tier 1 (fast)
        ├─ Pure FR / EN clean          ──►  TunBERT/MARBERT (still BERT) ┘
        │
        │   if Tier-1 confidence ≥ 0.85 → return result
        │   else escalate ▼
        │
        ├─ Arabizi / mixed / code-switched ──►  Atlas-Chat-2B (Tier 2, slow path)
        ▼
[3] Sentiment result  ──►  SentimentResult (score, label, confidence, language)
        │
        ▼
[4] Aggregator  ──────────  per-post (avg comment sentiment) + per-influencer
        │                   (avg post sentiment, std dev, darija ratio)
        ▼
[5] Authenticity heuristics  ──►  spam/fake comment ratio per post & per influencer
        │
        ▼
InfluencerSentiment JSON  ──►  written to disk for Engine 3 / Engine 4
```

---

## Decisions (locked)

| Topic | Decision |
|---|---|
| Scope | Full pipeline: sentiment + language + aggregation + authenticity heuristics |
| Model architecture | Two-tier cascade (BERT fast path → Atlas-Chat fallback) |
| Tier 1 | **TunBERT** for `country == "TN"`, **MARBERT** for MA/DZ/LY |
| Tier 2 | **Atlas-Chat-2B** running on local laptop (no GPU rental for demo) |
| Routing | Language-aware first (script + langdetect), then confidence threshold (0.85) escalates to Tier 2 |
| Authenticity | Heuristics only (no model) on `Comment` data |
| Benchmark | 100 hand-labeled posts (TN + MA mix, Arabic-script + Arabizi + code-switched) — day 1 priority |
| Handoff to Engine 3 | JSON files on disk via existing `to_json` / `from_json` helpers in `models.py` |

---

## File Layout

```
engine2/
├── __init__.py
├── lang_detect.py          # fasttext + Arabic-script heuristic; returns enum
├── router.py               # language + confidence routing logic
├── models/
│   ├── tunbert_client.py   # HF Inference API wrapper, sentiment head
│   ├── marbert_client.py   # HF Inference API wrapper, sentiment head
│   └── atlas_client.py     # local Atlas-Chat-2B via transformers, JSON-prompt sentiment
├── prompts.py              # frozen Atlas-Chat prompt templates (versioned constants)
├── sentiment.py            # orchestrates [1]→[2]→[3], returns SentimentResult
├── authenticity.py         # spam/fake comment heuristics on Comment data
├── aggregator.py           # post list → InfluencerSentiment + authenticity rollup
├── cache.py                # SQLite (or shelve) keyed by sha1(text + model_id)
├── pipeline.py             # public entrypoint: run_engine2(InfluencerProfile) → InfluencerSentiment
└── benchmark/
    ├── labeled_100.jsonl   # hand-labeled gold set
    ├── eval.py             # accuracy, F1, confusion matrix
    └── campaygn_baseline.md # narrative for the demo slide
```

---

## Files to Modify / Reuse

- **`models.py`** — already updated. Reuse `Post`, `Comment`, `InfluencerProfile`, `SentimentResult`, `InfluencerSentiment`. The new `text_kind` and `parent_post_id` fields on `SentimentResult` link comment sentiments back to their parent post.
- **`models.py:211-238`** — reuse `to_json`, `from_json`, `to_json_list`, `from_json_list` for engine handoff. No new serialization code.
- **`models.py:79-87`** — `InfluencerSentiment` already has `avg_post_sentiment`, `avg_comment_sentiment`, `sentiment_consistency`, `darija_ratio`. The aggregator fills these directly.
- **No changes** to Engine 1 or Engine 3 contracts. All Engine 2 work is additive in `engine2/`.

---

## Authenticity Heuristics (no ML)

Rules on `Comment` data, computed in `authenticity.py`, rolled up into a single `fake_comment_ratio` per influencer that Engine 3 can feed into `authenticity_score`:

1. **Length anomaly:** comment text length < 5 chars (or emoji-only) → suspicious.
2. **Duplication:** same comment text from different authors across multiple posts → bot signal.
3. **Burst pattern:** N+ comments from same author in < 60 seconds → spam.
4. **Author handle pattern:** username matches typical bot regex (digits-heavy, generic).
5. **No engagement on bot-like comments:** zero likes on duplicated text.

Output: per-post `suspicious_comment_ratio` (float 0–1), aggregated to per-influencer `fake_comment_ratio`. Stored in a small extension dict on `InfluencerSentiment` or in a sibling JSON file.

---

## Day-by-Day Execution

### Day 1 — Wednesday → Thursday EOD
- **Morning (parallel):**
  - Engineer A: hand-label 100 posts → `benchmark/labeled_100.jsonl`. Mix of TN/MA, Arabic-script/Arabizi/code-switched.
  - Engineer B: scaffold `engine2/` package, set up `cache.py`, plumb `models.py` imports.
- **Afternoon:**
  - Implement `lang_detect.py` (fasttext + script heuristic).
  - Implement `tunbert_client.py` and `marbert_client.py` against HF Inference API.
  - Implement `atlas_client.py` running Atlas-Chat-2B locally with a frozen prompt template in `prompts.py`.
- **EOD goal:** end-to-end single-post call works through all three models. Cache on disk.

### Day 2 — Friday
- Implement `router.py` (language-aware + confidence escalation).
- Implement `sentiment.py` orchestrator returning `SentimentResult`.
- Implement `authenticity.py` heuristics.
- Implement `aggregator.py` → `InfluencerSentiment` + `to_json` dump.
- Run on 5–10 real `InfluencerProfile` JSON files from Engine 1.
- Run `benchmark/eval.py` against `labeled_100.jsonl`. Record accuracy + F1.

### Day 3 — Saturday morning
- Freeze code. Cache all demo influencers' sentiment results to disk so demo is offline-safe.
- Build "Campaygn vs us" slide using benchmark numbers.
- Hand off `data/sentiment/*.json` to Engine 3 owner.

---

## Verification

1. **Unit-level:**
   - `pytest engine2/tests/test_lang_detect.py` — known Arabic, Arabizi, French, mixed inputs return correct enum.
   - `pytest engine2/tests/test_router.py` — TN profiles route to TunBERT, MA profiles to MARBERT, Arabizi escalates to Atlas-Chat, low-confidence BERT outputs escalate.
   - `pytest engine2/tests/test_authenticity.py` — duplicated/short/burst comments flagged correctly.

2. **Integration:**
   - `python -m engine2.pipeline --input data/profiles/sample_tn.json --output data/sentiment/sample_tn.json` produces a valid `InfluencerSentiment` JSON loadable by `from_json(InfluencerSentiment, ...)`.
   - Verify `darija_ratio`, `avg_post_sentiment`, and `fake_comment_ratio` are populated and within plausible ranges.

3. **Benchmark:**
   - `python -m engine2.benchmark.eval` prints accuracy, macro-F1, confusion matrix on the 100-post gold set. Target: ≥ 70% macro-F1 on mixed-language sentiment.

4. **End-to-end demo path:**
   - Pick 3 demo influencers (TN, MA, Arabizi-heavy).
   - Run `engine2.pipeline` on each. Confirm cached JSON.
   - Engine 3 owner loads via `from_json_list` and confirms scoring runs without contract changes.

5. **Demo slide artifact:**
   - "Campaygn vs us" comparison: same Arabizi-heavy Darija post, what Campaygn extracts (nothing) vs what our cascade extracts (sentiment, language, confidence). Numbers come from the benchmark.

---

## Out of Scope (explicit)

- Fine-tuning any model (zero-shot only for v1).
- Topic / niche extraction (handled by Engine 4 if needed).
- Real-time streaming inference (batch-only for the demo).
- Atlas-Chat-9B or any cloud GPU (kept on local laptop with 2B variant).
- Smart routing v2 (calibrated thresholds from real label distribution) — post-hackathon.
