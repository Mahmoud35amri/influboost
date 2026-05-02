"use client";

import {
  PieChart,
  Pie,
  Cell,
  Tooltip,
  ResponsiveContainer,
  RadarChart,
  PolarGrid,
  PolarAngleAxis,
  PolarRadiusAxis,
  Radar,
} from "recharts";

const NEUTRAL_PALETTE = [
  "var(--color-accent)",
  "#A8AEBD",
  "#6C7384",
  "#353945",
  "#24272F",
  "#F5B544",
];

/**
 * Half-ring donut for verdict mix. Center label = total. Single accent + grays.
 */
export function VerdictPie({ data }: { data: Record<string, number> }) {
  const entries = Object.entries(data || {});
  const total = entries.reduce((a, [, v]) => a + v, 0);
  const chartData = entries.map(([name, value]) => ({ name, value }));

  if (!entries.length) {
    return <div className="h-44 flex items-center justify-center eyebrow">No data</div>;
  }

  return (
    <div className="relative h-48">
      <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          <Pie
            data={chartData}
            dataKey="value"
            nameKey="name"
            cx="50%"
            cy="85%"
            startAngle={180}
            endAngle={0}
            innerRadius="85%"
            outerRadius="135%"
            paddingAngle={2}
            stroke="none"
          >
            {chartData.map((_, i) => (
              <Cell key={i} fill={NEUTRAL_PALETTE[i % NEUTRAL_PALETTE.length]} />
            ))}
          </Pie>
          <Tooltip cursor={{ fill: "transparent" }} />
        </PieChart>
      </ResponsiveContainer>
      <div className="absolute inset-x-0 bottom-2 text-center pointer-events-none">
        <div className="display text-3xl text-text-primary leading-none">{total}</div>
        <div className="eyebrow mt-1">total</div>
      </div>
      <div className="mt-1 flex flex-wrap justify-center gap-x-4 gap-y-1">
        {chartData.map((d, i) => (
          <span key={d.name} className="flex items-center gap-1.5 eyebrow">
            <span
              className="inline-block w-2 h-2"
              style={{ background: NEUTRAL_PALETTE[i % NEUTRAL_PALETTE.length] }}
            />
            {d.name} · <span className="mono text-text-muted">{d.value}</span>
          </span>
        ))}
      </div>
    </div>
  );
}

export function CategoryBar({
  data,
  color = "var(--color-accent)",
  limit = 8,
}: {
  data: Record<string, number>;
  color?: string;
  limit?: number;
}) {
  const entries = Object.entries(data || {})
    .sort((a, b) => b[1] - a[1])
    .slice(0, limit);
  const max = entries.reduce((m, [, v]) => Math.max(m, v), 0);
  if (!entries.length) return <div className="eyebrow py-6">No data</div>;
  return (
    <div className="space-y-3">
      {entries.map(([k, v]) => {
        const pct = max > 0 ? (v / max) * 100 : 0;
        return (
          <div key={k}>
            <div className="flex justify-between items-baseline mb-1.5">
              <span className="text-sm text-text-primary capitalize">{k || "—"}</span>
              <span className="mono text-xs text-text-muted">{v.toLocaleString()}</span>
            </div>
            <div className="h-1 bg-border overflow-hidden">
              <div
                className="h-full transition-[width] duration-500 ease-out"
                style={{ width: `${pct}%`, background: color }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

/**
 * Engine 4 — 5-axis radar of demographic + niche cosines.
 * `dimensions` is the `cosines` map from the match-result block (each value 0..1).
 * Radar values render at scale 0..100 for visual punch.
 */
export function MatchRadar({
  cosines,
  height = 220,
}: {
  cosines: Record<string, number>;
  height?: number;
}) {
  const ORDER: Array<{ key: string; label: string }> = [
    { key: "industry", label: "Niche" },
    { key: "country", label: "Country" },
    { key: "audience_age", label: "Age" },
    { key: "audience_gender", label: "Gender" },
    { key: "audience_country", label: "Audience" },
  ];
  const data = ORDER.map((o) => ({
    axis: o.label,
    value: Math.round(((cosines?.[o.key] ?? 0) as number) * 100),
  }));
  const allZero = data.every((d) => d.value === 0);
  if (allZero) {
    return (
      <div className="eyebrow py-8 text-center" style={{ height }}>
        No cosine signal yet
      </div>
    );
  }
  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer width="100%" height="100%">
        <RadarChart data={data} outerRadius="70%">
          <PolarGrid stroke="var(--color-border)" />
          <PolarAngleAxis
            dataKey="axis"
            tick={{ fill: "var(--color-text-muted)", fontSize: 11 }}
          />
          <PolarRadiusAxis
            angle={90}
            domain={[0, 100]}
            tick={{ fill: "var(--color-text-faint)", fontSize: 10 }}
            stroke="var(--color-border)"
          />
          <Radar
            dataKey="value"
            stroke="var(--color-accent)"
            fill="var(--color-accent)"
            fillOpacity={0.25}
          />
          <Tooltip
            contentStyle={{
              background: "var(--color-surface-2)",
              border: "1px solid var(--color-border)",
              fontSize: 12,
            }}
          />
        </RadarChart>
      </ResponsiveContainer>
    </div>
  );
}

/**
 * Tiny donut. Backward compatible:
 *   <MiniDonut data={{en:0.4,fr:0.6}} />
 *   <MiniDonut data={...} height={140} />
 */
export function MiniDonut({
  data,
  size = 96,
  height,
}: {
  data: Record<string, number>;
  size?: number;
  height?: number;
}) {
  const entries = Object.entries(data || {});
  if (!entries.length) return <div className="eyebrow">No data</div>;
  const chartData = entries.map(([name, value]) => ({ name, value }));
  const dim = height ?? size;

  return (
    <div className="flex items-center gap-4">
      <div style={{ width: dim, height: dim, flexShrink: 0 }}>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={chartData}
              dataKey="value"
              nameKey="name"
              innerRadius="60%"
              outerRadius="100%"
              paddingAngle={2}
              stroke="none"
            >
              {chartData.map((_, i) => (
                <Cell key={i} fill={NEUTRAL_PALETTE[i % NEUTRAL_PALETTE.length]} />
              ))}
            </Pie>
            <Tooltip />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <div className="flex flex-col gap-1 min-w-0">
        {chartData.map((d, i) => (
          <div key={d.name} className="flex items-center gap-2 eyebrow">
            <span
              className="inline-block w-2 h-2 flex-shrink-0"
              style={{ background: NEUTRAL_PALETTE[i % NEUTRAL_PALETTE.length] }}
            />
            <span className="truncate">{d.name}</span>
            <span className="mono text-text-muted ml-auto">
              {typeof d.value === "number" && d.value <= 1
                ? `${(d.value * 100).toFixed(0)}%`
                : d.value}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
