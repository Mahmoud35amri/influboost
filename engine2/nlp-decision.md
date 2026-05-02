# NLP Architecture — Decision Document

> Purpose: pick the NLP pipeline for our hackathon project (3SG/Ykone — North African influencer marketing platform). Discuss with team, then choose.
>
> Deadline: Saturday 12:00. Today: Wednesday. We have ~3 days.

---

## Context — Why NLP Is The Spine

The product is a brand ↔ influencer matching engine for North Africa. Our defensibility against Campaygn (the global incumbent already used by Ykone) is **understanding the language North African influencers actually speak** — Darija mixed with French, English, and Arabizi (Latin-script Arabic). Without that, we're just another platform.

### What NLP actually does in this product

1. **Reads brands** — scrape a website + Instagram/TikTok handles → auto-build brand profile (tone, audience, category, content style, language mix). This is the zero-effort onboarding screen.
2. **Reads influencers** — same engine on influencer posts/captions/comments → topics, authenticity signals, audience sentiment, code-switching profile.
3. **Matches the two** — embeddings of brand profile vs. influencer content → cosine similarity = match score.
4. **Cultural & sentiment scoring** — Darija sarcasm, slang, Ramadan/Eid context, fake-comment detection.
5. **Explanation layer** — LLM turns scores into "why this influencer fits your brand" text for the UI.

Two flows we're shipping for the demo:
- **B — Brand → influencer match** (real scoring on a seed DB of Tunisian/Maghrebi influencers)
- **D — Darija NLP demo** (real Arabic/Darija/Arabizi posts → real sentiment + entity extraction)

D is the engine. B is the product. Both ride on whatever NLP architecture we pick here.

---

## The Two Strategic Assets

### 1. TunBERT (InstaDeep) — Tunisian sovereignty story

**TunBERT** is an open-source Tunisian Arabic BERT model from **InstaDeep** (Tunisian AI company, acquired by BioNTech for ~$680M).

- **BERT encoder** — produces embeddings and classifications. Does NOT generate text.
- **Strongest on Tunisian Darija specifically.** Weaker on Moroccan, Algerian, Libyan dialects.
- **Does NOT handle Arabizi** (Latin-script) or French/English mixing well.
- **Sovereignty narrative:** "Tunisian AI for Tunisian marketing." Pitch gold for 3SG/Ykone.

### 2. Atlas-Chat (MBZUAI Paris) — Maghrebi multilingual coverage

**Atlas-Chat** is an open-weight Darija LLM family (2B, 9B, 27B variants) trained on the Darija-SFT-Mixture corpus.

- **Generative LLM** — handles classification, dialogue, explanation, embeddings.
- **Native support for Arabic script, Arabizi, AND code-switching with French/English.**
- **9B variant runs on a single 8GB GPU.** 2B runs on a laptop.
- **Open-weight (Apache 2.0).** No per-call API cost, fully self-hostable.
- Outperforms 13B baselines on DarijaMMLU by +13%.

### Why we need both

| Need | TunBERT | Atlas-Chat | Claude/GPT-4o |
|---|---|---|---|
| Tunisian Darija (Arabic script) | ✅ Best | ✅ Strong | ⚠️ Decent |
| Moroccan/Algerian/Libyan Darija | ❌ Weak | ✅ Strong | ⚠️ Decent |
| Arabizi (Latin-script Darija) | ❌ No | ✅ Yes | ✅ Yes |
| French / English mixing | ❌ Degrades | ✅ Native | ✅ Native |
| Code-switching in one post | ❌ Fails | ✅ Trained for it | ✅ Yes |
| Sentence embeddings for matching | ✅ Strong | ✅ Strong | ⚠️ Expensive per call |
| Sentiment / topic classification | ✅ (zero-shot) | ✅ (zero-shot) | ✅ |
| Generative explanations | ❌ | ✅ | ✅ Best |
| Runs offline / no API risk | ✅ | ✅ | ❌ |
| Local AI sovereignty pitch | ✅ Tunisian | ✅ Maghrebi | ❌ US |

---

## The Five Options

### Option A — TunBERT-only

Use TunBERT for everything: embeddings, sentiment, topic. Skip LLMs entirely.

**Pros**
- Cleanest narrative: "100% Tunisian AI, end to end."
- No per-call API cost. Runs on our own infra.
- No external dependency at demo time.
- Fastest to integrate — one model, one inference path.

**Cons**
- No natural-language explanations for the UI.
- Tunisia-only. Does NOT fit "North Africa" positioning.
- **Fails on Arabizi and code-switching** — exactly what real influencer content looks like.
- Weaker on edge cases (sarcasm, French/English mixing).
- Less impressive on screen.

