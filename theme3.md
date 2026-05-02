# Thématique 3 — Optimiser le marketing d'influence

1. Comment développer un algorithme de scoring pour évaluer objectivement la performance et l'authenticité d'un influenceur ?

2. Comment créer un système de matching entre marques et influenceurs basé sur des critères data (audience, thématique, performance) ?

3. Problématique ouverte.

---

Include the influencer's side. Right now influencers have zero leverage, zero data about their own worth. Give them a personal dashboard showing their market value, their growth trajectory, what brands they're a good fit for.

---

## The Idea: Zero-Effort Onboarding Through Auto-Detection

The company comes in, gives you:

- Their website URL
- Their Instagram / TikTok / Facebook handles

And your system scrapes and reads everything — brand tone, target audience, product category, content style, posting frequency, engagement, who already follows them — and builds their brand profile automatically.

Then you just show them the result and say: "Is this you? Adjust anything that's wrong."

That's it. One screen. Two minutes. Done.

### Why This Is Powerful

- The small business owner who knows nothing about marketing? Covered. The AI does the thinking for them.
- The big brand with a full marketing team? Also covered. They get the auto-profile plus advanced parameters to fine-tune.
- The agency managing 10 brands? They just plug in 10 URLs. Done in 20 minutes.

You didn't build three different products. You built one smart entry point that adapts to everyone.

The missing platforms to include — YouTube. And also LinkedIn for B2B brands.

But the most important insight — that auto-detection layer is not just an onboarding feature. It's actually the core intelligence of the whole platform. Because if you can read a brand that deeply, you can read an influencer the same exact way.

Same engine. Both sides.

---

## Who Is 3SG and What Do They Really Want?

They are not just a communication agency. They own **Ykone Tunisia** — the #1 influencer marketing agency in Tunis, the first international influencer marketing agency to open in Africa. ([YKONE](https://ykone.com/influencer-marketing-agency-tunis/))

And here's the key quote from their own CEO — the influencer marketing market in Tunisia is still **"peu structuré"** — poorly structured. He said this himself. That's the pain they're living every day. ([Managers](https://managers.tn/2020/07/23/ykone-la-premiere-agence-mondiale-du-marketing-dinfluence-sinstalle-en-tunisie/))

### Why Spend 30K on a Hackathon?

Ykone already put a software at 3SG's disposal that identifies, classifies and evaluates influencers — developed internally. So they already have a global tool — **Campaygn**. Campaygn gives them access to millions of real-time data points about 13 million influencer profiles. ([Le Manager](https://www.lemanager.tn/2020/10/08/nous-voulons-restructurer-le-marche-tunisien-du-marketing-dinfluence/)) ([LinkedIn](https://www.linkedin.com/company/ykone))

But here's the gap — **that tool is global.** It doesn't understand Tunisia, Morocco, Algeria, Libya. It doesn't understand Darija. It doesn't understand local culture, local micro-influencers, local brand dynamics.

So what they want from this hackathon is NOT a generic influencer platform. They want someone to solve the **North African localization problem** that their global tool can't solve.

### In One Sentence — What 3SG Wants

They want a tool that does for **North Africa** what Campaygn does globally — but built with local intelligence, local data, local culture at its core.

That's the pitch. Not building a competitor to global platforms. Building the **local layer they're missing** — and handing it directly to the company that needs it most.

---

## Campaygn — What It Can and Cannot Do

### What Campaygn IS Great At — Respect Where It's Due

