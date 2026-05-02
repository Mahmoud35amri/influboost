"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { api, type InfluencerSummary, type KpiSummary } from "@/lib/api";
import { KpiCard } from "@/components/kpi-card";
import { VerdictPie, CategoryBar } from "@/components/charts";
import { InfluencerTable } from "@/components/influencer-table";
import { TopBar } from "@/components/top-bar";
import { SectionHead } from "@/components/eyebrow";

const TIER_ORDER = ["nano", "micro", "mid", "macro", "mega"];
// Neutral grayscale + accent for the heaviest tier — one red beat per chart.
const TIER_COLORS: Record<string, string> = {
  nano:  "#353945",
  micro: "#6C7384",
  mid:   "#A8AEBD",
  macro: "#F5F6F8",
  mega:  "#E63946",
};

export default function AdminPage() {
  const [kpis, setKpis] = useState<KpiSummary | null>(null);
  const [rows, setRows] = useState<InfluencerSummary[]>([]);

  const refresh = useCallback(async () => {
    const [k, r] = await Promise.all([
      api.get<KpiSummary>("/api/admin/kpis"),
      api.get<InfluencerSummary[]>("/api/influencers?include_hidden=true"),
    ]);
    setKpis(k);
    setRows(r);
  }, []);

  useEffect(() => { refresh(); }, [refresh]);

  const tierMix = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const r of rows) {
      const t = (r.tier || "unknown").toLowerCase();
      counts[t] = (counts[t] ?? 0) + 1;
    }
    return counts;
  }, [rows]);
  const tierTotal = Object.values(tierMix).reduce((a, b) => a + b, 0);

  return (
    <main className="min-h-screen bg-bg">
      <TopBar role="admin" />

      <div className="max-w-7xl mx-auto px-6 py-10">
        <header className="mb-12">
          <span className="eyebrow-accent">Admin · Control room</span>
          <h1 className="display mt-3 text-4xl md:text-6xl uppercase leading-[0.95] tracking-tight text-text-primary">
            Every signal,
            <br />
            <span className="text-accent">every score.</span>
          </h1>
          <p className="mt-4 text-text-muted max-w-2xl">
            Live readout from all four engines. Numbers are raw — what brands
            and influencers see is filtered downstream.
          </p>
        </header>

        {/* OVERVIEW */}
        <section className="mb-12">
          <SectionHead title="Overview" meta={kpis ? "live" : "loading…"} />
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
            <KpiCard
              label="Influencers"
              value={kpis?.total_influencers ?? "—"}
              hint={
                kpis && kpis.total_hidden > 0
                  ? `${kpis.total_hidden} hidden`
                  : "all visible"
              }
            />
            <KpiCard
              label="Avg health"
              value={kpis ? kpis.avg_overall.toFixed(1) : "—"}
              hint="0–100 weighted"
            />
            <KpiCard
              label="Avg conversion"
              value={kpis ? kpis.avg_conversion.toFixed(1) : "—"}
              hint="buy-intent · 0–100"
              accent="magenta"
            />
            <KpiCard
              label="Sentiment coverage"
              value={kpis ? `${Math.round(kpis.sentiment_coverage * 100)}%` : "—"}
              hint="creators with NLP run"
            />
            <KpiCard
              label="Funnel coverage"
              value={kpis ? `${Math.round(kpis.funnel_coverage * 100)}%` : "—"}
              hint="creators with intent labels"
            />
            <KpiCard
              label="Low confidence"
              value={kpis ? kpis.low_confidence_count : "—"}
              hint="re-scrape recommended"
            />
          </div>
        </section>

        {/* TIER MIX */}
        <section className="mb-12">
          <SectionHead
            title="Tier mix"
            meta={`${tierTotal} creator${tierTotal === 1 ? "" : "s"}`}
          />
          {tierTotal === 0 ? (
            <div className="eyebrow py-6">No creators yet</div>
          ) : (
            <div className="card-3sg p-5">
              <div className="flex h-2 w-full overflow-hidden">
                {TIER_ORDER.map((t) => {
                  const count = tierMix[t] ?? 0;
                  if (!count) return null;
                  const pct = (count / tierTotal) * 100;
                  return (
                    <div
                      key={t}
                      style={{
                        width: `${pct}%`,
                        background: TIER_COLORS[t] ?? "#555",
                      }}
                      title={`${t}: ${count}`}
                    />
                  );
                })}
              </div>
              <div className="mt-4 grid grid-cols-2 sm:grid-cols-5 gap-3">
                {TIER_ORDER.map((t) => (
                  <div key={t} className="flex items-center gap-2">
                    <span
                      className="inline-block w-2.5 h-2.5"
                      style={{ background: TIER_COLORS[t] ?? "#555" }}
                    />
                    <span className="eyebrow">{t}</span>
                    <span className="mono text-xs text-text-muted ml-auto">
                      {tierMix[t] ?? 0}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* DISTRIBUTION */}
        <section className="mb-12">
          <SectionHead title="Distribution" />
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="card-3sg p-5">
              <div className="eyebrow mb-4">Conversion verdict</div>
              <VerdictPie data={kpis?.conversion_dist ?? {}} />
            </div>
            <div className="card-3sg p-5">
              <div className="eyebrow mb-4">Niche</div>
              <CategoryBar data={kpis?.niche_dist ?? {}} color="var(--color-accent)" />
            </div>
            <div className="card-3sg p-5">
              <div className="eyebrow mb-4">Country</div>
              <CategoryBar data={kpis?.country_dist ?? {}} color="#A8AEBD" />
            </div>
          </div>
        </section>

        {/* CREATORS */}
        <section>
          <SectionHead title="Creators · full dataset" meta={`${rows.length} rows`} />
          <InfluencerTable rows={rows} onChange={refresh} />
        </section>
      </div>
    </main>
  );
}
