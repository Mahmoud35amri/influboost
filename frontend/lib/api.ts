/**
 * Typed fetcher to the FastAPI backend.
 * Set NEXT_PUBLIC_API_BASE in .env.local to override (default: http://localhost:8000).
 */

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

async function request<T>(
  path: string,
  init?: RequestInit
): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`API ${res.status} ${res.statusText}: ${text || path}`);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  get: <T = unknown>(path: string) => request<T>(path),
  post: <T = unknown>(path: string, body: unknown) =>
    request<T>(path, { method: "POST", body: JSON.stringify(body) }),
  patch: <T = unknown>(path: string, body: unknown) =>
    request<T>(path, { method: "PATCH", body: JSON.stringify(body) }),
};

// ─────────────────────────────────────────────────────────────────────
// Shared types
// ─────────────────────────────────────────────────────────────────────

export type Role = "influencer" | "brand" | "admin";

export type VerdictBlock = {
  label: string;
  text: string;
  score_band: "high" | "medium" | "low" | "unknown";
};

export type InfluencerSummary = {
  username: string;
  platform: string;
  full_name: string;
  niche: string;
  country: string;
  city: string;
  tier: string;
  followers: number;
  engagement_rate: number;
  fake_followers_ratio: number;
  overall_score: number;
  conversion_score: number;
  conversion_verdict: string;
  overall_verdict: string;
  hidden: boolean;
};

export type BrandSummary = {
  slug: string;
  brand_name: string;
  industry: string;
  target_country: string;
  campaign_goal: string;
  logo_url: string;
};

export type KpiSummary = {
  total_influencers: number;
  total_hidden: number;
  avg_overall: number;
  avg_conversion: number;
  sentiment_coverage: number;
  funnel_coverage: number;
  low_confidence_count: number;
  conversion_dist: Record<string, number>;
  niche_dist: Record<string, number>;
  country_dist: Record<string, number>;
  tier_dist: Record<string, number>;
};

// ─── Engine 3 result fields shared across roles ──────────────────────

export type ConfidenceLabel = "high" | "medium" | "low" | "unknown";

export type EngagementMeta = {
  basis?: "views" | "likes_comments" | "likes_comments_fallback";
  confidence?: ConfidenceLabel;
  rate_used?: number;
  organic_er?: number | null;
  total_er?: number;
  shares_lift?: number;
  tier?: string;
};

export type ConversionProvenance = {
  subscores?: Record<string, number | null>;
  sub_weights_effective?: Record<string, number>;
  fell_back?: string[];
  vocabulary_version?: string;
  lexicon_version?: string | null;
  complaint_ratio?: number | null;
  pre_risk_score?: number;
  risk_discount_applied?: number;
};

export type AudienceExample = {
  comment_id?: string;
  post_id?: string;
  text?: string;
  confidence?: number;
  source?: string;
};

export type AudienceExamples = {
  bufo?: AudienceExample[];
  mufo?: AudienceExample[];
  complaint?: AudienceExample[];
  lexicon_version?: string;
};

// Engine 4 — match outputs (T3.16: contributions, dropped_signals,
// risk_components, roi_confidence, weight_profile_used).

export type RiskComponents = {
  components?: Record<string, number>;
  effective_weights?: Record<string, number>;
  tier_penalty_applied?: boolean;
};

export type MatchRejection = {
  username?: string;
  kind: string;
  message: string;
  value?: unknown;
};

export type MatchResultBlock = {
  match: {
    brand_name: string;
    influencer_username: string;
    platform: string;
    match_score: number;
    predicted_roi: number;
    cultural_fit: number;
    risk_score: number;
    niche_fit: number;
    explanation: string;
    roi_confidence?: string;
  };
  dimensions: Record<string, number>;
  cosines: Record<string, number>;
  contributions: Record<string, number>;
  risk_components: RiskComponents;
  roi_tier: string;
  roi_confidence: "high" | "medium" | "low" | "unknown" | "";
  weight_profile_used: string;
  dropped_signals: string[];
};

export type MatchPair =
  | (MatchResultBlock & { rejected: false })
  | {
      match: null;
      dimensions: Record<string, number>;
      cosines?: Record<string, number>;
      contributions?: Record<string, number>;
      risk_components?: RiskComponents;
      roi_tier: string;
      roi_confidence?: string;
      weight_profile_used?: string;
      dropped_signals?: string[];
      rejected: true;
      reason?: string;
      rejection?: MatchRejection;
    };

export type BrandMatchesResponse = {
  results: MatchResultBlock[];
  total_evaluated: number;
  total_passed_filters: number;
  weight_profile_used: string | null;
  rejected: MatchRejection[];
};