**Best for:** A demo that prioritizes ideological purity. Risk: the UI looks dry and your data fails on most real posts.

---

### Option B — TunBERT (Tunisian) + Multilingual encoder (rest of North Africa)

TunBERT for Tunisia. **XLM-RoBERTa** or **AraBERT / MARBERT** for Moroccan, Algerian, Libyan content.

**Pros**
- Matches "North Africa" positioning.
- Still all encoder-based — no LLM dependency.
- Looks like a real research-grade pipeline.

**Cons**
- More moving parts: dialect detection + model routing + 2-3 models in memory.
- Still no natural-language explanation layer.
- 3 days is tight for multi-model routing.
- **Still weak on Arabizi and code-switching** — XLM-R helps, but not as well as a dialect-tuned LLM.
- Risk of doing two things poorly instead of one well.

**Best for:** A team confident they can ship multi-model routing in 3 days. Risky if not.

---

### Option C — TunBERT for scoring + LLM API for explanations

TunBERT does the matching score. **Claude or GPT-4o** generates the "why this match" text.

**Pros**
- Score is 100% TunBERT — defensible Tunisian AI.
- Explanations are polished and fluent.
- Pitch line: *"Scoring is 100% TunBERT. Explanations use an LLM to translate scores into action language."*
- Manageable in 3 days.

**Cons**
- LLM dependency at demo time (mitigate with cached responses).
- Per-call cost.
- **TunBERT still fails on Arabizi/code-switching content** — doesn't fix the data problem, only the UI problem.
- Tunisia-only on the scoring side; Morocco/Algeria/Libya remain weak.

**Best for:** A polished demo if your data is mostly clean Tunisian Arabic-script posts. Doesn't solve the multilingual reality.

---

### Option E — Atlas-Chat as primary engine + TunBERT as Tunisian booster + Claude API for explanations *(RECOMMENDED)*

**The full Maghrebi stack.**

- **Atlas-Chat-9B** (self-hosted, ~8GB GPU) — primary engine for everything multilingual:
  - Brand profile extraction from scraped websites and social posts
  - Influencer content analysis (sentiment, topics, audience signals)
  - Embeddings for brand ↔ influencer matching
  - Handles Darija (all Maghrebi dialects) + Arabizi + French + English + code-switching natively
- **TunBERT** — runs alongside as a Tunisia-specific booster:
  - Boosts confidence on Tunisian Darija content
  - Preserves the "Tunisian AI sovereignty" pitch line
  - Fast and cheap (BERT-base size)
- **Claude 3.5 Sonnet API** — only generates the polished "why this match works" text in the UI.

**Pros**
- **Solves the actual data problem.** Atlas-Chat is the only option that handles Arabizi + code-switching natively, which is what 70%+ of real Maghrebi influencer content looks like.
- **Genuine "North Africa" coverage** — not Tunisia-only.
- **Local AI sovereignty story preserved** — Atlas-Chat (open-weight, French academic) + TunBERT (Tunisian InstaDeep). Both non-US, both publicly auditable.
- **Defensibility against Campaygn is maximized** — they can't read any of the 4 languages your influencers speak.
- **Self-hosted core** — no API outage risk on the matching engine itself; only the explanation text depends on Claude.
- **Scales beyond hackathon** — same architecture works for Morocco, Algeria, Libya without retraining.

**Cons**
- Atlas-Chat-9B needs a GPU at demo time (RunPod / HF Inference Endpoint / Lambda Labs ~$0.50–1.50/hr).
- More moving parts than Option C — but parallelizable across the team.
- Claude dependency for UI text (mitigate with cached responses for demo brands).
- Need to be transparent about the 3-component split in the pitch.

**Pitch line:**
> *"Our matching engine runs on Atlas-Chat — the open-weight Maghrebi LLM — plus TunBERT for Tunisia-specific signal. Claude writes the human explanations on top. Campaygn handles zero of the four languages our influencers actually speak: Darija, Arabizi, French, English."*

**Best for:** A demo that needs to look polished, technically defensible, AND actually work on real Maghrebi data. This is what a senior judge will respect most.

---

### Option D — Smart routing with confidence-based fallback

Atlas-Chat / TunBERT runs first; LLM API only fires when local model confidence is low.

**Pros**
- Most "intelligent" architecture on paper.
- Lowest per-call cost.

**Cons**
- More engineering complexity than Option E delivers value in 3 days.
- Confidence thresholds need calibration data we don't have time to collect.
- Risk: spend a day tuning routing instead of polishing the demo.

**Best for:** Post-hackathon v2. Not worth the complexity right now.

