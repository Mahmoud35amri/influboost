export function formatFollowers(n: number | null | undefined): string {
  if (!n || n <= 0) return "0";
  if (n >= 1_000_000_000) return `${(n / 1_000_000_000).toFixed(1)}B`;
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(n);
}

export function formatPercent(
  n: number | null | undefined,
  digits = 1,
  options: { fromRatio?: boolean } = {}
): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  const v = options.fromRatio ? n * 100 : n;
  return `${v.toFixed(digits)}%`;
}

export function formatScore(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return String(Math.round(n));
}

export function authenticPct(fakeRatio: number | null | undefined): string {
  if (fakeRatio === null || fakeRatio === undefined || Number.isNaN(fakeRatio)) {
    return "—";
  }
  const clamped = Math.max(0, Math.min(1, fakeRatio));
  return `${((1 - clamped) * 100).toFixed(1)}%`;
}

export function bandFromScore(
  n: number | null | undefined
): "high" | "medium" | "low" | "unknown" {
  if (n === null || n === undefined || Number.isNaN(n)) return "unknown";
  if (n >= 70) return "high";
  if (n >= 50) return "medium";
  return "low";
}
