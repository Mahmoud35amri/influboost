# Influencer Scoring — Methodology

**Version 0.2** · Engine 3 · Maghreb-tuned scoring for brand-fit decisions.

---

## TL;DR

Every influencer in the system gets a score across 7 components. The two with the highest weight are **Cultural Relevance** (the Maghreb edge) and **Conversion** (what brands actually pay for) — tied at 0.20 each in our default Tunisian profile. Numbers never leak to influencer-side UI; they are translated to plain-language verdicts at every step.

```
overall  =  0.20 × cultural_relevance      ← the Maghreb moat
         +  0.20 × conversion              ← what brands pay for
         +  0.165 × engagement
         +  0.135 × authenticity
         +  0.1125 × consistency
         +  0.1125 × sentiment             ← Engine 2 (when present)
         +  0.075 × growth
```

When sentiment data is unavailable (Engine 2 still in development), its 0.1125 weight redistributes pro-rata across the remaining six. Totals always sum to 1.0.

---

## 1. Conversion — the metric brands pay for

Brands don't buy reach; they buy outcomes. The conversion component measures how likely an influencer's audience is to **act** — ask about a product, click a link, message for an order — not just react.

It is itself a weighted blend of **six sub-signals**, each on a 0–100 scale:

| Sub-signal | Sub-weight | What it reads | Source |
|---|---|---|---|
| **Comment intent** | 0.35 | % of comments containing buy/lead language ("Combien?", "Link?", "DM me", "بكاش") | Multilingual keyword vocabulary v0; Engine 2 NLP upgrade in v1 |
| **CTA presence** | 0.20 | % of recent posts whose caption contains a call-to-action ("link in bio", promo codes, WhatsApp numbers) | Pattern-match `posts[].text` |
| **Past collaborations** | 0.15 | Number of distinct brand mentions in recent posts (proxy for "this creator has sold for brands before") | `brand_collaborations` field |
| **Engagement quality** | 0.15 | Comment-to-like ratio + medium-intent comment density | Post-level metrics + comment text |
| **Niche bias** | 0.10 | Niche-level conversion priors (fashion=85, beauty=80, music=25, news=20) | Static lookup keyed on `niche` |
| **Profile signals** | 0.05 | Bio email, link-in-bio target, business markers | Playwright scrape — *v2; returns `None` today, weight redistributes* |

### The vocabulary

The comment-intent sub-signal uses a multilingual seed vocabulary covering five language registers:

- **French** — *combien, le prix, ça coûte, disponible, lien, message moi, dm*
- **Modern Standard Arabic** — *كم سعر, متوفر, اطلب الآن, للطلب*
- **Tunisian/Moroccan Darija (Arabic script)** — *بكاش, وين نلقاها, حابة نشري*
- **Arabizi (Latin transliteration with digits)** — *kadech, 9adech, win nlqah, n7ebbo*
- **English** — *how much, where to buy, link please, dm me, need this*

Three intent buckets: **HIGH** (explicit buy/lead), **MEDIUM** (referral / desire), **NO** (vanity, vibes, emoji-only). Each comment is classified once; the score is `100 × (high_share × 1.0 + medium_share × 0.5)`.

Vocabulary lives in [`engine3/conversion_vocabulary.py`](engine3/conversion_vocabulary.py) and is hand-editable. Adding a single phrase changes the score predictably — auditability beats accuracy at this stage.

### Why keyword matching is honest

Substring matching is **transparent**: anyone reading the vocabulary can audit what counts as buy-intent. There is no hidden model bias, no API call, no language dependence. When Engine 2's NLP lands, the same buckets get a semantic-similarity head — same contract, higher recall. The keyword baseline becomes the ground-truth check for the model.

### Verdicts (what users see, not the number)

| Score | Verdict | Plain-language text |
|---|---|---|
| ≥ 60 | `high_intent_audience` | "Your audience asks buying questions — brands convert with you." |
| ≥ 30 | `browsing_audience` | "Your audience engages but rarely signals purchase intent." |
| < 30 | `vanity_engagement_only` | "Your audience likes you but doesn't ask to buy. Brand campaigns will under-convert." |

---

## 2. Authenticity — fake-follower detection

