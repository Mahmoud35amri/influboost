import Link from "next/link";
import type { Role } from "@/lib/api";

/**
 * App chrome for dashboard / detail screens.
 * Neutral by design — keeps brand expression on the welcome surface.
 */
export function TopBar({
  role,
  back,
}: {
  role: Role | "admin" | "influencer" | "brand";
  back?: { href: string; label: string };
}) {
  return (
    <div className="border-b border-border bg-bg/80 backdrop-blur supports-[backdrop-filter]:bg-bg/60 sticky top-0 z-30">
      <div className="max-w-7xl mx-auto px-6 h-12 flex items-center justify-between">
        <div className="flex items-center gap-4">
          <Link
            href="/"
            className="display text-sm tracking-tight uppercase hover:text-accent transition-colors"
          >
            Influ<span className="text-accent">Boost</span>
          </Link>
          {back && (
            <>
              <span className="text-text-faint text-xs">/</span>
              <Link
                href={back.href}
                className="eyebrow hover:text-accent transition-colors"
              >
                ← {back.label}
              </Link>
            </>
          )}
        </div>
        <div className="flex items-center gap-3">
          <span className="pill capitalize">{role}</span>
          <span className="eyebrow hidden sm:inline">powered by 3SG</span>
        </div>
      </div>
    </div>
  );
}