It has 36 million curated profiles on Instagram, YouTube and TikTok, refreshed daily, with a search engine of over 20 criteria. It evaluates engagement rate, media value, top topics, past brand collaborations, fake followers ratio, and audience composition by gender, age, location and interests. It also forecasts ROI before campaigns launch and generates automatic reports. ([TrustRadius](https://www.trustradius.com/products/campaygn/reviews))

That's genuinely powerful. Don't underestimate it.

### But Here's Exactly What It CANNOT Do for North Africa

**1. It doesn't understand Arabic content or Darija**
Campaygn uses keyword scanning and content analysis — it introduced a Content Keyword Scanner that identifies specific words or brands used by influencers in their content. But that scanner is built for Latin languages. It cannot read Arabic script, understand Tunisian/Moroccan Darija slang, detect sarcasm in dialect, or understand code-switching between Arabic, French and English that North African influencers do constantly. A post in Darija is invisible to their sentiment analysis. ([PRWeb](https://www.prweb.com/releases/campaygn-unveils-major-enhancements-in-q4-2023-elevating-influencer-marketing-strategies-302016381.html))

**2. It is built exclusively for luxury, fashion and beauty**
Ykone operates focusing on luxury, fashion, beauty, and travel brands. Their entire platform DNA — the scoring, the benchmarks, the competitor analysis — is calibrated for L'Oréal, LVMH, Givenchy. A Tunisian SME selling local products, a Maghrebi food brand, a regional telecom like Tunisie Telecom — these brands are invisible in their model. ([Dealroom.co](https://app.dealroom.co/companies/ykone))

**3. It has zero micro-influencer intelligence for North Africa**
Their 36 million profiles are globally curated. A Tunisian influencer with 15,000 highly engaged local followers who moves product like crazy — Campaygn either doesn't have them or has zero local context about them. In North Africa, micro-influencers are the real power, not the big names.

**4. No brand auto-detection or onboarding intelligence**
Campaygn is a tool for professional marketing managers at large companies. It is dedicated to large and medium-size companies and groups. There is no zero-effort onboarding. No URL scraping. No auto-profile. A small Tunisian business owner cannot use it — they wouldn't even know where to start. ([G2](https://www.g2.com/products/campaygn/reviews))

**5. No influencer-side dashboard**
Campaygn is 100% brand-facing. Influencers have no access, no data about their own worth, no visibility into which brands fit them. The two-sided marketplace doesn't exist.

**6. No North African cultural scoring**
Ramadan content performs differently. Eid campaigns have unique dynamics. Tunisian humor is specific. Religious sensitivities vary across Morocco, Algeria, Tunisia, Libya. Campaygn has none of this cultural intelligence baked in.

---

> **The summary in one line:**
> Campaygn is a Ferrari built for European highways. We're building a Land Rover for North African terrain. Same category — completely different vehicle for a completely different road.

---

## Our Product — What We're Actually Building

### Everything Campaygn Does *(the standard, expected features that any serious platform must have)*

- Influencer discovery & database
- Scoring & KPIs
- ROI forecasting
- Campaign management
- Automatic reports

### PLUS the 6 Things Campaygn Can't Do *(our real value — the North African layer)*

- Darija/Arabic NLP & sentiment
- SME & local brand focus
- Micro-influencer local intelligence
- Zero-effort auto-detection onboarding
- Influencer-side dashboard
- Cultural scoring (Ramadan, Eid, local dynamics)

---

## The 4 Engines — How We Build It

### Engine 1 — Data Collection
**Status: Ready — don't build this, plug it in**

Use existing APIs that handle scraping at scale:
- **EnsembleData** — trusted by major influencer marketing platforms. Scrapes Instagram, TikTok, YouTube in real time — profiles, posts, comments, engagement metrics, follower counts, hashtags. Simple REST API call.
- **Modash / Data365** — structured JSON data across Instagram, TikTok, YouTube. Built to handle scraping at scale, reliable real-time data.
- **ScrapeCreators** — covers Instagram, TikTok, YouTube, LinkedIn, Facebook. One request = one credit, no rate limits, live data.

> Pick one, plug it in. Don't waste time building a custom scraper — they break every 2 weeks when platforms update.

---

### Engine 2 — Darija/Arabic NLP & Sentiment
**Status: Partially ready — take it and fine-tune it**

Pre-built models on HuggingFace ready for inference:
- **`BenhamdaneNawfal/sentiment-analysis-darija`** — built on BERT/CAMeL architecture, classifies Moroccan Darija into positive/negative/neutral
- **`NerdyPy/fine_tuned_model_sentiment_analysis`** — another fine-tuned option ready to use
- **DarijaBERT** — used by top teams in Arabic dialect NLP competitions, achieving F1 scores of 0.79-0.81
- **Atlas-Chat** — fine-tuned from Gemma 2 on 458K Darija instruction samples, outperforms LLaMA and AceGPT on Darija tasks

**Implementation:** Load via Python `transformers` library → feed scraped post text → get sentiment score immediately. No training needed.

There is also a publicly available dataset of 17K comments from Facebook covering Tunisian dialect sentiments — real training data already exists if fine-tuning is needed.

> This is our secret weapon. No global platform can do this. This is what makes the scoring North African.

---

### Engine 3 — Scoring Engine
**Status: We build this — our logic, our formula**

Use a deterministic weighted formula:

```
Score = (Engagement Rate × W1) + (Sentiment Polarity × W2) + (Follower Growth × W3) + (Authenticity × W4)
```

The key insight — **the weights are where our North African intelligence lives.**

Unlike global tools that use the same weights for everyone, we use **cultural weight profiles:**
- Ramadan season → different weights than normal season
- Tunisian market → different weights than Moroccan market
- Micro-influencer → different weights than macro-influencer

This is not extra complexity. It's one config file. But it makes the pitch 10x stronger because no global tool does this.

**What the score measures:**
- Real engagement (quality not quantity)
- Authenticity (fake follower detection)
- Content consistency (do they stay in their niche?)
- Sentiment polarity from Engine 2 (what do followers actually say in comments?)
- Cultural relevance score (Ramadan content, local humor, dialect usage)

> Think of it as a credit score for influencers — but culturally intelligent.

---

### Engine 4 — Matching Engine
**Status: We build this — our algorithm, our value**

Map both brand DNA and influencer DNA into a shared vector space, then use **cosine similarity** to find the closest matches.

**Brand DNA vector:**
- Industry / product category
- Target audience (age, gender, region)
- Campaign goal (awareness, sales, engagement)
- Brand tone (luxury, fun, educational)
- Budget range

**Influencer DNA vector:**
- Content niche
- Sentiment profile (from Engine 2)
- Audience demographics
- Cultural score (from Engine 3)
- Past brand collaboration history

The match is not just "fashion brand → fashion influencer." It's:
- Predicted ROI based on historical similar pairings
- Cultural fit score (does this influencer's audience match this brand's target?)
- Risk score (authenticity, past controversies, fake follower ratio)

> This is the dating app for brands and influencers — powered by data, not vibes.

---

## Full Tech Stack

| Layer | Tool |
|-------|------|
| Data Collection | EnsembleData or Modash API |
| NLP / Sentiment | `BenhamdaneNawfal/sentiment-analysis-darija` on HuggingFace |
| Scoring Formula | Python weighted formula with cultural weight profiles |
| Matching | Cosine similarity in vector space |
| Backend | FastAPI or Flask |
| Frontend | Team's fastest framework |

---

## Build Roadmap — 48 Hours

**Day 1 — Data & NLP:**
- Connect Modash/EnsembleData API to a Python script
- Load DarijaBERT model from HuggingFace
- Process scraped post text into sentiment scores
- Test on 50 real North African influencer profiles

**Day 2 — Scoring & Matching:**
- Build normalization script combining API metrics + NLP sentiment scores into one Cultural Intelligence Score
- Build matching logic (brand category + influencer sentiment profile + cosine similarity)
- Assemble everything into a working demo flow
- Polish the pitch narrative around the demo

---

## The Pitch in One Paragraph

We didn't reinvent influencer marketing. We took what the best global platform already validated — and we localized it for a market of 100 million people that nobody is serving. Campaygn is a Ferrari built for European highways. We're building a Land Rover for North African terrain. Same category — completely different vehicle for a completely different road. And the company that funded this hackathon already knows the road exists. They just need someone to build the vehicle.

---

## Who Sees What — The 3-Tier Visibility Model

The original brief said *"give influencers a dashboard so they have leverage."* True — but a naive "show everyone everything" model breaks down fast. Three different users sit on this platform, and each one needs a different surface.

### The principle

Show people the **verdict**, not the **math**. Show people what they can act on, not what they can argue about. The score's value comes from being trusted as objective — the moment any user can edit the inputs to their own score, the score is worthless.

### The split

| Layer | Brand owner | Influencer | Admin (3SG / Ykone) |
|---|---|---|---|
| **Public metrics** (followers, engagement %, niche, country, post samples) | see | see | see |
| **Match score + plain-language explanation** (`MatchResult.explanation`) | see | see (only for inbound brand interest) | see |
| **Inferred internals** (fake_followers_ratio, audience_age/gender/country splits, cultural_relevance_score) | hide | hide | see |
| **Brand DNA** (own brand profile) | see + edit (own brand) | — | view always; edit only for agency-managed brands (with audit log) |
| **Influencer commercial inputs** (rate card, availability, brand exclusions, accepted categories) | see | see + edit | see |
| **Cultural weight profiles, scoring formula, raw post data** | — | — | see + edit |

### Why brand owners DON'T see inferred internals

The theme3 target persona is literally *"the small business owner who knows nothing about marketing."* Hand them `fake_followers_ratio: 0.34` and they'll either reject the creator (false negative on a 0.34 heuristic that could be 0.20 ground truth) or panic-Google what the number means. The match score already bakes in fake_followers_ratio via Engine 3's weights — exposing the input is double-counting and invites misinterpretation.

What they see instead:
- **Match score** (e.g. "92% — strong fit for your campaign")
- **Plain-language fit reasons** via `MatchResult.explanation`: "Strong audience overlap (TN-focused), authentic engagement, posts in your category"
- **Traffic-light flags**: 🟢 Authentic / 🟡 Mixed signals / 🔴 Risk — only red shows when confidence is high, and even then we surface the *implication* ("recommend a deeper review") not the raw number

Brand sees the verdict, not the math.

### Why influencers CAN'T see inferred internals — but still get a dashboard

If a creator sees `fake_followers_ratio: 0.7` on their own profile, they're rage-quitting, disputing, threatening, or DM-ing 3SG to argue. Same for `audience_top_countries` if we tagged it "wrong" (whether we're right or wrong doesn't matter — the dispute is the cost). These are proprietary trade secrets AND a gaming surface.

But killing the influencer dashboard entirely contradicts the original USP. The fix: **value flows TO them, not transparency INTO them.**

The influencer dashboard surfaces:
- Their public metrics (no secret there — they could compute these themselves with a spreadsheet)
- **Inbound brand interest** — which brands matched them, who reached out, contract status
- **Commercial inputs they CONTROL** — rate card, availability windows, brand exclusions, niches they accept

Their leverage isn't *"here's why we scored you 67/100."* Their leverage is *"here are 3 brands that match you, set your rate, accept or decline."* That's a real two-sided marketplace — without exposing the scoring engine.

### Why admin edits brand DNA only for agency-managed brands

theme3 line 32 puts the agency model explicitly in scope: *"The agency managing 10 brands? They just plug in 10 URLs. Done in 20 minutes."* That's 3SG's actual operating mode. So:

- **Self-service brand** (small business signs up directly) → admin **views only**, can *suggest* edits via a notification, brand confirms before anything changes. It's their data, they paid for it, they own it.
- **Agency-managed brand** (3SG manages on behalf of client) → admin **edits**, with an audit log so the brand can review every change.

This split mirrors how 3SG operates today and protects the trust boundary for self-service users.

### The admin panel is more than a viewer

It's the operational hub — and this is where the platform stops being a static dashboard like Campaygn and becomes a control surface tuned for 3SG's ops:

- **Tune cultural weight profiles** (Ramadan vs default, TN vs MA, micro vs macro)
- **Override match results** when 3SG account managers know the field better than the model
- **Flag fake/spam accounts** manually — feeds back into the heuristic
- **Add brands the auto-detection missed** or fix mis-classified ones
- **Re-train heuristics with feedback loops** — "this match worked / this match failed" → adjust weights

This is genuine differentiation. Campaygn ships you a dashboard. We ship 3SG a *tuning panel*.

---
