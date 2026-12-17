# InfluBoost

Scoring and matching for creators in the Maghreb. Built in two days at **Out of the Brief 2026** (3SG · ENIT, 1–2 May 2026).

![InfluBoost landing page: three entry points for influencers, brands and admins](docs/landing.png)

## The problem

A small brand in Tunisia or Morocco picks influencers by follower count, because that is the only number it can see.
Follower counts say nothing about whether the audience is real, local, or ready to buy, and the comments that would
tell you are written in Darija, Arabizi (Arabic in Latin letters and digits, e.g. *9adech*), French and Modern
Standard Arabic, often in one sentence. Tools built for English or MSA read most of those comments as noise.

InfluBoost reads them. It collects a creator's posts and comments, understands the local registers, scores the creator
on what brands pay for, and ranks creators for a given brand with a plain-language reason for each match.

## Four engines, one verdict

Each engine reads the previous one's JSON output, so each can be run, tested and replaced on its own.
The shared data shapes (`InfluencerProfile`, `BrandProfile`, `InfluencerScore`, `MatchResult`, …) live in
[`models.py`](models.py).

| Engine | What it does | How |
|---|---|---|
| **1 · Collection** ([`engine 1/`](engine%201/)) | Builds a `BrandProfile` from a website URL, and an `InfluencerProfile` from a username: posts, comments, engagement, niche, country, fake-follower ratio, language per post | EnsembleData API for Instagram and TikTok, Playwright for brand websites |
| **2 · Language & intent** ([`engine2/`](engine2/)) | Reads every comment: language, sentiment, buying intent (funnel stage) and five authenticity checks | Tier 1 picks a model per register: MARBERT (MSA), CAMeLBERT-DA (Darija in Arabic script), DarijaBERT-arabizi (Arabizi). Low-confidence or code-switched comments escalate to **Atlas-Chat-2B** |
| **3 · Scoring** ([`engine3/`](engine3/)) | Scores each creator on seven components and turns the numbers into verdicts a creator can read | Weighted blend, Maghreb-tuned weights (below) |
| **4 · Matching** ([`engine4/`](engine4/)) | Ranks creators for a brand, with a risk breakdown, an ROI tier and an explanation per match | Brand and creator map to the same labelled vectors and are compared dimension by dimension (cosine) |

### The score

```
overall  =  0.20   × cultural_relevance      the Maghreb edge
         +  0.20   × conversion              what brands pay for
         +  0.165  × engagement
         +  0.135  × authenticity
         +  0.1125 × consistency
         +  0.1125 × sentiment               from Engine 2, when present
         +  0.075  × growth
```

When sentiment is missing, its weight is spread over the other six so the total stays 1.0. Conversion is itself a
blend of six signals; the largest is **comment intent**, read from a hand-editable vocabulary of buying phrases in
French, MSA, Darija, Arabizi and English ("combien", "بكاش", "9adech", "link please"). The full method, with the
reasoning behind every weight, is in [`scoring_methodology.md`](scoring_methodology.md).

## Three views

The Next.js app in [`frontend/`](frontend/) opens on a role picker:

- **Brand**: the brand profile detected from its website, ranked creator matches, the reason for each, and risk flags.
- **Influencer**: public metrics, a traffic-light verdict per score component, tips aimed at the weakest component,
  and the brands interested in them. Raw scores are never shown on this side, only what they mean.
- **Admin**: every profile, KPIs, filters by score, country and niche, and a switch to hide a profile from brands.

The role is kept in the browser for the demo; there are no accounts yet.

```mermaid
flowchart LR
  E1["Engine 1<br/>collection"] -->|profiles JSON| E2["Engine 2<br/>language & intent"]
  E2 -->|sentiment, intent| E3["Engine 3<br/>scoring"]
  E1 --> E3
  E3 -->|scores| E4["Engine 4<br/>matching"]
  E4 --> API["FastAPI<br/>backend/"]
  API --> WEB["Next.js<br/>frontend/"]
```

## Run it

Needs Python 3, Node 20+ (for Next.js 16), and an [EnsembleData](https://ensembledata.com) API token for collection.

```bash
pip install -r backend/requirements.txt
echo ENSEMBLEDATA_API_TOKEN=your-token > .env

# 1. Collect (rate-limited, so it is never re-run by the pipeline)
python "engine 1/collector.py" brand --url https://example-brand.tn --instagram examplebrand
python "engine 1/collector.py" influencer --username some_creator --platform instagram

# 2 + 3. Language analysis and scoring over everything collected
python run_pipeline.py --mock            # --mock skips the model downloads; drop it to run the real models

# Backend, then the app on http://localhost:3000
uvicorn backend.main:app --reload --port 8000
cd frontend && npm install && npm run dev
```

The real Engine 2 models need `torch` and `transformers` (and optionally `fasttext` for language detection). If the
backend runs in a Python environment without them, set `ENGINE2_PYTHON` to an interpreter that has them.
The frontend reads the API from `NEXT_PUBLIC_API_BASE` (default `http://localhost:8000`).

Engine 2 tests: `pytest engine2/tests`.

## Repository

```
engine 1/       collection: Instagram and TikTok collectors, brand auto-detection, quota and cache
engine2/        language detection, model router (Tier 1 → Atlas-Chat), sentiment, intent, authenticity, benchmark, tests
engine3/        seven score components, weights, verdicts, CLI
engine4/        vectors, matcher, ranker, filters, explanations, CLI
backend/        FastAPI wrapper around the four engines
frontend/       Next.js app: brand, influencer and admin views
models.py       shared dataclasses
run_pipeline.py Engine 1 output → Engine 2 → Engine 3
```

Design notes: [`engine 1/engine1.md`](engine%201/engine1.md) (collection), [`engine3&4.md`](engine3&4.md)
(scoring and matching), [`hub.md`](hub.md) (the two-sided hub idea), and the Engine 2 benchmark against an existing
tool on a 135-comment gold set of Arabizi and Tunisian/Moroccan comments in
[`engine2/benchmark/campaygn_baseline.md`](engine2/benchmark/campaygn_baseline.md).

## Limits

- Collected profiles, caches and model weights are not committed; run Engine 1 to get data.
- Weights are set by reasoning about the local market, not learned from campaign outcomes yet.
- The comment-intent vocabulary is a transparent keyword list; it trades recall for being auditable.
- No authentication: the demo switches roles in the browser.
