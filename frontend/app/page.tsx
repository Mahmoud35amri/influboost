"use client";

import { useRouter } from "next/navigation";
import { setRole } from "@/lib/role";
import type { Role } from "@/lib/api";
import { BrandSlash, ThreeSGMark } from "@/components/eyebrow";

const ROLES: Array<{ id: Role; label: string; sub: string; href: string }> = [
  {
    id: "influencer",
    label: "I'm an Influencer",
    sub: "Get scored. Get advice.",
    href: "/influencer",
  },
  {
    id: "brand",
    label: "I'm a Brand",
    sub: "Discover and match creators.",
    href: "/brand",
  },
  {
    id: "admin",
    label: "Admin",
    sub: "Every signal, every score.",
    href: "/admin",
  },
];

export default function WelcomePage() {
  const router = useRouter();

  const pick = (role: Role, href: string) => {
    setRole(role);
    router.push(href);
  };

  return (
    <main className="min-h-screen flex flex-col bg-bg relative overflow-hidden">
      {/* Top frame */}
      <div className="px-6 py-5 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <ThreeSGMark size={32} />
          <span className="eyebrow">3SG · ENIT</span>
        </div>
        <span className="eyebrow-accent">Out of the Brief 2026</span>
      </div>

      {/* Hero */}
      <section className="flex-1 flex items-center justify-center px-6">
        <div className="w-full max-w-4xl text-center">
          <h1 className="display uppercase leading-[0.85] tracking-tight text-text-primary text-7xl md:text-9xl">
            <span className="block">Influ</span>
            <span className="relative inline-block">
              <span>Boost</span>
              <BrandSlash className="absolute left-[-4%] right-[-4%] top-[28%] w-[108%] h-[60%] pointer-events-none" />
            </span>
          </h1>

          <p className="mt-8 text-lg md:text-xl text-text-muted max-w-xl mx-auto">
            Scoring & matching for creators in the Maghreb.
          </p>
          <p className="mt-2 eyebrow">Four engines · One verdict</p>

          {/* Role cards */}
          <div className="mt-14 grid grid-cols-1 md:grid-cols-3 gap-3 text-left">
            {ROLES.map((r) => (
              <button
                key={r.id}
                onClick={() => pick(r.id, r.href)}
                className="card-3sg is-interactive p-5 group cursor-pointer"
              >
                <div className="text-base font-semibold text-text-primary group-hover:text-accent transition-colors">
                  {r.label}
                </div>
                <div className="mt-1 text-sm text-text-muted">{r.sub}</div>
                <div className="mt-6 eyebrow group-hover:text-accent transition-colors">
                  Continue →
                </div>
              </button>
            ))}
          </div>
        </div>
      </section>

      {/* Footer credit */}
      <div className="px-6 py-5 flex items-center justify-between">
        <span className="eyebrow">Built for 3SG · ENIT</span>
        <span className="eyebrow">Out of the Brief · 1–2 May 2026</span>
      </div>
    </main>
  );
}
