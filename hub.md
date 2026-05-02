# Hub Pivot — Two-Sided Marketplace + Education Hub

> **Status:** feasibility audit and recommended scope. Not yet committed to.
>
> **Decision needed from team:** ship the smart-slice version below, or stay
> with the brand-only scoring tool.

---

## The pivot in one sentence

Instead of a brand-only scoring tool that judges influencers, build a
**two-sided platform** where brands find authentic local creators **and
creators come to learn how to grow into the brands they want**. Same data,
two surfaces. The score stops being a verdict and becomes a roadmap.

---

## Two halves of the idea

1. **Admin moderation** — admin can hide / flag low-quality influencers so
   brand owners only see vetted matches.
2. **The flip (the real pitch)** — instead of just hiding bad creators,
   *elevate* them. Make the platform a hub where creators come to learn,
   improve their score, and find work.

The moderation half becomes a single switch inside the admin panel. The
hub is the headline.

---

## Honest feasibility verdict

**Half of this is essentially free given what we already have. Half is a
real build, but cheaper than it sounds because the frontend has to exist
anyway for any user-facing demo.**

The hub does NOT require new scraping, new ML, new scoring, or new data.
Every piece below is a different *view* of data Engine 1 + Engine 3 +
Engine 4 already produce.

---

## What's already there (data-ready, no new backend work)

| Capability | What powers it | Effort |
|---|---|---|
| Filter influencers by score threshold (admin moderation) | `InfluencerProfile.fake_followers_ratio`, `InfluencerScore.overall_score` | Just a query over JSON output |
| "Why your score is low" diagnostic for influencers | `InfluencerScore` already breaks down into `engagement_score`, `authenticity_score`, `sentiment_score`, `growth_score`, `cultural_relevance`, `consistency_score`. Spot the lowest, show interpreted feedback. | Pure UI — string template over existing fields |
| "How to improve" prescriptive tips | IF/THEN content tied to weakest score component (e.g. low cultural_relevance → "post more in Darija, use TN hashtags") | One YAML/JSON content file, ~5-10 tip blocks |
| Niche-specific guides | `niche` is already inferred per influencer. One short guide per niche we detect (fashion, food, telecom, beauty…). | Static content, ~10 entries |
| "Brands interested in you" feed | `MatchResult` from Engine 4 already lists brand→influencer pairs with scores. Inverted view = inbound interest per influencer. | One JSON read, different rendering |
| Admin overview of all influencers + flag/hide | All data already in `engine 1/output/*.json` | List + toggle = trivial UI |

The 3-tier visibility model already in `theme3.md` already accounts for
this — influencers see public metrics + commercial inputs they edit +
inbound brand interest. Adding *interpreted diagnostic feedback* to that
list is consistent with the principle ("show the verdict, not the math").

---

## What's NOT free (the real build)

| Need | Why it's not free | Realistic cost |
|---|---|---|
| Frontend that actually exists | No UI exists today. A demo-able dashboard for brand + influencer + admin needs to be built either way. | ~1 day for one focused person on Next.js + Tailwind |
| Educational content | Tips need to be *believable* — not lorem ipsum. Writing 10 niche guides + 6 score-improvement playbooks is real writing work. | 2–3 hours of focused writing |
| Real auth + database | "Creator signs up, claims their profile, sets rate card" needs auth + a user store. | 4–6 hours minimum to do properly |

For the demo you don't need real auth. Judges accept "log in as creator
Sarah" via a role dropdown or URL parameter. The auth + database cost is
deferred to post-hackathon.

---

## The smart slice for the demo

One Next.js (or Vite + React) app, three role views, no real auth, all
data read from JSON files Engine 1/3/4 already produce.

### Three role views in one app

**1. Brand dashboard** — auto-detected `BrandProfile`, ranked match
results, plain-language explanations from `MatchResult.explanation`,
traffic-light flags. **No raw heuristic numbers visible** (per the
visibility model in `theme3.md`).

**2. Influencer hub** — the pivot's heart. Four sections on one page:

- *Your profile* — public metrics from `InfluencerProfile` (followers,
  engagement %, niche, country)
