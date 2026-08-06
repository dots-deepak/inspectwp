/**
 * Query keys — docs/05_FRONTEND/STATE_MANAGEMENT.md §4.
 *
 * ONE PLACE, HIERARCHICAL, AND `as const`.
 *
 * Hierarchy is what makes invalidation precise. `['findings']` invalidates every findings
 * query; `['findings', 'detail', id]` invalidates one. A flat scheme forces a choice between
 * invalidating too much — refetching a fifty-row list because one finding changed status —
 * and invalidating too little, which leaves a stale list beside a fresh detail view.
 *
 * `as const` is what makes a typo a compile error rather than a permanent cache miss. A
 * mistyped string key silently creates a second cache entry that nothing ever invalidates,
 * and the symptom is data that never updates on one screen.
 *
 * FILTERS ARE TYPED `object`, NOT `Record<string, unknown>`. An interface like
 * `FindingFilters` has no index signature, so it is not assignable to a `Record` — and the
 * only thing a query key needs is to be serialisable. Requiring `Record` would force every
 * call site to spread its typed filter object into an untyped one, which throws away the
 * typing that made the filters worth declaring.
 *
 * The filter object is PART of the key: §4 notes that `findings.list(filters)` makes each
 * filter combination a distinct entry, so changing severity from `high` to `critical` fetches
 * and changing back is served from cache.
 */

export const queryKeys = {
  auth: {
    session: ['auth', 'session'] as const,
    sessions: ['auth', 'sessions'] as const,
  },
  users: {
    me: ['users', 'me'] as const,
  },
  profile: {
    detail: ['profile'] as const,
  },
  projects: {
    all: ['projects'] as const,
    list: (filters?: object) => ['projects', 'list', filters ?? {}] as const,
    detail: (id: string) => ['projects', 'detail', id] as const,
    score: (id: string) => ['projects', 'detail', id, 'score'] as const,
  },
  websites: {
    all: ['websites'] as const,
    list: (filters?: object) => ['websites', 'list', filters ?? {}] as const,
    detail: (id: string) => ['websites', 'detail', id] as const,
    score: (id: string) => ['websites', 'detail', id, 'score'] as const,
    verification: (id: string) => ['websites', 'detail', id, 'verification'] as const,
  },
  scans: {
    all: ['scans'] as const,
    list: (filters?: object) => ['scans', 'list', filters ?? {}] as const,
    detail: (id: string) => ['scans', 'detail', id] as const,
    status: (id: string) => ['scans', 'detail', id, 'status'] as const,
    score: (id: string) => ['scans', 'detail', id, 'score'] as const,
    comparison: (id: string, against?: string) =>
      ['scans', 'detail', id, 'comparison', against ?? 'previous'] as const,
  },
  findings: {
    all: ['findings'] as const,
    list: (filters?: object) => ['findings', 'list', filters ?? {}] as const,
    detail: (id: string) => ['findings', 'detail', id] as const,
    evidence: (id: string) => ['findings', 'detail', id, 'evidence'] as const,
  },
  /**
   * The public catalog and Knowledge Base.
   *
   * NOT NAMESPACED UNDER A USER, because these resources have no ownership dimension at all —
   * `knowledge_base.md` §62. Every other key here is implicitly scoped to the signed-in user by
   * the token the request carries; these are the same bytes for everyone, which is also why
   * `STALE.reference` is the right policy for them.
   */
  catalog: {
    all: ['catalog'] as const,
    checks: ['catalog', 'checks'] as const,
    check: (ruleId: string) => ['catalog', 'checks', ruleId] as const,
    categories: ['catalog', 'categories'] as const,
  },
  knowledgeBase: {
    all: ['knowledge-base'] as const,
    list: ['knowledge-base', 'list'] as const,
    detail: (kbId: string) => ['knowledge-base', 'detail', kbId] as const,
    versions: (kbId: string) => ['knowledge-base', 'detail', kbId, 'versions'] as const,
  },
} as const

/**
 * Per-resource cache policy — STATE_MANAGEMENT.md §5.
 *
 * `staleTime: Infinity` ON COMPLETED SCANS AND EVIDENCE IS NOT AN OPTIMISATION GUESS. §5:
 * it "is a direct consequence of the API contract". `ADR-010` makes a completed scan
 * immutable and `finding_instances.md` §5 makes captured evidence immutable — data that
 * cannot change does not need revalidating, and refetching it spends a request to receive
 * the identical bytes.
 *
 * The default 30s comes from §5's reasoning: "Security data changes when a scan completes,
 * which is a discrete event the interface already knows about." The interface invalidates on
 * that event, so polling for it would be redundant.
 */
export const STALE = {
  /** The default. */
  default: 30_000,
  /** Immutable by contract — a completed scan, its findings, its evidence. */
  immutable: Number.POSITIVE_INFINITY,
  /** A running scan's progress. WEBSITE_PAGE.md §7 polls at 2s. */
  progress: 0,
  /** Reference data that changes on a release, not on a scan. */
  reference: 5 * 60_000,
} as const

export const POLL_INTERVAL_MS = 2_000
