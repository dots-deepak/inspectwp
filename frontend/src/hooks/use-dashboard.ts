'use client'

import { useQueries, useQuery } from '@tanstack/react-query'
import { findings, scans, websites } from '@/services/api/resources'
import { queryKeys, STALE } from '@/services/api/queryKeys'
import type { Finding, ScorePayload, Website } from '@/types/api'

/**
 * Dashboard data — docs/05_FRONTEND/DASHBOARD.md §3.
 *
 * §3.1: "THE DASHBOARD COMPOSES, IT DOES NOT AGGREGATE." Each widget reads a documented
 * endpoint; nothing here derives a figure by summing several responses. README.md §10 gives the
 * reason: "assembling it from three client-side calls is how dashboards become slow and
 * inconsistent with reports."
 *
 * WHICH ENDPOINTS, AND WHY NOT THE DOCUMENTED ONES. `ROUTING.md` §93 assigns this page
 * `/projects/{id}/summary` and `/users/me/quotas`, neither of which was built — they are
 * carried-forward items from Step 6. What replaces them is the Security Score Engine's
 * `/websites/{id}/score`, which returns the score, grade, category breakdown, finding counts and
 * trend in ONE payload — every section the dashboard needs, from one documented endpoint.
 * Confirmed with the product owner and recorded in `ROADMAP.md`.
 *
 * THE SCORE QUERIES ARE PARALLEL AND INDEPENDENT. `useQueries` rather than a loop of `useQuery`
 * so a portfolio of eight websites issues eight concurrent requests, and one failing site
 * leaves the other seven rendered. A sequential chain would make the slowest site the page's
 * load time.
 */

export interface DashboardData {
  websites: Website[]
  /** `website_id` → its latest score payload. Absent while loading or on failure. */
  scoresByWebsite: Map<string, ScorePayload>
  openFindings: Finding[]
  /** The most recent completed scan across the portfolio, for "Recent improvements". */
  latestScanId: string | null
  loading: boolean
  websitesError: unknown
}

export function useDashboard(): DashboardData {
  const websitesQuery = useQuery({
    queryKey: queryKeys.websites.list({ limit: 50 }),
    queryFn: () => websites.list({ limit: 50 }),
  })

  const rows = websitesQuery.data?.data ?? []

  /**
   * A score per website, but ONLY for websites that have been scanned.
   *
   * A never-scanned website has `latest_scan_id: null`, and asking for its score would spend a
   * request to be told what the list response already said. DASHBOARD.md §5.4 excludes
   * never-scanned websites from the portfolio average for the same reason — they have not been
   * measured, and including them as zero "would show a portfolio as critically insecure when it
   * is merely incompletely onboarded".
   */
  const scanned = rows.filter((row) => row.latest_scan_id !== null)

  const scoreQueries = useQueries({
    queries: scanned.map((row) => ({
      queryKey: queryKeys.websites.score(row.website_id),
      queryFn: () => websites.score(row.website_id),
      staleTime: STALE.default,
    })),
  })

  const scoresByWebsite = new Map<string, ScorePayload>()
  scanned.forEach((row, index) => {
    const payload = scoreQueries[index]?.data
    if (payload) scoresByWebsite.set(row.website_id, payload)
  })

  /**
   * Open findings across the portfolio.
   *
   * `is_open=true` IS THE SERVER'S DEFINITION, not a client-side filter over statuses.
   * FILTERING_AND_SORTING.md §5.4.2: "A client hardcoding four status values would silently
   * break when a fifth open state is introduced."
   *
   * The default sort is `severity,-detected_at`, so the first rows are the ones a user should
   * act on — DASHBOARD.md's "Recent findings" section wants exactly that ordering.
   */
  const findingsQuery = useQuery({
    queryKey: queryKeys.findings.list({ is_open: true, limit: 8 }),
    queryFn: () => findings.list({ is_open: true, limit: 8 }),
  })

  /** The newest completed scan, for the comparison that drives "Recent improvements". */
  const recentScansQuery = useQuery({
    queryKey: queryKeys.scans.list({ scan_status: 'completed', limit: 1 }),
    queryFn: () => scans.list({ scan_status: 'completed', limit: 1, sort: '-completed_at' }),
  })

  return {
    websites: rows,
    scoresByWebsite,
    openFindings: findingsQuery.data?.data ?? [],
    latestScanId: recentScansQuery.data?.data[0]?.scan_id ?? null,
    loading: websitesQuery.isLoading,
    websitesError: websitesQuery.error,
  }
}

/**
 * The portfolio score — an UNWEIGHTED mean of the websites that have been scanned.
 *
 * DASHBOARD.md §5.3 and `projects.md` §9.5 both require this, and §9.5 says why weighting is
 * refused: "Weighting by traffic or importance would require data InspectWP does not have, and
 * an invented weighting would misrepresent risk."
 *
 * §5.3 adds that the interface must SAY it is unweighted, which the card's caption does.
 *
 * RETURNS `null` FOR AN EMPTY PORTFOLIO, never 0. A user with no scanned websites has no score,
 * and rendering zero would present an empty account as the least secure one.
 */
export function portfolioScore(scores: Map<string, ScorePayload>): {
  score: number | null
  counted: number
} {
  const values = [...scores.values()]
    .map((payload) => payload.score.security_score)
    .filter((value): value is number => value !== null)

  if (values.length === 0) return { score: null, counted: 0 }

  const total = values.reduce((sum, value) => sum + value, 0)
  // Half-up, matching the backend's own rounding so the dashboard and the API agree.
  return { score: Math.floor(total / values.length + 0.5), counted: values.length }
}

/** Sum the severity counts across the portfolio. */
export function portfolioSeverities(scores: Map<string, ScorePayload>) {
  const totals = { critical: 0, high: 0, medium: 0, low: 0, info: 0, total: 0 }
  for (const payload of scores.values()) {
    totals.critical += payload.findings.critical ?? 0
    totals.high += payload.findings.high ?? 0
    totals.medium += payload.findings.medium ?? 0
    totals.low += payload.findings.low ?? 0
    totals.info += payload.findings.info ?? 0
    totals.total += payload.findings.total ?? 0
  }
  return totals
}

/**
 * Merge the per-website category breakdowns into one portfolio view.
 *
 * A CATEGORY IS ASSESSED IF ANY WEBSITE ASSESSED IT, and its score is the mean over the
 * websites that did. Averaging a category across sites that never checked it would drag the
 * figure toward a number nobody measured — the same error as including never-scanned websites
 * in the portfolio average.
 */
export function portfolioCategories(scores: Map<string, ScorePayload>) {
  const buckets = new Map<
    string,
    { total: number; count: number; findings: number; weight: number; worst: string | null }
  >()

  for (const payload of scores.values()) {
    for (const row of payload.category_scores) {
      const bucket = buckets.get(row.category) ?? {
        total: 0,
        count: 0,
        findings: 0,
        weight: 0,
        worst: null,
      }
      bucket.findings += row.findings ?? 0
      if (row.assessed && row.score !== null) {
        bucket.total += row.score
        bucket.count += 1
        bucket.weight = row.weight ?? bucket.weight
        if (row.worst_severity && !bucket.worst) bucket.worst = row.worst_severity
      }
      buckets.set(row.category, bucket)
    }
  }

  return [...buckets.entries()].map(([category, bucket]) => ({
    category,
    score: bucket.count > 0 ? Math.floor(bucket.total / bucket.count + 0.5) : null,
    weight: bucket.weight,
    effective_weight: null,
    findings: bucket.findings,
    penalty: null,
    assessed: bucket.count > 0,
    worst_severity: bucket.worst,
  }))
}
