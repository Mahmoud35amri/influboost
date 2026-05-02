import clsx from "clsx";
import type { ReactNode } from "react";

type Accent = "default" | "magenta" | "yellow";

export function KpiCard({
  label,
  value,
  hint,
  accent = "default",
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  /**
   * Kept for backward compatibility — in the new design we don't tint the
   * whole card. We only show a subtle red underline when accent !== "default".
   */
  accent?: Accent;
}) {
  return (
    <div className="card-3sg p-5">
      <div className="eyebrow mb-3">{label}</div>
      <div
        className={clsx(
          "display text-4xl md:text-5xl text-text-primary leading-none",
          accent !== "default" && "kpi-underline inline-block"
        )}
      >
        {value}
      </div>
      {hint ? (
        <div className="mt-4 eyebrow text-text-muted">{hint}</div>
      ) : null}
    </div>
  );
}