---

## Recommendation — Option E

**Why E wins for our specific situation:**

1. **It actually reads the language our users speak.** Real influencer posts in Tunisia/Morocco are Darija + Arabizi + French + English in the same caption. TunBERT alone fails on this. Atlas-Chat was built for it.
2. **The "North Africa" positioning becomes truthful**, not aspirational. Campaygn vs. us comparison stops being Tunisia-only.
3. **Sovereignty story stays intact.** Atlas-Chat is open-weight from MBZUAI Paris (academic, non-US). TunBERT is Tunisian. Claude is just the explanation layer — easy to swap or remove.
4. **Self-hosted core = no API outage risk on the matching engine.** Only the polished UI text depends on Claude, and we can cache demo brand explanations the night before.
5. **3-day feasibility is real** with two engineers:
   - Engineer 1: Atlas-Chat deployment + scoring pipeline + TunBERT booster
   - Engineer 2: Scraping + Claude explanation layer + UI integration
6. **Scales naturally.** Same architecture serves Morocco, Algeria, Libya without retraining.

---

## Key Decisions Still Open (Resolve With Team)

1. **Atlas-Chat hosting**
   - Hugging Face Inference Endpoint — easy, ~$1.20/hr for an A10G
   - RunPod / Lambda Labs — cheaper but more setup
   - Local GPU on a laptop — risky for the demo
   - **Suggested: HF Inference Endpoint for the demo. Cache results for the demo influencers/brands.**

2. **Atlas-Chat size — 2B or 9B?**
   - 2B: runs on a laptop, faster, slightly lower quality
   - 9B: needs ~8GB GPU, best quality
   - **Suggested: 9B for the demo, 2B as fallback if hosting flakes.**

3. **Which LLM for the explanation layer?**
   - Claude 3.5 Sonnet — best at multilingual nuance, slightly pricier
   - GPT-4o — fast, cheap, well-known
   - **Suggested: Claude. Don't optimize cost at hackathon scale.**

4. **Where does TunBERT run?**
   - HF Inference API (zero infra)
   - Self-hosted alongside Atlas-Chat (one GPU box, two models)
   - **Suggested: HF Inference API. It's small enough that latency is fine.**

5. **How do we validate the stack actually works on our use case?**
   - Hand-label ~100 real Maghrebi influencer posts (mix of Tunisian + Moroccan, mix of Arabic-script + Arabizi + code-switched) — ~3-4 hours of work
   - Show jury: "Our stack scores X% accuracy on our benchmark. Campaygn scores 0% because it can't read the languages."
   - **Strongly suggested.** Credibility multiplier worth a few hours.

6. **Do we fine-tune anything or stay zero-shot?**
   - Zero-shot is faster but slightly weaker for sentiment/topic
   - Fine-tuning needs labeled data we don't have
   - **Suggested: zero-shot for v1.** Use Atlas-Chat embeddings directly for similarity. Save fine-tuning for post-hackathon.

7. **How do we handle the language mix per post?**
   - Atlas-Chat handles it natively — no special routing needed
   - For the TunBERT booster: detect "is this Tunisian Arabic-script?" → if yes, run TunBERT in addition; otherwise skip
   - **Suggested: Atlas-Chat is the default, TunBERT only fires on detected Tunisian Arabic-script content.**

---

## What "Done" Looks Like For NLP By Saturday

- Atlas-Chat-9B deployed and producing embeddings on real Maghrebi posts (Darija + Arabizi + French + English mix)
- TunBERT integrated as a Tunisian-specific booster
- Brand description → embedding pipeline working
- Influencer content → embedding pipeline working
- Cosine similarity scoring producing ranked matches
- Claude explanation layer producing "why this match" text for the top 3 matches per brand
- ~100-post hand-labeled benchmark (mixed languages and scripts) with measured accuracy on a slide
- A "Campaygn vs us" side-by-side: same Arabizi-heavy Darija post, what each system extracts

---

## TL;DR For The Team

> **Use Atlas-Chat-9B (open-weight Maghrebi LLM, MBZUAI Paris) as the primary engine** — it handles Darija, Arabizi, French, English, and code-switching natively. **Use TunBERT (InstaDeep) as a Tunisian booster** for the sovereignty pitch. **Use Claude only to generate the human-readable explanations** shown in the UI. Build a small mixed-language benchmark to prove it works.
>
> Pitch: *"Atlas-Chat reads what Maghrebi influencers actually write — Darija, Arabizi, French, English, all mixed in one post. TunBERT boosts our Tunisian signal. Claude writes the explanations. Campaygn handles zero of these four languages."*
