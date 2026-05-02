"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { api } from "@/lib/api";
import { ThreeSGMark } from "@/components/eyebrow";

export default function InfluencerSubmitPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [platform, setPlatform] = useState("instagram");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stage, setStage] = useState(0); // 0..2

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    setStage(0);
    setTimeout(() => setStage(1), 30000);
    setTimeout(() => setStage(2), 60000);
    try {
      const handle = username.trim().replace(/^@/, "").toLowerCase();
      await api.post(`/api/influencers?role=influencer`, {
        username: handle,
        platform,
      });
      router.push(`/influencer/${encodeURIComponent(handle)}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
      setLoading(false);
    }
  };

  const stages = ["Collect", "Score", "Verdict"];

  return (
    <main className="min-h-screen bg-bg flex flex-col">
      <div className="px-6 py-5 flex items-center justify-between">
        <Link href="/" className="flex items-center gap-3 group">
          <ThreeSGMark size={28} />
          <span className="eyebrow group-hover:text-accent transition-colors">
            ← Back
          </span>
        </Link>
        <span className="eyebrow-accent">Influencer</span>
      </div>

      <section className="flex-1 flex items-center justify-center px-6">
        <div className="w-full max-w-md">
          <div className="mb-10">
            <h1 className="display text-4xl md:text-5xl uppercase leading-tight text-text-primary">
              Get your <span className="text-accent">score</span>.
            </h1>
            <p className="mt-3 text-text-muted">
              Drop your handle. We fire all four engines: collect, detect language,
              score, and report.
            </p>
          </div>

          {!loading && (
            <form onSubmit={submit} className="space-y-5">
              <div>
                <label className="block eyebrow mb-2">Username</label>
                <input
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="@haninerahal"
                  required
                  className="w-full px-4 py-3 text-base"
                />
              </div>
              <div>
                <label className="block eyebrow mb-2">Platform</label>
                <div className="seg w-full">
                  {["instagram", "tiktok"].map((p) => (
                    <button
                      type="button"
                      key={p}
                      data-active={platform === p}
                      onClick={() => setPlatform(p)}
                      className="flex-1"
                    >
                      {p}
                    </button>
                  ))}
                </div>
              </div>
              <button type="submit" className="btn-accent w-full mt-2">
                Score me →
              </button>
              {error && <p className="text-danger text-sm mt-3">{error}</p>}
              <p className="eyebrow mt-4">
                Live ingestion ~60–90s. Cached after first run.
              </p>
            </form>
          )}

          {loading && (
            <div className="card-3sg p-8 text-center">
              <div className="display text-2xl uppercase mb-6">Working…</div>
              <div className="flex items-center gap-2 mb-3">
                {stages.map((s, i) => (
                  <div key={s} className="flex-1">
                    <div
                      className="h-1 transition-colors duration-500"
                      style={{
                        background:
                          i <= stage
                            ? "var(--color-accent)"
                            : "var(--color-border)",
                      }}
                    />
                    <div
                      className={`mt-2 eyebrow ${
                        i <= stage ? "!text-accent" : ""
                      }`}
                    >
                      {s}
                    </div>
                  </div>
                ))}
              </div>
              <p className="mt-6 text-sm text-text-muted">
                Hold tight — the engines are running.
              </p>
            </div>
          )}
        </div>
      </section>
    </main>
  );
}
