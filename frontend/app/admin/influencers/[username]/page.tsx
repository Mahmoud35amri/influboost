import { notFound } from "next/navigation";
import { VerdictBadge } from "@/components/verdict-badge";
import { ScoreGauge } from "@/components/score-gauge";
import { HBar } from "@/components/h-bar";
import { MiniDonut } from "@/components/charts";
import { TopBar } from "@/components/top-bar";
import { SectionHead } from "@/components/eyebrow";
import {
  formatFollowers,
  formatPercent,
  authenticPct,
} from "@/lib/format";
import type {
  VerdictBlock,
  EngagementMeta,
  ConversionProvenance,
  AudienceExamples,
  ConfidenceLabel,
} from "@/lib/api";

type Post = {
  post_id: string;
  post_url?: string;
  text: string;
  media_type?: string;
  likes: number;
  comments_count: number;
  views?: number;
  language: string;
  date: string;
  hashtags: string[];
  is_sponsored?: boolean;
  comments: Array<{ author: string; text: string }>;
};

const MEDIA_TYPE_BADGE: Record<string, string> = {
  video: "Video",
  carousel: "Carousel",
  image: "Image",
  reel: "Reel",
};

type AdminView = {
  role: "admin";
  profile: Record<string, unknown> & {
    username: string;
    full_name?: string;
    bio?: string;
    platform?: string;
    niche?: string;
    country?: string;
    city?: string;
    followers?: number;
    following?: number;
    avg_likes?: number;
    avg_comments?: number;
    total_posts?: number;
    engagement_rate?: number;
    fake_followers_ratio?: number;
    follower_growth_rate?: number;
    audience_top_countries?: Record<string, number>;
    audience_age_split?: Record<string, number>;
    audience_gender_split?: Record<string, number>;
    brand_collaborations?: string[];
    brand_collaborations_counted?: number;
    sponsored_posts_count?: number;
    posts?: Post[];
  };
  score: Record<string, number | string>;
  verdicts: Record<string, VerdictBlock>;
  weakest_component: string;
  weight_profile_used: string;
  sentiment_available: boolean;
  conversion_provenance: ConversionProvenance;
  engagement_confidence?: ConfidenceLabel;
  engagement_meta?: EngagementMeta;
  funnel_available?: boolean;
  audience_examples?: AudienceExamples;
  hidden: boolean;
};

const CONFIDENCE_COPY: Record<ConfidenceLabel, { tone: string; text: string }> = {
  high:    { tone: "high",    text: "Score built on a full feed." },
  medium:  { tone: "medium",  text: "Some signal gaps — score is directional." },
  low:     { tone: "low",     text: "Sparse data — capped at 70." },
  unknown: { tone: "unknown", text: "Confidence unknown." },
};

const ENGAGEMENT_BASIS_LABEL: Record<string, string> = {
  views:                     "Views / followers",
  likes_comments:            "Likes + comments",
  likes_comments_fallback:   "Likes + comments (fallback)",
};

const COMPONENT_META: Record<
  string,
  { label: string; scoreKey: string; verdictKey: string; caption: string }
> = {
  conversion: {
    label: "Conversion",
    scoreKey: "conversion_score",
    verdictKey: "conversion",
    caption: "Likelihood the audience acts, not just reacts",
  },
  cultural_relevance: {
    label: "Cultural fit",
    scoreKey: "cultural_relevance",
    verdictKey: "cultural_relevance",
    caption: "Darija + local audience signal alignment",
  },
  engagement: {
    label: "Engagement",
    scoreKey: "engagement_score",
    verdictKey: "engagement",
    caption: "Tier-relative likes + comments quality",
  },
  authenticity: {
    label: "Authenticity",
    scoreKey: "authenticity_score",
    verdictKey: "authenticity",
    caption: "Inverse of fake-follower signals",
  },
  consistency: {
    label: "Consistency",
    scoreKey: "consistency_score",
    verdictKey: "consistency",
    caption: "Niche stability + posting cadence",
  },
  sentiment: {
    label: "Sentiment",
    scoreKey: "sentiment_score",
    verdictKey: "sentiment",
    caption: "Audience tone toward the creator",
  },
  // `growth` deliberately omitted — currently a ±15%-capped engagement-velocity
  // proxy weighted 0 in every cultural profile. Re-enable when real
  // longitudinal follower data is wired in.
};

