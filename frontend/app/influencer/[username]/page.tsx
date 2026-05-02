import { notFound } from "next/navigation";
import { VerdictBadge } from "@/components/verdict-badge";
import { TopBar } from "@/components/top-bar";
import { SectionHead } from "@/components/eyebrow";
import type { VerdictBlock } from "@/lib/api";

type InfluencerView = {
  role: string;
  profile: {
    username: string;
    full_name: string;
    platform: string;
    niche: string;
    country: string;
    city: string;
    tier: string;
    followers_rounded: string;
    post_count: number;
    comment_count: number;
  };
  verdicts: Record<string, VerdictBlock>;
  weakest_component: string;
  weakest_advice: string;
  engagement_confidence?: "high" | "medium" | "low" | "unknown";
  funnel_available?: boolean;
  audience_buy_intent?: { text: string }[];
  complaint_signal?: "high" | "low" | "unknown";
};

const COMPONENT_META: Record<string, { label: string; definition: string }> = {
  conversion: {
    label: "Conversion",
    definition: "How likely your audience is to act, not just react.",
  },
  cultural_relevance: {
    label: "Cultural fit",
    definition: "How well your content speaks to your target country's audience.",
  },
  engagement: {
    label: "Engagement",
    definition: "Likes and comments quality, judged against your tier.",
  },
  authenticity: {
    label: "Authenticity",
    definition: "Whether your followers look organic or bought.",
  },
  consistency: {
    label: "Consistency",
    definition: "How steady your niche and posting cadence are.",
  },
  sentiment: {
    label: "Sentiment",
    definition: "Overall tone of comments left on your posts.",
  },
  overall: { label: "Overall", definition: "" },
};

// Color per traffic-light band — the WORD itself comes from `verdicts.overall.label`
// so the four backend bands (strong / promising / developing / needs_work) each
// get their own headline instead of collapsing 2 bands into "Mixed".
const HERO_BAND_CLASS: Record<
  "high" | "medium" | "low" | "unknown",
  string
> = {
  high:    "text-success",
  medium:  "text-warning",
  low:     "text-danger",
  unknown: "text-text-muted",
};

