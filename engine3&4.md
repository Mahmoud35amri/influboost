# Engine 3 + Engine 4 — Build Report

> **Status:** Sprints 1, 2, 4 of the original strategic plan are shipped.
> Sprint 3 (Engine 2 sentiment integration) is wired in but disabled —
> activates automatically when teammate's Engine 2 ships.

---

## What was built

**13 files, ~1,365 lines of code, 2 working CLIs.** Both engines ship as
Python packages with clean entry points (`python -m engine3.cli`,
`python -m engine4.cli`).

### Engine 3 — Influencer Scoring (`engine3/`)

| File | Lines | What it does |
|---|---|---|
| `weights.py` | 109 | 4 `CulturalWeightProfile`s: `tunisia_default`, `tunisia_ramadan`, `morocco_default`, `all_default`. Cultural weight bumped to 0.20 (vs base model's 0.10) — that's our moat. Includes `redistribute_when_no_sentiment()` that gracefully redistributes Engine 2's weight when sentiment isn't ready. |
| `components.py` | 179 | 6 component scorers (0–100): `engagement` (tier-relative, not absolute), `authenticity` (fake_followers + optional fake_comments), `cultural_relevance` (audience-country + Darija/Arabic post ratio), `growth` (mapped from ±15% proxy), `consistency` (niche stability + cadence variance + hashtag re-use), `sentiment` (returns `None` when Engine 2 absent). |
| `verdicts.py` | 88 | Maps numeric scores → plain-language labels + text + traffic-light band. **Per the visibility model in `theme3.md`, raw numbers never leak to the influencer view.** Plus `weakest_component()` for the hub UI's "improve this first" surface. |
| `scorer.py` | 105 | Orchestrator. `score_one(profile, sentiment=None, auth=None, weight_profile_name='tunisia_default')` returns `{score, verdicts, weakest_component, weight_profile_used, sentiment_available}`. |
| `cli.py` | 144 | `score-one`, `score-all`, `profiles` commands. Score-all auto-detects influencer JSON files, skips brand files, prints a summary with sanity check (warns on score inflation if avg > 75). |

### Engine 4 — Brand → Influencer Matching (`engine4/`)

| File | Lines | What it does |
|---|---|---|
| `vectors.py` | 131 | Builds 5 labeled feature-vector slices per entity (industry one-hot, country one-hot, audience_age dist, audience_gender dist, audience_country dist). For brands, `target_country` becomes a soft 0.7/0.3 distribution instead of brittle one-hot. Cosine helper included. |
| `filters.py` | 58 | Stage A: hard filters. `hidden_by_admin` (reads `engine 1/output/admin_state.json` per `hub.md` spec), `below_min_score` (default 30), `country_mismatch` (with soft override: passes if ≥30% of audience is in target country). |
| `ranker.py` | 105 | Stage B: weighted cosine. 5 dimension weights + 0.15 lifted from `InfluencerScore.overall_score`. Tiny engagement-rate noise breaks identical-vector ties. Returns `match_score`, `cultural_fit`, `niche_fit`, `risk_score` (with mega/macro tier penalty), `predicted_roi` (kept directional via `roi_tier()` → "Low/Medium/High" so we don't fake-precise the UI). |
| `explainer.py` | 100 | Rule-based 1–2 sentence template. 5 strength bands, country/tier/niche phrase tables, signal callouts (engagement, audience alignment, risk flags). No LLM — deterministic, free, fast. |
| `matcher.py` | 119 | Stage C: orchestrator. Filters → score → explain → sort → diversify (hook in place; near-no-op with our 2-creator dataset, but logic ready). Returns `{results, total_evaluated, total_passed_filters, rejected}` — the rejection log is gold for admin debugging. |
| `cli.py` | 174 | `match` (single brand), `match-all` (every brand). Auto-loads profiles from `engine 1/output/`, scores from `engine3/output/`. |

---

## End-to-end run results

```
$ python -m engine3.cli score-all
@haninerahal:    overall=48.2  tier=micro  weakest=engagement
@saadlamjarred1: overall=58.9  tier=mega   weakest=engagement

$ python -m engine4.cli match --brand eshop --multi-country
=== Top 2 matches for Eshop Ooredoo ===
1. @haninerahal:    match=64.2  cultural=99.5  niche=0.0   risk=62.8  ROI=Medium
   Moderate fit: Tunisian micro-influencer in fashion — strong cultural fit
   for the TN market. Signals: audience aligned with TN target, low engagement
   for tier (1.47%), ⚠ elevated authenticity risk.
2. @saadlamjarred1: match=34.5  cultural=10.0  niche=0.0   risk=49.3  ROI=Low
   Poor fit: Moroccan celebrity-tier creator in music.
   Signals: moderate engagement (0.47%).
```

The numbers tell a coherent story:

- **Hanine wins** Ooredoo despite niche mismatch (fashion vs telecom) —
  because Tunisian + TN audience nails cultural fit. That's the moat
  showing up in the math.
- **Saad loses** Ooredoo even though he's a megastar — wrong country,
  wrong audience-country. Filter system + cosine both penalise him
  correctly.
- **ISHRI cold start** (no target country/age/gender) returns weak fits
  for both, ROI=Low — the system honestly tells us we have too little
  brand data, doesn't fake confidence.
- **Risk flags work**: Hanine's 0.628 fake-follower ratio surfaces as
  "elevated authenticity risk" in the explanation. Saad's mega tier
  triggers the 10% risk uplift.

---

## Strategic decisions committed (vs original plan)

1. **Skipped Engine 2 integration.** Sentiment scorer returns `None`;
   weight profile redistributes pro-rata. When teammate ships, drop in
   `InfluencerSentiment` + `AuthenticityReport` and it lights up — zero
   refactor needed.

2. **Verdicts ship today, not S4 deferred.** The `theme3.md` visibility
   model is core to the pitch — built it now so the hub UI can plug in
   immediately if you go that direction.

3. **`predicted_roi` exposed as both number AND tier.** Number for admin
   debug; `roi_tier` ("Low/Medium/High") is the UI-safe label. Don't
   fake-precise this.

4. **Diversification is a hook, not a feature.** With 2 creators it's a
   no-op. Logic is in `matcher._diversify()` — ready for when Engine 1
   batch-collects more profiles.

5. **`admin_state.json` integration in from day 1.** Engine 4's
   `filters.load_admin_state()` reads it if it exists. The hub admin
   panel can write to that file and Engine 4 honors it next run. No
   backend coupling.

6. **CLI-first, library-second.** Both engines work as
   `python -m engineN.cli ...` *and* as Python imports
   (`from engine3 import score_one`). Frontend can shell out, OR
   Python-import the score function directly.

---

## CLI reference

### Engine 3

```bash
# Score every influencer in engine 1/output/ using default Tunisia weights
python -m engine3.cli score-all

# Score using Ramadan weight profile
python -m engine3.cli score-all --profile tunisia_ramadan

# Score one influencer with a specific target country
python -m engine3.cli score-one --username saadlamjarred1 --target-country MA

# List available cultural weight profiles
python -m engine3.cli profiles
```

### Engine 4

```bash
# Match all brands against all scored influencers
python -m engine4.cli match-all --top 5

# Match a single brand (e.g. brand_eshop.json → --brand eshop)
python -m engine4.cli match --brand eshop --top 10

# Allow multi-country matches (creator in MA, brand targets TN)
python -m engine4.cli match --brand eshop --multi-country

# Tighten the score floor
python -m engine4.cli match --brand eshop --min-score 50
```

---

## What still needs to happen

| Gap | When | Why |
|---|---|---|
| Engine 2 integration | When teammate ships | Drop `sentiment=...` into `score_one()`. ~5 min of code. |
| More influencers in dataset | Before demo | With 2 creators the rankings look thin. Cache means re-running on 5–10 NA handles is cheap. |
| Frontend | If pursuing hub pivot | All scoring + matching + verdicts are JSON-serializable; frontend just reads `engine3/output/` and `engine4/output/`. |
| Real Engine 2 sentiment integration tests | Post-Engine 2 | Add a fixture-based test once `InfluencerSentiment` JSON exists. |

---

## Files created

```
engine3/
  __init__.py
  weights.py
  components.py
  verdicts.py
  scorer.py
  cli.py
  output/
    haninerahal_score.json     (generated)
    saadlamjarred1_score.json  (generated)

engine4/
  __init__.py
  vectors.py
  filters.py
  ranker.py
  explainer.py
  matcher.py
  cli.py
  output/
    match_eshop_top5.json   (generated)
    match_ishri_top5.json   (generated)
```

No existing files modified. Engine 3 + 4 are pure additions — Engine 1's
outputs are the contract, Engine 2's outputs are optional inputs.

---

## Architecture diagram

```
┌──────────────┐   InfluencerProfile  ┌──────────────┐
│   Engine 1   │ ──────────────────► │   Engine 3   │
│ (Collection) │                      │  (Scoring)   │
└──────────────┘                      └──────┬───────┘
                                              │ InfluencerScore + verdicts
┌──────────────┐  InfluencerSentiment        │
│   Engine 2   │ ────────┐                    │
│   (NLP)      │         │ (optional)         │
└──────────────┘         │                    │
                          ▼                    ▼
                   ┌──────────────┐     ┌──────────────┐
                   │  Engine 3    │ ──► │   Engine 4   │
                   │  consumes    │     │  (Matching)  │
                   │  if present  │     └──────┬───────┘
                   └──────────────┘            │
                                                ▼
                                         MatchResult[]
                                         (top-N per brand)
```

The contract is **JSON files on disk**, not in-memory imports. Each engine
can be developed, tested, and deployed independently.
