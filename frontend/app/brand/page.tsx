"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, type BrandSummary } from "@/lib/api";
import { ThreeSGMark } from "@/components/eyebrow";

export default function BrandLandingPage() {
  const router = useRouter();
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [instagram, setInstagram] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [existing, setExisting] = useState<BrandSummary[]>([]);

  useEffect(() => {
    api.get<BrandSummary[]>("/api/brands").then(setExisting).catch(() => {});
  }, []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.post<{ slug: string }>("/api/brands", {
        website_url: websiteUrl.trim(),
        instagram: instagram.trim(),
      });
      router.push(`/brand/${res.slug}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
      setLoading(false);
    }
  };

  return (
    <main className="min-h-screen bg-bg flex flex-col">
      <div className="px-6 py-5 flex items-center justify-between">
        <Link href="/" className="flex items-center gap-3 group">
          <ThreeSGMark size={28} />
          <span className="eyebrow group-hover:text-accent transition-colors">
            ← Back
          </span>
        </Link>
        <span className="eyebrow-accent">Brand</span>
      </div>

      <section className="flex-1 px-6 pb-16 max-w-4xl mx-auto w-full">
        <header className="mt-6 mb-10">
          <h1 className="display text-5xl md:text-6xl uppercase leading-tight text-text-primary">
            Find creators who <span className="text-accent">convert</span>.
          </h1>
          <p className="mt-3 text-text-muted max-w-2xl">
            Drop your website. We auto-detect your industry, audience, and tone,
            then surface creators ranked by cultural fit, niche match, and
            predicted ROI.
          </p>
        </header>

        {!loading && (
          <form onSubmit={submit} className="space-y-5 mb-16 max-w-xl">
            <div>
              <label className="block eyebrow mb-2">Brand website</label>
              <input
                value={websiteUrl}
                onChange={(e) => setWebsiteUrl(e.target.value)}
                placeholder="https://ooredoo.tn"
                required
                className="w-full px-4 py-3 text-base"
              />
            </div>
            <div>
              <label className="block eyebrow mb-2">
                Instagram handle <span className="text-text-faint normal-case">(optional)</span>
              </label>
              <input
                value={instagram}
                onChange={(e) => setInstagram(e.target.value)}
                placeholder="ooredootunisie"
                className="w-full px-4 py-3 text-base"
              />
            </div>
            <button type="submit" className="btn-accent">
              Auto-detect →
            </button>
            {error && <p className="text-danger text-sm mt-3">{error}</p>}
          </form>
        )}

        {loading && (
          <div className="card-3sg p-8 max-w-xl mb-16">
            <div className="display text-2xl uppercase">Scraping your brand…</div>
            <p className="mt-2 text-text-muted text-sm">
              Playwright is rendering your site. Industry, tone, audience.
            </p>
            <div className="mt-5 h-1 bg-border overflow-hidden">
              <div
                className="h-full w-1/3 bg-accent"
                style={{ animation: "indeterminate 1.4s ease-in-out infinite" }}
              />
            </div>
            <style>{`
              @keyframes indeterminate {
                0% { transform: translateX(-100%); }
                100% { transform: translateX(400%); }
              }
            `}</style>
          </div>
        )}

        {existing.length > 0 && (
          <section>
            <div className="section-head">
              <span className="eyebrow">Or open an existing brand</span>
              <span className="eyebrow">{existing.length} brand{existing.length === 1 ? "" : "s"}</span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {existing.map((b) => (
                <Link
                  key={b.slug}
                  href={`/brand/${b.slug}`}
                  className="card-3sg is-interactive p-4 flex items-center gap-3 group"
                >
                  <span className="w-10 h-10 inline-flex items-center justify-center bg-surface-2 border border-border display text-base text-text-primary">
                    {(b.brand_name || b.slug).slice(0, 1).toUpperCase()}
                  </span>
                  <div className="min-w-0">
                    <div className="text-sm font-semibold text-text-primary truncate group-hover:text-accent transition-colors">
                      {b.brand_name || b.slug}
                    </div>
                    <div className="eyebrow truncate">
                      {b.industry || "—"}
                      {b.target_country && ` · ${b.target_country}`}
                    </div>
                  </div>
                </Link>
              ))}
            </div>
          </section>
        )}
      </section>
    </main>
  );
}