async function fetchAdmin(username: string): Promise<AdminView | null> {
  const base = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";
  try {
    const res = await fetch(
      `${base}/api/influencers/${encodeURIComponent(username)}?role=admin`,
      { cache: "no-store" }
    );
    if (!res.ok) return null;
    return (await res.json()) as AdminView;
  } catch {
    return null;
  }
}

function bandFromVerdict(
  v: VerdictBlock | undefined
): "high" | "medium" | "low" | "unknown" {
  return v?.score_band ?? "unknown";
}

function langDistribution(posts: Post[] | undefined): Record<string, number> {
  if (!posts || posts.length === 0) return {};
  const counts: Record<string, number> = {};
  for (const p of posts) {
    const k = (p.language || "unknown").toLowerCase();
    counts[k] = (counts[k] ?? 0) + 1;
  }
  const total = posts.length;
  const out: Record<string, number> = {};
  for (const [k, n] of Object.entries(counts)) {
    out[k] = n / total;
  }
  return out;
}

function topCountryEntry(
  d: Record<string, number> | undefined
): [string, number] | null {
  if (!d) return null;
  const entries = Object.entries(d);
  if (!entries.length) return null;
  entries.sort((a, b) => b[1] - a[1]);
  return entries[0];
}

export default async function AdminInfluencerPage({
  params,
}: {
  params: Promise<{ username: string }>;
}) {
  const { username } = await params;
  const data = await fetchAdmin(username);
  if (!data) notFound();

  const p = data.profile;
  const s = data.score;
  const v = data.verdicts;
  const conv = data.conversion_provenance ?? {};
  const overall = v.overall;

  const overallScore =
    typeof s.overall_score === "number" ? s.overall_score : null;
  const conversionScore =
    typeof s.conversion_score === "number" ? s.conversion_score : null;
  const authScore =
    typeof s.authenticity_score === "number" ? s.authenticity_score : null;
  const consistencyScore =
    typeof s.consistency_score === "number" ? s.consistency_score : null;

  const top = topCountryEntry(p.audience_top_countries);
  const langDist = langDistribution(p.posts);

  return (
    <main className="min-h-screen bg-bg">
      <TopBar role="admin" back={{ href: "/admin", label: "Admin" }} />

      <div className="max-w-7xl mx-auto px-6 py-10">
        {/* ─── Profile strip ───────────────────────────────────────────── */}
        <header className="mb-10 card-3sg p-6">
          <div className="flex flex-wrap items-center gap-6">
            <span className="w-16 h-16 inline-flex items-center justify-center bg-surface-2 border border-border display text-2xl text-text-primary">
              {p.username.slice(0, 1).toUpperCase()}
            </span>
            <div className="flex-1 min-w-[16rem]">
              <div className="flex items-center gap-3 flex-wrap">
                <h1 className="display text-3xl md:text-4xl uppercase leading-none tracking-tight text-text-primary">
                  @{p.username}
                </h1>
                {data.hidden && (
                  <span className="pill verdict-low">Hidden</span>
                )}
              </div>
              <div className="text-text-muted mt-1">{p.full_name || "—"}</div>
              <div className="mt-3 flex flex-wrap gap-2">
                {p.platform && <span className="pill capitalize">{p.platform}</span>}
                {s.tier && (
                  <span className="pill capitalize">{String(s.tier)} tier</span>
                )}
                {p.niche && <span className="pill capitalize">{p.niche}</span>}
                {(p.city || p.country) && (
                  <span className="pill">
                    {[p.city, p.country].filter(Boolean).join(", ")}
                  </span>
                )}
              </div>
            </div>
            <div className="grid grid-cols-3 gap-6 text-right">
              <div>
                <div className="eyebrow">Followers</div>
                <div className="display text-2xl text-text-primary mt-1">
                  {formatFollowers(p.followers)}
                </div>
              </div>
              <div>
                <div className="eyebrow">Engagement</div>
                <div className="display text-2xl text-accent mt-1">
                  {formatPercent(p.engagement_rate)}
                </div>
              </div>
              <div>
                <div className="eyebrow">Posts</div>
                <div className="display text-2xl text-text-primary mt-1 mono">
                  {p.total_posts?.toLocaleString() ?? "—"}
                </div>
              </div>
            </div>
          </div>
          {overall && (
            <div className="mt-5 flex items-start gap-3 flex-wrap">
              <VerdictBadge label={overall.label} band={overall.score_band} />
              <p className="text-sm text-text-muted leading-relaxed flex-1 min-w-[16rem]">
                {overall.text}
              </p>
            </div>
          )}
        </header>

        {/* ─── Headline gauges ─────────────────────────────────────────── */}
        <section className="mb-10">
          <SectionHead title="Headline scores" />
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="card-3sg p-6 flex justify-center">
              <ScoreGauge
                value={overallScore}
                label="Overall health"
                band={bandFromVerdict(v.overall)}
                size="lg"
                caption={v.overall?.text}
              />
            </div>
            <div className="card-3sg p-6 flex justify-center">
              <ScoreGauge
                value={conversionScore}
                label="Conversion"
                band={bandFromVerdict(v.conversion)}
                size="lg"
                caption={v.conversion?.text}
              />
            </div>
            <div className="card-3sg p-6 flex justify-center">
              <ScoreGauge
                value={authScore}
                label="Authenticity"
                band={bandFromVerdict(v.authenticity)}
                size="lg"
                caption={v.authenticity?.text}
              />
            </div>
          </div>
        </section>

        {/* ─── Audience quality bullets ───────────────────────────────── */}
        <section className="mb-10">
          <SectionHead
            title="Audience quality"
            meta={`Profile · ${data.weight_profile_used}`}
          />
          <div className="card-3sg p-6">
            <ul className="grid grid-cols-1 md:grid-cols-2 gap-3 text-sm">
              <QualityBullet
                band={bandFromVerdict(v.engagement)}
                head="Engagement rate"
                body={`${formatPercent(p.engagement_rate)} — ${
                  v.engagement?.label?.replace(/_/g, " ") ?? "—"
                }`}
              />
              <QualityBullet
                band={bandFromVerdict(v.authenticity)}
                head="Authentic followers"
                body={`${authenticPct(p.fake_followers_ratio)} estimated organic`}
              />
              <QualityBullet
                band={bandFromVerdict(v.cultural_relevance)}
                head="Audience alignment"
                body={
                  top
                    ? `${formatPercent(top[1], 0, { fromRatio: true })} of audience in ${top[0]}`
                    : "Audience country signal weak"
                }
              />
              <QualityBullet
                band={bandFromVerdict(v.consistency)}
                head="Niche consistency"
                body={
                  typeof consistencyScore === "number"
                    ? `${Math.round(consistencyScore)} / 100 — ${
                        v.consistency?.label?.replace(/_/g, " ") ?? "—"
                      }`
                    : "—"
                }
              />
            </ul>
          </div>
        </section>

        {/* ─── Audience breakdown (3-col) ─────────────────────────────── */}
        <section className="mb-10">
          <SectionHead title="Audience breakdown" />
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="card-3sg p-5">
              <div className="eyebrow mb-4">Top countries</div>
              <HBar
                items={Object.entries(p.audience_top_countries ?? {})
                  .sort((a, b) => b[1] - a[1])
                  .slice(0, 6)
                  .map(([label, value]) => ({ label, value }))}
                total={1}
                color="var(--color-accent)"
              />
            </div>
            <div className="card-3sg p-5">
              <div className="eyebrow mb-4">Age split</div>
              <HBar
                items={Object.entries(p.audience_age_split ?? {}).map(
                  ([label, value]) => ({ label, value })
                )}
                total={1}
                color="#A8AEBD"
              />
            </div>
            <div className="card-3sg p-5">
              <div className="eyebrow mb-4">Gender</div>
              <MiniDonut data={p.audience_gender_split ?? {}} height={140} />
            </div>
          </div>
        </section>

        {/* ─── Content KPIs + post-language donut ─────────────────────── */}
        <section className="mb-10">
          <SectionHead title="Content" />
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
            <ContentKpi label="Avg likes / post" value={p.avg_likes} format="int" />
            <ContentKpi
              label="Avg comments / post"
              value={p.avg_comments}
              format="int"
            />
            <ContentKpi
              label="Engagement rate"
              value={p.engagement_rate}
              format="pct"
            />
            <div className="card-3sg p-5">
              <div className="eyebrow mb-2">Post languages</div>
              <MiniDonut data={langDist} height={110} />
            </div>
          </div>
        </section>

        {/* ─── 6-component grid (admin transparency) ───────────────────── */}
        <section className="mb-10">
          <SectionHead title="Score components" meta="weakest highlighted" />
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
            {Object.entries(COMPONENT_META).map(([key, meta]) => {
              const num =
                typeof s[meta.scoreKey] === "number"
                  ? (s[meta.scoreKey] as number)
                  : null;
              const verd = v[meta.verdictKey];
              const isWeakest = key === data.weakest_component;
              return (
                <div
                  key={key}
                  className={`card-3sg p-4 flex flex-col items-center ${
                    isWeakest ? "!border-accent" : ""
                  }`}
                >
                  <ScoreGauge
                    value={num}
                    label={meta.label}
                    band={bandFromVerdict(verd)}
                    size="sm"
                    caption={meta.caption}
                  />
                  {verd && (
                    <div className="mt-2">
                      <VerdictBadge label={verd.label} band={verd.score_band} />
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>

        {/* ─── Engagement provenance ──────────────────────────────────── */}
        <EngagementProvenance
          meta={data.engagement_meta}
          confidence={data.engagement_confidence}
        />

        {/* ─── Conversion provenance + brand pills (2-col) ────────────── */}
        <section className="grid grid-cols-1 lg:grid-cols-2 gap-3 mb-10">
          <ConversionProvenanceCard
            conv={conv}
            funnelAvailable={data.funnel_available}
          />
          <div className="card-3sg p-5">
            <div className="eyebrow mb-3 flex flex-wrap gap-x-4 gap-y-1">
              <span>
                Brand mentions detected · {p.brand_collaborations?.length ?? 0}
              </span>
              <span className="text-text-muted">
                Counted · {p.brand_collaborations_counted ?? 0}
              </span>
              <span className="text-text-muted">
                Sponsored · {p.sponsored_posts_count ?? 0}
              </span>
            </div>
            {!p.brand_collaborations || p.brand_collaborations.length === 0 ? (
              <div className="text-sm text-text-faint">None detected.</div>
            ) : (
              <div className="flex flex-wrap gap-2">
                {p.brand_collaborations.map((b) => (
                  <span key={b} className="pill normal-case">
                    @{b}
                  </span>
                ))}
              </div>
            )}
          </div>
        </section>

        {/* ─── Audience says (top funnel examples) ────────────────────── */}
        <AudienceExamplesCard
          examples={data.audience_examples}
          funnelAvailable={data.funnel_available}
        />

        {/* ─── Posts ──────────────────────────────────────────────────── */}
        {p.posts && p.posts.length > 0 && (
          <section>
            <SectionHead
              title="Posts collected"
              meta={`${p.posts.length} sample`}
            />
            <div className="card-3sg p-5">
              <div className="space-y-3 max-h-[600px] overflow-y-auto">
                {p.posts.slice(0, 10).map((post) => (
                  <div
                    key={post.post_id}
                    className="border-l-2 border-border pl-4 py-1 text-sm hover:border-accent transition-colors"
                  >
                    <div className="eyebrow mb-1 flex flex-wrap items-center gap-x-2 gap-y-1">
                      <span className="mono">
                        {post.likes.toLocaleString()} ♥
                      </span>
                      <span>·</span>
                      <span className="mono">{post.comments_count}</span>
                      <span>comments</span>
                      {post.views !== undefined && post.views > 0 && (
                        <>
                          <span>·</span>
                          <span className="mono">
                            {post.views.toLocaleString()}
                          </span>
                          <span>views</span>
                        </>
                      )}
                      <span>·</span>
                      <span>{post.language || "—"}</span>
                      {post.media_type && MEDIA_TYPE_BADGE[post.media_type] && (
                        <>
                          <span>·</span>
                          <span>{MEDIA_TYPE_BADGE[post.media_type]}</span>
                        </>
                      )}
                      <span>·</span>
                      <span>{post.date?.slice(0, 10)}</span>
                      {post.is_sponsored && (
                        <span className="pill normal-case bg-accent/10 text-accent border-accent/30">
                          #ad
                        </span>
                      )}
                      {post.post_url && (
                        <a
                          href={post.post_url}
                          target="_blank"
                          rel="noreferrer"
                          className="ml-auto text-accent hover:underline"
                        >
                          View →
                        </a>
                      )}
                    </div>
                    <p className="text-text-primary line-clamp-2">
                      {post.text || "(no caption)"}
                    </p>
                    {post.hashtags && post.hashtags.length > 0 && (
                      <div className="mono text-xs text-text-faint mt-1">
                        {post.hashtags.slice(0, 8).map((h) => `#${h}`).join(" ")}
                      </div>
                    )}
                    {post.comments && post.comments.length > 0 && (
                      <details className="mt-2">
                        <summary className="eyebrow cursor-pointer hover:text-accent">
                          {post.comments.length} comments
                        </summary>
                        <div className="mt-2 pl-3 border-l border-border space-y-1">
                          {post.comments.slice(0, 8).map((c, i) => (
                            <div key={i} className="text-xs text-text-muted">
                              <span className="text-text-faint">
                                @{c.author}:
                              </span>{" "}
                              {c.text}
                            </div>
                          ))}
                        </div>
                      </details>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </section>
        )}
      </div>
    </main>
  );
}

function QualityBullet({
  band,
  head,
  body,
}: {
  band: "high" | "medium" | "low" | "unknown";
  head: string;
  body: string;
}) {
  return (
    <li className="flex gap-3 items-start">
      <span className={`mt-1.5 pill-dot ${band}`} />
      <span>
        <span className="text-text-primary">{head}</span>
        <span className="text-text-muted"> — {body}</span>
      </span>
    </li>
  );
}

function ContentKpi({
  label,
  value,
  format,
}: {
  label: string;
  value: number | undefined;
  format: "int" | "pct";
}) {
  let display = "—";
  if (typeof value === "number") {
    if (format === "pct") display = formatPercent(value);
    else display = Math.round(value).toLocaleString();
  }
  return (
    <div className="card-3sg p-5">
      <div className="eyebrow mb-3">{label}</div>
      <div className="display text-3xl text-text-primary leading-none mono">
        {display}
      </div>
    </div>
  );
}

function EngagementProvenance({
  meta,
  confidence,
}: {
  meta: EngagementMeta | undefined;
  confidence: ConfidenceLabel | undefined;
}) {
  const conf = confidence ?? meta?.confidence ?? "unknown";
  const copy = CONFIDENCE_COPY[conf];
  const basis = meta?.basis ? ENGAGEMENT_BASIS_LABEL[meta.basis] ?? meta.basis : "—";
  const organic = meta?.organic_er;
  const total = meta?.total_er;
  const sharesLift = meta?.shares_lift ?? 0;

  return (
    <section className="mb-10">
      <SectionHead
        title="Engagement provenance"
        meta="how the score was built"
      />
      <div className="card-3sg p-5 grid grid-cols-2 md:grid-cols-4 gap-5">
        <div>
          <div className="eyebrow mb-2">Confidence</div>
          <div className="flex items-center gap-2 mb-1">
            <span className={`pill-dot ${copy.tone}`} />
            <span className="display text-base uppercase tracking-tight text-text-primary">
              {conf}
            </span>
          </div>
          <p className="text-xs text-text-muted leading-snug">{copy.text}</p>
        </div>
        <div>
          <div className="eyebrow mb-2">Basis</div>
          <div className="display text-base text-text-primary uppercase leading-tight">
            {basis}
          </div>
          {meta?.tier && (
            <p className="mono text-xs text-text-muted mt-1">tier · {meta.tier}</p>
          )}
        </div>
        <div>
          <div className="eyebrow mb-2">Organic vs total ER</div>
          <div className="mono text-base text-text-primary leading-tight">
            {typeof organic === "number" ? formatPercent(organic) : "—"}
            <span className="text-text-faint"> / </span>
            {typeof total === "number" ? formatPercent(total) : "—"}
          </div>
          <p className="text-xs text-text-muted leading-snug mt-1">
            non-sponsored / all posts
          </p>
        </div>
        <div>
          <div className="eyebrow mb-2">Shares lift</div>
          <div className="mono text-base text-text-primary leading-tight">
            {sharesLift > 0 ? `+${sharesLift.toFixed(1)}` : "0"}
          </div>
          <p className="text-xs text-text-muted leading-snug mt-1">
            virality bonus 0–10
          </p>
        </div>
      </div>
    </section>
  );
}

function ConversionProvenanceCard({
  conv,
  funnelAvailable,
}: {
  conv: ConversionProvenance;
  funnelAvailable: boolean | undefined;
}) {
  const subscores = conv.subscores ?? {};
  const empty = Object.keys(subscores).length === 0;
  const preRisk = conv.pre_risk_score;
  const discount = conv.risk_discount_applied ?? 0;
  const final =
    typeof preRisk === "number" ? preRisk * (1 - discount) : null;
  const complaintPct =
    conv.complaint_ratio !== null && conv.complaint_ratio !== undefined
      ? Math.round(conv.complaint_ratio * 100)
      : null;

  return (
    <div className="card-3sg p-5">
      <div className="eyebrow mb-3">Conversion sub-signals</div>
      {empty && (
        <div className="text-sm text-text-faint">No sub-signals available.</div>
      )}
      <div className="space-y-2">
        {Object.entries(subscores).map(([k, val]) => (
          <div
            key={k}
            className="flex justify-between items-center text-xs uppercase tracking-[0.15em]"
          >
            <span className="text-text-muted">{k.replace(/_/g, " ")}</span>
            <span className="mono text-text-primary">
              {val === null ? "n/a" : (val as number).toFixed(1)}
            </span>
          </div>
        ))}
      </div>

      {/* Risk-discount strip — pre_risk → −complaint% → final */}
      {typeof preRisk === "number" && typeof final === "number" && (
        <div className="mt-4 pt-3 border-t border-border">
          <div className="eyebrow mb-2">Brand-risk discount</div>
          <div className="flex items-baseline gap-2 flex-wrap mono text-text-primary">
            <span className="text-base">{preRisk.toFixed(1)}</span>
            <span className="text-text-faint">→</span>
            <span
              className={`text-sm ${
                discount > 0 ? "text-danger" : "text-text-faint"
              }`}
            >
              {discount > 0
                ? `−${(discount * 100).toFixed(0)}% complaint`
                : "no discount"}
            </span>
            <span className="text-text-faint">→</span>
            <span className="display text-lg">{final.toFixed(1)}</span>
          </div>
          {complaintPct !== null && complaintPct >= 5 && (
            <p className="text-xs text-text-muted leading-snug mt-2">
              {complaintPct}% of audience comments flagged complaint —
              conversion clipped accordingly.
            </p>
          )}
        </div>
      )}

      <div className="mt-4 pt-3 border-t border-border eyebrow flex flex-wrap gap-x-3 gap-y-1">
        <span>Vocab {conv.vocabulary_version ?? "—"}</span>
        <span className="text-text-muted">
          Lex {conv.lexicon_version ?? (funnelAvailable ? "—" : "off")}
        </span>
        <span className="text-text-muted">
          Fell back: {(conv.fell_back ?? []).join(", ") || "none"}
        </span>
      </div>
    </div>
  );
}

function AudienceExamplesCard({
  examples,
  funnelAvailable,
}: {
  examples: AudienceExamples | undefined;
  funnelAvailable: boolean | undefined;
}) {
  if (!funnelAvailable) {
    return (
      <section className="mb-10">
        <SectionHead title="Audience says" meta="funnel report unavailable" />
        <div className="card-3sg p-5 text-sm text-text-faint">
          Engine 2 funnel report not yet generated for this creator. Run{" "}
          <span className="mono">python run_pipeline.py</span> to populate.
        </div>
      </section>
    );
  }

  const groups: Array<{
    key: "bufo" | "mufo" | "complaint";
    title: string;
    tone: "high" | "medium" | "low";
    note: string;
  }> = [
    {
      key: "bufo",
      title: "Buy intent",
      tone: "high",
      note: "Comments asking how/where to buy",
    },
    {
      key: "mufo",
      title: "Consideration",
      tone: "medium",
      note: "Questions, comparisons, warm interest",
    },
    {
      key: "complaint",
      title: "Complaints",
      tone: "low",
      note: "Negative product/service signals",
    },
  ];

  return (
    <section className="mb-10">
      <SectionHead
        title="Audience says"
        meta={`top funnel quotes · lexicon ${
          examples?.lexicon_version ?? "—"
        }`}
      />
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {groups.map((g) => {
          const list = (examples?.[g.key] ?? []).filter(
            (e) => (e.text ?? "").trim().length > 0
          );
          return (
            <div key={g.key} className="card-3sg p-5">
              <div className="flex items-center gap-2 mb-2">
                <span className={`pill-dot ${g.tone}`} />
                <span className="eyebrow !text-text-primary">{g.title}</span>
                <span className="mono text-xs text-text-faint ml-auto">
                  {list.length}
                </span>
              </div>
              <p className="text-xs text-text-faint italic mb-3">{g.note}</p>
              {list.length === 0 ? (
                <div className="text-sm text-text-faint">No examples.</div>
              ) : (
                <ul className="space-y-2">
                  {list.slice(0, 3).map((e, i) => (
                    <li
                      key={e.comment_id ?? i}
                      className="text-sm text-text-primary leading-snug border-l-2 border-border pl-3"
                    >
                      <span className="text-text-muted">“</span>
                      {e.text}
                      <span className="text-text-muted">”</span>
                      {typeof e.confidence === "number" && (
                        <div className="mono text-xs text-text-faint mt-1">
                          conf {e.confidence.toFixed(2)} ·{" "}
                          {e.source ?? "—"}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
