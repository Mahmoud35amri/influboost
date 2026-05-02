type Item = { label: string; value: number };

/**
 * Stacked vertical list of horizontal bars.
 * Public API kept identical to the original component so existing call
 * sites (admin detail, brand detail) work unchanged. Visuals restyled
 * to the new design system: hairline track, mono numerals, eyebrow labels.
 */
export function HBar({
  items,
  total,
  formatValue,
  color = "var(--color-accent)",
  emptyLabel = "No data",
}: {
  items: Item[];
  total?: number;
  formatValue?: (v: number) => string;
  color?: string;
  emptyLabel?: string;
}) {
  if (!items.length) {
    return <div className="eyebrow py-6 text-center">{emptyLabel}</div>;
  }
  const max = total ?? Math.max(...items.map((i) => i.value), 0.0001);
  const fmt =
    formatValue ??
    ((v: number) => (v <= 1 ? `${(v * 100).toFixed(0)}%` : v.toLocaleString()));

  return (
    <div className="space-y-3">
      {items.map((it) => {
        const pct = Math.max(0, Math.min(1, it.value / max)) * 100;
        return (
          <div key={it.label}>
            <div className="flex justify-between items-baseline mb-1.5">
              <span className="text-sm text-text-primary capitalize">
                {it.label}
              </span>
              <span className="mono text-xs text-text-muted">{fmt(it.value)}</span>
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
