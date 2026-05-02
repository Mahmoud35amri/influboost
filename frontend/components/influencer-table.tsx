"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { api, type InfluencerSummary } from "@/lib/api";
import { authenticPct, formatFollowers, bandFromScore } from "@/lib/format";
import { VerdictBadge } from "./verdict-badge";

type SortKey =
  | "username"
  | "tier"
  | "overall_score"
  | "conversion_score"
  | "niche"
  | "followers";

const TIER_RANK: Record<string, number> = {
  nano: 1, micro: 2, mid: 3, macro: 4, mega: 5,
};

export function InfluencerTable({
  rows,
  onChange,
}: {
  rows: InfluencerSummary[];
  onChange: () => void;
}) {
  const [filter, setFilter] = useState("");
  const [tierFilter, setTierFilter] = useState<string>("all");
  const [showHidden, setShowHidden] = useState(true);
  const [sortKey, setSortKey] = useState<SortKey>("conversion_score");
  const [asc, setAsc] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);

  const tiers = useMemo(() => {
    const set = new Set<string>();
    rows.forEach((r) => r.tier && set.add(r.tier.toLowerCase()));
    return ["all", ...Array.from(set).sort((a, b) => (TIER_RANK[a] ?? 99) - (TIER_RANK[b] ?? 99))];
  }, [rows]);

  const sorted = useMemo(() => {
    const f = filter.trim().toLowerCase();
    let r = rows;
    if (!showHidden) r = r.filter((x) => !x.hidden);
    if (tierFilter !== "all") r = r.filter((x) => (x.tier || "").toLowerCase() === tierFilter);
    if (f) {
      r = r.filter(
        (x) =>
          x.username.toLowerCase().includes(f) ||
          (x.niche || "").toLowerCase().includes(f) ||
          (x.country || "").toLowerCase().includes(f)
      );
    }
    return [...r].sort((a, b) => {
      const va = a[sortKey] as number | string;
      const vb = b[sortKey] as number | string;
      if (typeof va === "number" && typeof vb === "number") {
        return asc ? va - vb : vb - va;
      }
      return asc
        ? String(va).localeCompare(String(vb))
        : String(vb).localeCompare(String(va));
    });
  }, [rows, filter, tierFilter, showHidden, sortKey, asc]);

  const toggle = async (username: string, hidden: boolean) => {
    setBusy(username);
    try {
      await api.patch("/api/admin/visibility", { username, hidden: !hidden });
      onChange();
    } finally {
      setBusy(null);
    }
  };

  const setSort = (k: SortKey) => {
    if (sortKey === k) setAsc(!asc);
    else { setSortKey(k); setAsc(false); }
  };

  return (
    <div>
      {/* Filter bar */}
      <div className="flex flex-wrap items-center gap-3 mb-4">
        <input
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          placeholder="Search @username, niche, country…"
          className="px-3 py-2 text-sm w-72"
        />
        <div className="seg">
          {tiers.map((t) => (
            <button
              key={t}
              data-active={tierFilter === t}
              onClick={() => setTierFilter(t)}
            >
              {t}
            </button>
          ))}
        </div>
        <label className="flex items-center gap-2 eyebrow cursor-pointer ml-auto">
          <input
            type="checkbox"
            checked={showHidden}
            onChange={(e) => setShowHidden(e.target.checked)}
            className="!w-4 !h-4 !p-0"
          />
          Show hidden
        </label>
        <span className="eyebrow">
          {sorted.length}/{rows.length}
        </span>
      </div>

      <div className="card-3sg overflow-x-auto">
        <table className="tbl">
          <thead>
            <tr>
              {([
                ["username", "Creator"],
                ["niche", "Niche"],
                ["tier", "Tier"],
                ["followers", "Reach"],
                ["overall_score", "Health"],
                ["conversion_score", "Conv."],
              ] as Array<[SortKey, string]>).map(([k, l]) => (
                <th
                  key={k}
                  onClick={() => setSort(k)}
                  className="cursor-pointer hover:text-accent transition-colors"
                >
                  {l}
                  {sortKey === k && (
                    <span className="ml-1 text-accent">{asc ? "↑" : "↓"}</span>
                  )}
                </th>
              ))}
              <th>Authentic</th>
              <th>Verdict</th>
              <th className="!text-right">Visibility</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((r) => {
              const overallBand = bandFromScore(r.overall_score);
              const convBand = bandFromScore(r.conversion_score);
              return (
                <tr key={r.username} className={r.hidden ? "opacity-50" : ""}>
                  <td>
                    <Link
                      href={`/admin/influencers/${r.username}`}
                      className="flex items-center gap-3 hover:text-accent transition-colors"
                    >
                      <span
                        className="w-7 h-7 inline-flex items-center justify-center bg-surface-2 border border-border display text-sm"
                      >
                        {r.username.slice(0, 1).toUpperCase()}
                      </span>
                      <span>@{r.username}</span>
                    </Link>
                  </td>
                  <td className="capitalize text-text-muted">{r.niche || "—"}</td>
                  <td>
                    <span className="pill capitalize">{r.tier || "—"}</span>
                  </td>
                  <td className="mono text-text-muted">{formatFollowers(r.followers)}</td>
                  <td>
                    <div className="flex items-center gap-2">
                      <span className={`pill-dot ${overallBand}`} />
                      <span className="mono">{r.overall_score.toFixed(1)}</span>
                    </div>
                  </td>
                  <td>
                    <div className="flex items-center gap-2">
                      <span className={`pill-dot ${convBand}`} />
                      <span className="mono">{r.conversion_score.toFixed(1)}</span>
                    </div>
                  </td>
                  <td className="mono text-text-muted">
                    {authenticPct(r.fake_followers_ratio)}
                  </td>
                  <td>
                    <VerdictBadge
                      label={r.conversion_verdict || "—"}
                      band={convBand}
                    />
                  </td>
                  <td className="text-right">
                    <button
                      onClick={() => toggle(r.username, r.hidden)}
                      disabled={busy === r.username}
                      className={`pill ${
                        r.hidden ? "verdict-low" : ""
                      } cursor-pointer hover:border-accent hover:text-accent transition-colors disabled:opacity-50`}
                    >
                      {r.hidden ? "Hidden" : "Visible"}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
