import clsx from "clsx";

type Band = "high" | "medium" | "low" | "unknown";
type Size = "sm" | "md" | "lg";

const BAND_COLOR: Record<Band, string> = {
  high: "var(--color-success)",
  medium: "var(--color-warning)",
  low: "var(--color-danger)",
  unknown: "var(--color-text-faint)",
};

const SIZE: Record<Size, { box: number; stroke: number; num: string; lbl: string }> = {
  sm: { box: 64, stroke: 4, num: "text-base", lbl: "text-[9px]" },
  md: { box: 120, stroke: 5, num: "text-2xl", lbl: "text-[10px]" },
  lg: { box: 180, stroke: 6, num: "text-5xl", lbl: "text-[11px]" },
};

/**
 * Half-ring score gauge: hairline track, single-color stroke colored by band.
 * Big mono numeral in the center, small-caps label below.
 */
export function ScoreGauge({
  value,
  label,
  band = "unknown",
  size = "md",
  caption,
}: {
  value: number | null | undefined;
  label?: string;
  band?: Band;
  size?: Size;
  caption?: string;
}) {
  const cfg = SIZE[size];
  const w = cfg.box;
  const h = Math.round(w * 0.62);
  const cx = w / 2;
  const cy = w / 2;
  const r = (w - cfg.stroke * 2) / 2;
  const start = `M ${cx - r} ${cy}`;
  const end = `A ${r} ${r} 0 0 1 ${cx + r} ${cy}`;
  const arcLen = Math.PI * r;
  const v = typeof value === "number" && !Number.isNaN(value) ? Math.max(0, Math.min(100, value)) : null;
  const dash = v === null ? 0 : (v / 100) * arcLen;

  return (
    <div className="inline-flex flex-col items-center text-center">
      <div className="relative" style={{ width: w, height: h + 8 }}>
        <svg viewBox={`0 0 ${w} ${h + 4}`} width={w} height={h + 4}>
          <path
            d={`${start} ${end}`}
            fill="none"
            stroke="var(--color-border)"
            strokeWidth={cfg.stroke}
            strokeLinecap="butt"
          />
          {v !== null && (
            <path
              d={`${start} ${end}`}
              fill="none"
              stroke={BAND_COLOR[band]}
              strokeWidth={cfg.stroke}
              strokeLinecap="butt"
              strokeDasharray={`${dash} ${arcLen}`}
              style={{ transition: "stroke-dasharray 600ms ease" }}
            />
          )}
        </svg>
        <div
          className={clsx(
            "absolute inset-x-0 bottom-0 flex items-end justify-center mono text-text-primary leading-none",
            cfg.num
          )}
          style={{ paddingBottom: cfg.stroke + 2 }}
        >
          {v === null ? "—" : Math.round(v)}
        </div>
      </div>
      {label && (
        <div className={clsx("eyebrow mt-2", cfg.lbl)}>{label}</div>
      )}
      {caption && (
        <p className="mt-2 text-xs text-text-muted leading-relaxed max-w-[14rem]">
          {caption}
        </p>
      )}
    </div>
  );
}