- *How you're doing* — interpreted feedback from `InfluencerScore`
  components. Traffic-light per component, short text per status:
  - Green: "Your engagement is healthy for your tier"
  - Yellow: "Your audience country signal is weak — locals follow you,
    but the brand-facing match looks generic"
  - Red: "Authenticity signals concern us — see tips below"
  No raw numbers. The math stays hidden.
- *Improve* — prescriptive tips tied to weakest score component, pulled
  from a YAML content file. 3–5 actionable items.
- *Brands interested in you* — inbound `MatchResult` entries for this
  creator, scored matches, accept/decline buttons (UI-only, no backend
  mutation needed for demo)

**3. Admin panel** — list of all profiles in `engine 1/output/`.
Filterable by score threshold, country, niche. Toggle: hide/show.
Hidden profiles excluded from brand-facing match queries (one filter
line in Engine 4). Override match scores manually. Tune cultural weight
profiles (`models.CulturalWeightProfile`) via form.

### Auth for the demo

Top-right dropdown: "Demo as: [Brand Owner] [Creator Sarah] [Admin]".
Switches the whole app's role. No login screen. No database. Pitch line:
*"in production this becomes Auth0/Clerk; for the demo we ship the
narrative."*

### Pitch reframing

The hub flip is a stronger pitch than the original scoring-tool narrative.
Asymmetry flips from *"we judge you"* to *"we help you grow."* Pitch line
to judges:

> Campaygn is a closed system that helps brands judge influencers. We
> built a two-sided platform: brands find authentic local creators,
> **creators learn how to grow into the brands they want**. Same data,
> two surfaces. The score isn't a verdict — it's a roadmap.

---

## What to defer past the hackathon

- Real auth + DB (Auth0/Clerk + Postgres/Supabase)
- Influencer self-claim flow ("verify you own this Instagram account")
- Real bidirectional messaging between brands and creators
- Content management for educational material (admins editing tips through UI)
- Course / video lessons — the demo ships text tips only
- Analytics on creator engagement with educational content
- Notifications / email integrations

Pitch line for any judge who asks: *"Auth, real-time messaging, and
analytics are post-hackathon. The data model and matching engine are
production-ready. The 48 hours bought us the hardest, most defensible
part of the platform — the North African intelligence layer that no
global tool has."*

---

## Files / new files

**Existing (no backend changes needed for the hub):**
- `engine 1/output/*.json` — already produced, the hub reads these directly
- `models.py` — `InfluencerProfile`, `BrandProfile`, `InfluencerScore`,
  `MatchResult` cover everything the hub displays
- `theme3.md` — 3-tier visibility model already documents the principles

**New files / directories:**
- `frontend/` — new Next.js (or Vite + React) app at project root
  - `app/brand/page.tsx` — brand dashboard
  - `app/influencer/[username]/page.tsx` — influencer hub (4-section page)
  - `app/admin/page.tsx` — admin moderation + tuning
  - `lib/data.ts` — reads JSON files from `engine 1/output/`
  - `content/tips.yaml` — score-component → tips mapping
  - `content/niches.yaml` — niche → guide mapping
- Optional: `engine 1/output/admin_state.json` — single file holding admin
  hide-flags per username. Read by Engine 4 to filter matches.

**Engine 4 integration:**
- Engine 4's matching reads `admin_state.json` (if exists) and skips
  influencers flagged `hidden: true`. One conditional, no architectural
  change.

---

## Verification — how the hub passes for a demo

A judge can walk through this end-to-end:

1. **Brand path** — open brand dashboard for `Ooredoo Tunisie`, see ranked
   influencer matches with traffic-light flags and plain-language
   explanations. No raw heuristic numbers visible.
2. **Influencer path** — switch role to a real Tunisian creator. See their
   public metrics, traffic-light health card, top 2 improvement tips, and
   a "brands interested in you" section listing 1–2 plausible matches.
3. **Admin path** — switch role to admin. See full influencer list, filter
   by `country=TN`, hide one obviously low-quality account, switch back to
   brand role and confirm the hidden account no longer appears in matches.
4. **Pitch consistency** — confirm influencer view never displays
   `fake_followers_ratio` as a number, never displays raw scores. Always
   interpreted text. Same for brand view.

Total estimated effort if one teammate focuses on frontend, one on the
content YAML, with 6–8 hours each: feasible for a weekend hackathon.