function heroWord(label: string | undefined, band: string): string {
  if (!label) {
    return band === "high" ? "Strong"
         : band === "low"  ? "Concern"
         : band === "medium" ? "Promising"
         : "Pending";
  }
  // "needs_work" -> "Needs work"; "promising" -> "Promising"
  return label.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

async function fetchInfluencer(username: string): Promise<InfluencerView | null> {
  const base = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";
  try {
    const res = await fetch(
      `${base}/api/influencers/${encodeURIComponent(username)}?role=influencer`,
      { cache: "no-store" }
    );
    if (!res.ok) return null;
    return (await res.json()) as InfluencerView;
  } catch {
    return null;
  }
}

export default async function InfluencerScorePage({
  params,
}: {
  params: Promise<{ username: string }>;
}) {
  const { username } = await params;
  const data = await fetchInfluencer(username);
  if (!data) notFound();

  const overall = data.verdicts.overall;
  const heroBand = overall?.score_band ?? "unknown";
  const heroCls = HERO_BAND_CLASS[heroBand];
  const heroLabel = heroWord(overall?.label, heroBand);

  const componentOrder = [
    "conversion",
    "cultural_relevance",
    "engagement",
    "authenticity",
    "consistency",
    "sentiment",
  ];

  return (
    <main className="min-h-screen bg-bg">
      <TopBar role="influencer" back={{ href: "/influencer", label: "New score" }} />

      <div className="max-w-4xl mx-auto px-6 py-10">
        {/* Hero */}
        <header className="mb-10">
          <span className="eyebrow-accent">Your InfluBoost score</span>
          <h1 className="display mt-3 text-5xl md:text-7xl uppercase leading-none tracking-tight text-text-primary">
            @{data.profile.username}
          </h1>
          <p className="mt-3 text-text-muted">
            {data.profile.full_name || "—"}
          </p>
          <div className="mt-5 flex flex-wrap gap-2">
            <span className="pill capitalize">
              <span className="pill-dot unknown" />
              {data.profile.tier || "—"} tier
            </span>
            <span className="pill capitalize">{data.profile.niche || "—"}</span>
            <span className="pill">{data.profile.followers_rounded} followers</span>
            <span className="pill">
              {[data.profile.city, data.profile.country].filter(Boolean).join(", ") ||
                "—"}
            </span>
          </div>
        </header>

        {/* Headline verdict */}
        {overall && (
          <section className="card-3sg p-8 mb-10">
            <div className="eyebrow mb-4">Headline verdict</div>
            <div className="flex items-baseline gap-4 mb-3 flex-wrap">
              <span className={`pill-dot ${heroBand}`} style={{ width: 14, height: 14 }} />
              <span
                className={`display text-4xl md:text-5xl uppercase leading-none ${heroCls}`}
              >
                {heroLabel}
              </span>
            </div>
            <p className="text-base md:text-lg leading-relaxed text-text-primary">
              {overall.text}
            </p>
          </section>
        )}

        {/* Component grid */}
        <section className="mb-10">
          <SectionHead title="Where you stand" meta="six signals · plain language" />
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {componentOrder.map((key) => {
              const v = data.verdicts[key];
              if (!v) return null;
              const meta = COMPONENT_META[key];
              const isWeakest = key === data.weakest_component;
              const lowConf =
                key === "engagement" && data.engagement_confidence === "low";
              const buyIntent =
                key === "conversion" && (data.audience_buy_intent ?? []).length > 0;
              return (
                <div
                  key={key}
                  className={`card-3sg p-4 ${
                    isWeakest ? "!border-accent" : ""
                  }`}
                >
                  <div className="flex items-center justify-between mb-2 gap-2 flex-wrap">
                    <span className="eyebrow !text-text-primary">
                      {meta?.label ?? key}
                    </span>
                    <VerdictBadge label={v.label} band={v.score_band} />
                  </div>
                  {meta?.definition && (
                    <p className="text-xs text-text-faint italic mb-2">
                      {meta.definition}
                    </p>
                  )}
                  <p className="text-sm text-text-primary leading-relaxed">
                    {v.text}
                  </p>
                  {lowConf && (
                    <p className="mt-3 text-xs text-text-muted leading-snug border-l-2 border-warning pl-3">
                      Heads up — this is based on a small sample of recent dated
                      posts. Your score will sharpen once you post more.
                    </p>
                  )}
                  {buyIntent && data.audience_buy_intent && (
                    <div className="mt-3 border-l-2 border-success pl-3">
                      <div className="eyebrow mb-1 text-success">
                        Audience already asking to buy
                      </div>
                      <ul className="space-y-1">
                        {data.audience_buy_intent.slice(0, 2).map((e, i) => (
                          <li
                            key={i}
                            className="text-xs text-text-primary leading-snug"
                          >
                            <span className="text-text-muted">“</span>
                            {e.text}
                            <span className="text-text-muted">”</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>

        {/* Improve this first */}
        {data.weakest_advice && (
          <section
            className="card-3sg p-6 mb-10"
            style={{ borderLeftWidth: 3, borderLeftColor: "var(--color-accent)" }}
          >
            <div className="eyebrow-accent mb-3">
              Improve this first ·{" "}
              {COMPONENT_META[data.weakest_component]?.label ??
                data.weakest_component}
            </div>
            <p className="text-base md:text-lg leading-relaxed text-text-primary">
              {data.weakest_advice}
            </p>
          </section>
        )}

        {/* Bottom stats */}
        <footer className="grid grid-cols-2 gap-3">
          <div className="card-3sg p-5">
            <div className="eyebrow mb-3">Posts analysed</div>
            <div className="display text-3xl text-text-primary mono leading-none">
              {data.profile.post_count}
            </div>
          </div>
          <div className="card-3sg p-5">
            <div className="eyebrow mb-3">Comments scanned</div>
            <div className="display text-3xl text-text-primary mono leading-none">
              {data.profile.comment_count}
            </div>
          </div>
        </footer>
      </div>
    </main>
  );
}
