"use client";

import { use, useEffect, useState } from "react";
import { api, type InfluencerSummary, type MatchPair } from "@/lib/api";
import { VerdictBadge } from "@/components/verdict-badge";
import { TopBar } from "@/components/top-bar";
import { SectionHead } from "@/components/eyebrow";
import { MatchRadar } from "@/components/charts";
import { formatFollowers, bandFromScore } from "@/lib/format";

type Brand = {
  brand_name: string;
  website_url: string;
  industry: string;
  target_country: string;
  target_audience_age: string;
  target_audience_gender: string;
  campaign_goal: string;
  brand_tone: string;
  description: string;
  budget_range: string;
  logo_url: string;
};

const EDIT_FIELDS: Array<{ key: keyof Brand; label: string; placeholder?: string }> = [
  { key: "brand_name", label: "Brand name" },
  { key: "industry", label: "Industry", placeholder: "fashion / telecom / food…" },
  { key: "target_country", label: "Target country", placeholder: "TN / MA / DZ" },
  { key: "target_audience_age", label: "Audience age", placeholder: "18-25" },
  { key: "target_audience_gender", label: "Audience gender", placeholder: "all / female / male" },
  { key: "campaign_goal", label: "Campaign goal", placeholder: "awareness / sales / engagement" },
  { key: "brand_tone", label: "Tone", placeholder: "luxury / fun / educational" },
  { key: "budget_range", label: "Budget range", placeholder: "low / medium / high" },
];

function bandFromVerdict(v: string): "high" | "medium" | "low" | "unknown" {
  if (v === "high_intent_audience") return "high";
  if (v === "browsing_audience") return "medium";
  if (v === "vanity_engagement_only") return "low";
  return "unknown";
}