Heuristic over `fake_followers_ratio` (from Engine 1's collector pipeline). When Engine 2's authenticity layer ships, an additional `fake_comment_ratio` signal blends in at 40% weight; until then, follower-side signals carry the score alone.

---

## 3. Performance — engagement, growth, consistency

- **Engagement** is *tier-relative*. A 0.5% engagement rate is dead for a nano (expected band 2–7%) but normal for a mega (expected band 0.2–1.2%). Bands are based on public influencer-marketing benchmarks.
- **Growth** maps a follower-growth-rate signal to a 0–100 axis; ±15% maps to extremes. Currently a proxy; Social Blade integration is the v2 upgrade.
- **Consistency** combines niche stability (does the creator have one?) + posting cadence variance (coefficient of variation on inter-post gaps) + hashtag re-use (low entropy = high niche commitment).

---

## 4. Cultural Relevance — the Maghreb moat

Two components, summed and bounded 0–100:

- **Audience-country alignment** with the brand's target country, weighted by share in `audience_top_countries`. A creator whose audience is 70% TN scores +21 vs target country TN (0.70 × 30).
- **Post-language signal** — share of posts detected as Darija / Arabic / mixed. Up to +20.

This is the single biggest differentiator between our scoring and global influencer platforms, which usually treat language as a tag rather than a weighted signal.

---

## 5. Weight profiles — seasonal & per-market

Four profiles ship today, each summing to 1.0:

| Profile | Engagement | Sentiment | Growth | Authenticity | Cultural | Consistency | Conversion |
|---|---|---|---|---|---|---|---|
| `tunisia_default` | 0.165 | 0.1125 | 0.075 | 0.135 | **0.20** | 0.1125 | **0.20** |
| `tunisia_ramadan` | 0.134 | 0.164 | 0.060 | 0.134 | **0.22** | 0.089 | **0.20** |
| `morocco_default` | 0.165 | 0.1125 | 0.075 | 0.135 | **0.20** | 0.1125 | **0.20** |
| `all_default` | 0.194 | 0.156 | 0.117 | 0.117 | **0.10** | 0.117 | **0.20** |

Plug in a different profile, scores rebalance. Ramadan elevates sentiment and cultural weight (audiences are less tolerant of off-tone content); the generic `all_default` profile drops cultural to baseline since it can't cleanly target.

---

## 6. Why this is objective

Three properties protect the score from the "trust me, it's accurate" failure mode:

1. **Deterministic inputs.** Same Engine 1 JSON input + same weight profile → bit-identical score. No model temperature, no API call.
2. **Traceable provenance.** Every score JSON includes a `conversion_provenance` block listing every sub-signal value, the effective weights used (after any redistribution), what fell back, and the vocabulary version. Admins can answer "why is this score X?" by reading one block.
3. **Auditable vocabulary.** The conversion vocabulary is committed in the repo; there is no opaque classifier between input and label.

---

## 7. Validation — does it work?

End-to-end run on two creators in our current dataset, neither informed of how the score is computed:

| Creator | Niche | Tier | Conversion | Verdict |
|---|---|---|---|---|
| **@haninerahal** | Fashion | Micro (~9.7k) | **30.58** | `browsing_audience` |
| **@saadlamjarred1** | Music | Mega (~15.5M) | **26.12** | `vanity_engagement_only` |

Sub-signal breakdown (from the provenance blocks):

```
                       Hanine    Saad
  comment_intent         0.0     0.35      ← both audiences are emoji/fan-style
  cta_presence           0.0     0.0       ← neither uses explicit CTAs
  past_collab           80.0   100.0       ← Saad over-credits (see §8)
  engagement_quality    57.0    47.96
  niche_bias            85.0    25.0       ← fashion vs music
  profile_signals       (n/a)   (n/a)      ← v2 (bio empty in source)
```

The differentiator is **niche bias** + **engagement quality**. A 9.7k fashion micro-influencer in Tunisia outscores a 15.5M music celebrity on conversion-likelihood — exactly the inversion brands need to make the right ad spend.

---

## 8. Limitations & v2 paths

**Known limitations of v0:**

- **Comment intent under-fires** in our current dataset. Both creators have predominantly emoji/affection comments. The keyword vocabulary is conservative by design; Engine 2's semantic NLP will lift this signal substantially.
- **`past_collab` filtered with a hand-curated exclusion list** for the demo dataset (Saad's featured artists / production label / personal collaborators are excluded). v1: cross-reference against an Engine 1 brand database. The mention-extraction regex itself stays permissive — the filter sits downstream in `engine3/components.py`.
- **`profile_signals` is dark.** Bios are empty in our EnsembleData feed (privacy limit). Playwright public-page scrape unblocks this — the same scraper we use for brand pages can pull bio + linktree. Sub-weight (0.05) redistributes pro-rata when missing.
- **Growth is intentionally disabled (`w_growth = 0`).** Engine 1's `infer_growth_rate_proxy` returns 0.0 whenever there are <6 dated posts or the variance is too high — which is essentially every account in our dataset. Rather than emit a misleading neutral 50 we drop the component from the weighted average until a real signal lands. The `growth_score` still computes and ships in the output JSON for transparency; it just contributes zero to overall. **Unblocked by Social Blade integration in v2.**

**Other deferred audit items (intentional for v1; documented for transparency):**

- *Hidden-likes handling* — Instagram hides like counts when a creator toggles "hide like and view counts". Today we clamp `-1 → 0`; downstream the sub-signal filters posts with `likes < 20`, so hidden posts simply vanish from the comment-to-like ratio. Acceptable bias for now.
- *Fake-follower heuristic emoji bias* — penalises emoji-only comments which are normal in Maghreb audiences. v2 fix: only downgrade comments that are emoji-only AND short, not when Darija/Arabic words are present.
- *Per-niche engagement bands* — current bands are tier-relative but content-agnostic (fashion vs music vs news have different baselines). v2 calibration when sample size allows.
- *Location inference confidence channel* — bio/mention-based heuristic returns no per-field confidence; v2 should expose `{country, city, confidence, source}`.
- *`engagement_rate` and `fake_followers_ratio` silent zeros* — same `Optional[float]` promotion pattern as growth would apply; mitigated in practice because Engine 1 only processes accounts with `followers > 0`.
- *Audience age-bucket overlap* — even high-confidence inferences leak 10–35% outside the targeted band; bucket precision is wider than the JSON shape implies.
- *Retry / quota guard* — Engine 1 has no exponential-backoff layer or pre-fetch quota check; transient API failures truncate output. Production hygiene, not demo-blocking.
- *`Post.shares` always-zero for Instagram* — EnsembleData's IG endpoint does not expose share counts. Schema inconsistency with the TikTok collector; v2 either drops the field or labels it `None`.

**Roadmap (priority-ordered):**

1. **Engine 2 NLP swap-in.** When the multilingual classifier ships, `comment_intent` upgrades from keyword-match to semantic — same buckets, higher recall on paraphrased intent.
2. **Objective-conditional scores.** Each influencer carries 3 reweightings of the same 7 components, indexed on the brand's campaign goal: `awareness_score`, `conversion_score_view`, `safety_score`. The weight infrastructure is already a bag — we add 3 more profiles. Engine 4's matching layer pulls the right view per brand.
3. **Bio enrichment via Playwright.** Lights up `profile_signals` and adds an "email visible" admin signal.
4. **Per-audience-segment scores.** Hanine for "TN women 25–34" vs "MA men 18–24". Needs demographic breakdowns we don't currently get from EnsembleData. v3.

**Not on the roadmap:**

- Replacing `overall_score` with N objective scores entirely. The single number remains useful for the influencer-side hub UI where there is no brand context.
- Black-box ranking models. We will not trade auditability for accuracy on a credibility pitch.

---

## File map

```
engine3/
  components.py             ← 6 original + 6 conversion sub-signal scorers
  conversion_vocabulary.py  ← multilingual keyword vocabulary (v0.1.0)
  weights.py                ← 4 weight profiles + redistribute helpers
  scorer.py                 ← orchestrator; emits InfluencerScore + provenance
  verdicts.py               ← number → plain-language label translator
  cli.py                    ← `score-one`, `score-all`, `profiles` commands
models.py                   ← shared dataclasses across all engines
```

Run `python -m engine3.cli score-all` to score every influencer in `engine 1/output/` against the default Tunisian profile.