export default function BrandDashboardPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = use(params);
  const [brand, setBrand] = useState<Brand | null>(null);
  const [edits, setEdits] = useState<Partial<Brand>>({});
  const [creators, setCreators] = useState<InfluencerSummary[]>([]);
  const [matchOpen, setMatchOpen] = useState<{ user: string; data: MatchPair | null } | null>(null);
  const [matching, setMatching] = useState(false);
  const [saved, setSaved] = useState(false);
  const [goalOverride, setGoalOverride] = useState<string>("");

  useEffect(() => {
    api.get<{ brand: Brand }>(`/api/brands/${slug}`).then((r) => setBrand(r.brand));
    api.get<InfluencerSummary[]>("/api/influencers").then(setCreators);
  }, [slug]);

  const save = async () => {
    if (!Object.keys(edits).length) return;
    await api.patch(`/api/brands/${slug}`, edits);
    const r = await api.get<{ brand: Brand }>(`/api/brands/${slug}`);
    setBrand(r.brand);
    setEdits({});
    setSaved(true);
    setTimeout(() => setSaved(false), 1800);
  };

  const testMatch = async (username: string) => {
    setMatchOpen({ user: username, data: null });
    setMatching(true);
    try {
      const r = await api.post<MatchPair>("/api/match", {
        brand_slug: slug,
        influencer_username: username,
        goal_override: goalOverride || null,
        role: "brand",
      });
      setMatchOpen({ user: username, data: r });
    } finally {
      setMatching(false);
    }
  };

  if (!brand) {
    return (
      <main className="min-h-screen bg-bg flex items-center justify-center">
        <div className="eyebrow">Loading…</div>
      </main>
    );
  }

  const fieldValue = (key: keyof Brand): string => {
    const v = edits[key] ?? brand[key];
    return typeof v === "string" ? v : "";
  };

  return (
    <main className="min-h-screen bg-bg">
      <TopBar role="brand" back={{ href: "/brand", label: "All brands" }} />

      <div className="max-w-6xl mx-auto px-6 py-10">
        {/* Hero */}
        <header className="mb-12 flex flex-wrap items-start gap-5">
          <span className="w-14 h-14 inline-flex items-center justify-center bg-surface-2 border border-border display text-2xl text-text-primary">
            {(brand.brand_name || slug).slice(0, 1).toUpperCase()}
          </span>
          <div className="min-w-0 flex-1">
            <span className="eyebrow-accent">Brand dashboard</span>
            <h1 className="display mt-2 text-4xl md:text-6xl uppercase leading-none tracking-tight text-text-primary">
              {brand.brand_name || slug}
            </h1>
            <div className="mt-3 flex flex-wrap gap-2 items-center">
              {brand.industry && <span className="pill capitalize">{brand.industry}</span>}
              {brand.target_country && <span className="pill">{brand.target_country}</span>}
              {brand.campaign_goal && <span className="pill capitalize">{brand.campaign_goal}</span>}
              {brand.website_url && (
                <a
                  href={brand.website_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="eyebrow hover:text-accent transition-colors"
                >
                  {brand.website_url} ↗
                </a>
              )}
            </div>
          </div>
        </header>

        {/* Editable details */}
        <section className="mb-14">
          <SectionHead title="Your brand details" meta="Auto-detected · editable" />
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {EDIT_FIELDS.map((f) => (
              <div key={f.key} className="card-3sg p-4">
                <div className="eyebrow mb-2">{f.label}</div>
                <input
                  value={fieldValue(f.key)}
                  onChange={(e) =>
                    setEdits((p) => ({ ...p, [f.key]: e.target.value }))
                  }
                  placeholder={f.placeholder}
                  className="w-full !bg-transparent !border-0 !shadow-none px-0 py-1 text-base focus:!shadow-none"
                />
              </div>
            ))}
            <div className="card-3sg p-4 md:col-span-2">
              <div className="eyebrow mb-2">Description</div>
              <textarea
                value={(edits.description ?? brand.description) || ""}
                onChange={(e) =>
                  setEdits((p) => ({ ...p, description: e.target.value }))
                }
                rows={3}
                className="w-full !bg-transparent !border-0 !shadow-none px-0 py-1 text-sm resize-none focus:!shadow-none"
              />
            </div>
          </div>
          <div className="mt-5 flex items-center gap-4">
            <button
              onClick={save}
              disabled={!Object.keys(edits).length}
              className="btn-accent disabled:opacity-30 disabled:cursor-not-allowed"
            >
              Save edits
            </button>
            {saved && <span className="text-success eyebrow">✓ Saved</span>}
          </div>
        </section>

        {/* Discover */}
        <section>
          <SectionHead title="Discover creators" meta={`${creators.length} available`} />
          <div className="card-3sg p-4 mb-4 flex items-center gap-3 flex-wrap">
            <span className="eyebrow">What-if goal</span>
            <div className="seg">
              {[
                { v: "", label: "Brand default" },
                { v: "sales", label: "Sales" },
                { v: "awareness", label: "Awareness" },
                { v: "engagement", label: "Engagement" },
              ].map((o) => (
                <button
                  key={o.v}
                  onClick={() => setGoalOverride(o.v)}
                  className={goalOverride === o.v ? "is-active" : ""}
                >
                  {o.label}
                </button>
              ))}
            </div>
            <span className="text-xs text-text-faint">
              Re-runs Engine 4 with the chosen weight profile.
            </span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {creators.map((c) => {
              const convBand = bandFromScore(c.conversion_score);
              return (
                <div key={c.username} className="card-3sg p-5 flex flex-col">
                  <div className="flex items-start justify-between gap-3 mb-3">
                    <div className="min-w-0">
                      <div className="text-base font-semibold text-text-primary truncate">
                        @{c.username}
                      </div>
                      <div className="eyebrow mt-1 capitalize">
                        {c.niche || "—"} · {c.country || "—"} · {c.tier}
                      </div>
                    </div>
                    <VerdictBadge
                      label={c.conversion_verdict || "unknown"}
                      band={bandFromVerdict(c.conversion_verdict)}
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-3 mb-4 mt-2">
                    <div>
                      <div className="eyebrow mb-1">Followers</div>
                      <div className="mono text-text-primary">
                        {formatFollowers(c.followers)}
                      </div>
                    </div>
                    <div>
                      <div className="eyebrow mb-1">Conversion</div>
                      <div className="flex items-center gap-2">
                        <span className={`pill-dot ${convBand}`} />
                        <span className="mono text-text-primary">
                          {c.conversion_score.toFixed(1)}
                        </span>
                      </div>
                    </div>
                  </div>
                  <button
                    onClick={() => testMatch(c.username)}
                    className="btn-ghost mt-auto"
                  >
                    Test match →
                  </button>
                </div>
              );
            })}
          </div>
        </section>
      </div>

      {/* Match modal */}
      {matchOpen && (
        <div
          className="fixed inset-0 bg-black/85 flex items-start md:items-center justify-center p-4 md:p-6 z-50 backdrop-blur-sm overflow-y-auto"
          onClick={() => setMatchOpen(null)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="card-3sg max-w-2xl w-full p-6 md:p-8 my-auto max-h-[calc(100vh-2rem)] overflow-y-auto"
          >
            <div className="flex items-start justify-between mb-6">
              <div>
                <span className="eyebrow-accent">Match result</span>
                <h3 className="display mt-2 text-2xl md:text-3xl uppercase tracking-tight text-text-primary">
                  {brand.brand_name} × @{matchOpen.user}
                </h3>
              </div>
              <button
                onClick={() => setMatchOpen(null)}
                className="text-text-muted hover:text-accent text-2xl leading-none"
                aria-label="Close"
              >
                ×
              </button>
            </div>

            {matching && (
              <div className="text-center py-10">
                <div className="display text-xl uppercase mb-3">Engine 4 ranking…</div>
                <div className="h-1 w-40 mx-auto bg-border overflow-hidden">
                  <div
                    className="h-full w-1/2 bg-accent"
                    style={{ animation: "indeterminate 1.4s ease-in-out infinite" }}
                  />
                </div>
                <style>{`
                  @keyframes indeterminate {
                    0% { transform: translateX(-100%); }
                    100% { transform: translateX(200%); }
                  }
                `}</style>
              </div>
            )}

            {!matching && matchOpen.data && !matchOpen.data.rejected && matchOpen.data.match && (
              <>
                <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-6">
                  {[
                    { label: "Match", value: matchOpen.data.match.match_score, accent: true },
                    { label: "Cultural", value: matchOpen.data.match.cultural_fit, accent: false },
                    { label: "Niche", value: matchOpen.data.match.niche_fit, accent: false },
                    { label: "Risk", value: matchOpen.data.match.risk_score, accent: false },
                  ].map((m) => (
                    <div key={m.label} className="card-3sg p-4">
                      <div className="eyebrow mb-2">{m.label}</div>
                      <div
                        className={`display text-2xl ${m.accent ? "kpi-underline inline-block" : ""}`}
                      >
                        {m.value.toFixed(1)}
                      </div>
                    </div>
                  ))}
                </div>

                {/* ROI tier + confidence chip */}
                <div className="flex items-center gap-3 mb-5 flex-wrap">
                  <span className="eyebrow">ROI tier</span>
                  <span className={`pill verdict-${
                    matchOpen.data.roi_tier === "High" ? "high" :
                    matchOpen.data.roi_tier === "Medium" ? "medium" : "low"
                  } uppercase`}>{matchOpen.data.roi_tier}</span>
                  {matchOpen.data.roi_confidence && (
                    <>
                      <span className="eyebrow ml-3">Confidence</span>
                      <span className="flex items-center gap-1.5 eyebrow !text-text-primary">
                        <span className={`pill-dot ${
                          matchOpen.data.roi_confidence === "high" ? "high" :
                          matchOpen.data.roi_confidence === "medium" ? "medium" :
                          matchOpen.data.roi_confidence === "low" ? "low" : "unknown"
                        }`} />
                        {matchOpen.data.roi_confidence}
                      </span>
                      {matchOpen.data.roi_confidence === "low" && (
                        <span className="text-xs text-text-faint">
                          (ROI capped — small sample)
                        </span>
                      )}
                    </>
                  )}
                </div>

                {/* 5-axis radar */}
                {matchOpen.data.cosines && (
                  <div className="card-3sg p-5 mb-5">
                    <div className="eyebrow mb-2">Match radar</div>
                    <MatchRadar cosines={matchOpen.data.cosines} height={260} />
                  </div>
                )}

                <div
                  className="card-3sg p-5 mb-5"
                  style={{ borderLeftWidth: 3, borderLeftColor: "var(--color-accent)" }}
                >
                  <div className="eyebrow mb-2">Why this works</div>
                  <p className="text-base leading-relaxed text-text-primary">
                    {matchOpen.data.match.explanation}
                  </p>
                </div>

                {/* Profile + dropped signals — admin-y but useful for transparency */}
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  {matchOpen.data.weight_profile_used && (
                    <span className="pill capitalize">
                      profile · {matchOpen.data.weight_profile_used.replace(/_/g, " ")}
                    </span>
                  )}
                  {matchOpen.data.dropped_signals && matchOpen.data.dropped_signals.length > 0 && (
                    <span className="text-text-faint">
                      Dropped (no signal): {matchOpen.data.dropped_signals.join(", ")}
                    </span>
                  )}
                </div>
              </>
            )}

            {!matching && matchOpen.data && matchOpen.data.rejected && (
              <div className="card-3sg p-5" style={{ borderColor: "var(--color-danger)" }}>
                <div className="text-danger eyebrow mb-2">
                  {matchOpen.data.rejection?.kind?.replace(/_/g, " ") ?? "Rejected"}
                </div>
                <p className="text-text-primary">
                  {matchOpen.data.rejection?.message ?? matchOpen.data.reason ?? "Filtered out."}
                </p>
              </div>
            )}
          </div>
        </div>
      )}
    </main>
  );
}
