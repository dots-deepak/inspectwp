import type {
  Article,
  ArticleSummary,
  CategorySummary,
  Collection,
  ComparisonPayload,
  CurrentUser,
  EvidenceResponse,
  Finding,
  LoginResponse,
  Profile,
  ProfilePatch,
  ProfileResetRequest,
  Project,
  ProjectScorePayload,
  Scan,
  ScanProgress,
  ScorePayload,
  SecurityCheck,
  VerificationState,
  VersionCollection,
  Website,
} from '@/types/api'
import { api } from './client'

/**
 * The API surface, one function per documented endpoint.
 *
 * WHY A FLAT FUNCTION LIST RATHER THAN A CLIENT CLASS PER RESOURCE. Each function is a
 * one-line statement of a documented endpoint, so the mapping to `docs/04_API/` is legible
 * at a glance and a missing endpoint is a missing line. A class would add a layer whose only
 * content is `this.http`.
 *
 * EVERY PATH HERE EXISTS IN THE RUNNING API. Four endpoints that `ROUTING.md` §93 assigns to
 * these screens were never built — `/projects/{id}/summary`, `/websites/{id}/overview`,
 * `/scans/{id}/summary`, `/users/me/quotas` — and they are deliberately absent below rather
 * than present and failing. README.md §3.1 and §10 forbid the alternative of assembling their
 * payloads client-side: "assembling it from three client-side calls is how dashboards become
 * slow and inconsistent with reports."
 *
 * What replaces them is the score API, which returns the same information the screens need:
 * `/websites/{id}/score` carries the score, grade, category breakdown, finding counts and
 * trend in one payload. Recorded in `ROADMAP.md`.
 */

/* ── Auth — docs/04_API/AUTHENTICATION.md ──────────────────────────── */

export const auth = {
  login: (email: string, password: string) =>
    api.post<LoginResponse>('/auth/login', { email, password }, { anonymous: true }),

  register: (input: {
    email: string
    password: string
    display_name: string
    accepted_terms: boolean
  }) => api.post<LoginResponse>('/auth/register', input, { anonymous: true }),

  logout: () => api.post<void>('/auth/logout'),

  me: () => api.get<CurrentUser>('/auth/me'),

  /**
   * Request a password reset.
   *
   * THE ENDPOINT DOES NOT EXIST YET. `AUTH_FLOW.md` §507 specifies
   * `POST /auth/password/forgot`, and Step 5 carried the whole `/auth/password/*` flow
   * forward — the running API exposes login, logout, logout-all, me, refresh and register
   * and nothing else.
   *
   * It is written against the DOCUMENTED path so that the page is complete the day the
   * endpoint ships. Until then the call returns 404, and the form surfaces that honestly
   * rather than showing a success message for an email that was never sent — which in an
   * account-recovery flow would leave a locked-out user waiting for nothing.
   */
  requestPasswordReset: (email: string) =>
    api.post<void>('/auth/password/forgot', { email }, { anonymous: true }),
}

/* ── Users and profile ─────────────────────────────────────────────── */

export const users = {
  me: () => api.get<CurrentUser>('/auth/me'),
}

/**
 * `/profile` — docs/04_API/profile.md.
 *
 * A SINGLETON WITH NO IDENTIFIER. `API_GUIDELINES.md` §91: it "always resolves to
 * the authenticated user's profile and takes no identifier", so there is no id to
 * pass and no other user's profile to reach.
 *
 * `update` TAKES A DEEP-PARTIAL, NOT A `Partial<Profile>`. §6.2 merges at the
 * field level within each supplied group: a group sent with one field filled in
 * leaves the rest of that group alone. `Partial<Profile>` would have typed a whole
 * group as required once named, which is the one shape that overwrites data.
 */
export const profile = {
  get: () => api.get<Profile>('/profile'),

  update: (patch: ProfilePatch) => api.patch<Profile>('/profile', patch),

  /** §7 — omit `groups` to reset everything except identity (§423). */
  reset: (groups?: ProfileResetRequest['groups']) =>
    api.post<Profile>('/profile/reset', groups ? { groups } : {}),
}

/* ── Projects — docs/04_API/projects.md ────────────────────────────── */

export const projects = {
  list: (params?: { limit?: number; cursor?: string; status?: string }) =>
    api.get<Collection<Project>>('/projects', { query: params }),

  get: (id: string) => api.get<Project>(`/projects/${id}`),

  create: (input: { project_name: string; description?: string }) =>
    api.post<Project>('/projects', input),

  /** The Security Score Engine's portfolio aggregate — `projects.md` §9.3's `security`. */
  score: (id: string) => api.get<ProjectScorePayload>(`/projects/${id}/score`),
}

/* ── Websites — docs/04_API/websites.md ───────────────────────────── */

export const websites = {
  list: (params?: { limit?: number; cursor?: string; project_id?: string; q?: string }) =>
    api.get<Collection<Website>>('/websites', { query: params }),

  get: (id: string) => api.get<Website>(`/websites/${id}`),

  create: (input: { project_id: string; website_name: string; primary_url: string }) =>
    api.post<Website>('/websites', input),

  /** Score, grade, category breakdown, finding counts and trend — one request. */
  score: (id: string) => api.get<ScorePayload>(`/websites/${id}/score`),

  verification: (id: string) => api.get<VerificationState>(`/websites/${id}/verification`),

  startVerification: (id: string, method: string) =>
    api.post<VerificationState>(`/websites/${id}/verification`, { verification_method: method }),

  checkVerification: (id: string) =>
    api.post<VerificationState>(`/websites/${id}/verification/check`),
}

/* ── Scans — docs/04_API/scans.md ─────────────────────────────────── */

export const scans = {
  list: (params?: {
    limit?: number
    cursor?: string
    website_id?: string
    project_id?: string
    scan_status?: string
    sort?: string
  }) => api.get<Collection<Scan>>('/scans', { query: params }),

  get: (id: string) => api.get<Scan>(`/scans/${id}`),

  /** `202 Accepted` — the scan is created, the work has not been performed. */
  create: (input: { website_id: string; scan_type?: string; source_scan_id?: string }) =>
    api.post<Scan>('/scans', input),

  cancel: (id: string) => api.post<Scan>(`/scans/${id}/cancel`),

  /** Polled at 2s while a scan runs; stops on `is_terminal` — scans.md §6.4. */
  status: (id: string) => api.get<ScanProgress>(`/scans/${id}/status`),

  score: (id: string) => api.get<ScorePayload>(`/scans/${id}/score`),

  /** `against` defaults server-side to the previous completed scan — scans.md §11.2. */
  comparison: (id: string, against?: string) =>
    api.get<ComparisonPayload>(`/scans/${id}/comparison`, { query: { against } }),

  findings: (id: string, params?: { limit?: number; cursor?: string; 'severity[gte]'?: string }) =>
    api.get<Collection<Finding>>(`/scans/${id}/findings`, { query: params }),
}

/* ── Findings — docs/04_API/findings.md ───────────────────────────── */

export interface FindingFilters {
  website_id?: string
  project_id?: string
  scan_session_id?: string
  severity?: string
  'severity[gte]'?: string
  status?: string
  category?: string
  rule_id?: string
  is_open?: boolean
  q?: string
  sort?: string
  limit?: number
  cursor?: string
  include_history?: boolean
}

export const findings = {
  list: (filters?: FindingFilters) =>
    api.get<Collection<Finding>>('/findings', { query: filters as never }),

  get: (id: string, expand?: 'evidence') =>
    api.get<Finding>(`/findings/${id}`, { query: { expand } }),

  /**
   * The full evidence object — a SEPARATE request by design.
   *
   * `findings.md` §6 makes evidence its own endpoint "precisely so fifty table rows do not
   * each carry a full evidence object". The query is gated on the detail view being open.
   */
  evidence: (id: string) => api.get<EvidenceResponse>(`/findings/${id}/evidence`),

  /**
   * Move a finding's lifecycle — findings.md §8.
   *
   * THERE IS NO `resolve` FUNCTION IN THIS OBJECT, AND THAT IS THE CONTRACT.
   * §8.5 makes `resolved` reachable only through a Verification Scan, and README.md §8 draws
   * the frontend consequence: "The interface must not offer an affordance the contract
   * forbids — an error message is not a substitute for a control that should never have been
   * shown."
   */
  transition: (id: string, status: string, note?: string) =>
    api.post<{ finding_id: string; status: string; previous_status: string }>(
      `/findings/${id}/status`,
      { status, note },
    ),

  markFalsePositive: (
    id: string,
    input: { reason: string; note: string; apply_to_future_scans?: boolean },
  ) => api.post<{ finding_id: string; status: string }>(`/findings/${id}/false-positive`, input),

  forWebsite: (websiteId: string, params?: FindingFilters) =>
    api.get<Collection<Finding>>(`/websites/${websiteId}/findings`, { query: params as never }),

  /**
   * Mark a finding as a false positive — `findings.md` §9.
   *
   * SEPARATE FROM `transition`, because it is not the same act. A status change is an
   * editorial decision about work; this is a claim that the scanner was wrong, and §9
   * requires a reason and a note so the claim can be reviewed rather than merely recorded.
   */
  disputeFalsePositive: (
    id: string,
    input: { reason: string; note: string; apply_to_future_scans?: boolean },
  ) => api.post<{ finding_id: string; status: string }>(`/findings/${id}/false-positive`, input),
}

/* ── Catalog and Knowledge Base — docs/04_API/knowledge_base.md ────── */

/**
 * PUBLIC RESOURCES, AND THE CLIENT TREATS THEM AS SUCH.
 *
 * §58 makes both unauthenticated. `anonymous: true` matters for more than politeness: without
 * it, a signed-out visitor reading the catalog would trigger a token refresh, fail it, and be
 * bounced to the login page — turning published capability documentation into a gated feature.
 */
export const catalog = {
  checks: () => api.get<SecurityCheck[]>('/security-checks', { anonymous: true }),
  check: (ruleId: string) =>
    api.get<SecurityCheck>(`/security-checks/${ruleId}`, { anonymous: true }),
  categories: () =>
    api.get<{ data: CategorySummary[] }>('/security-checks/categories', { anonymous: true }),
}

export const knowledgeBase = {
  list: () => api.get<ArticleSummary[]>('/knowledge-base', { anonymous: true }),
  get: (kbId: string) => api.get<Article>(`/knowledge-base/${kbId}`, { anonymous: true }),
  versions: (kbId: string) =>
    api.get<VersionCollection>(`/knowledge-base/${kbId}/versions`, { anonymous: true }),
  /** §8.2 — a pinned version, so a finding can cite the guidance it was detected against. */
  version: (kbId: string, version: string) =>
    api.get<Article>(`/knowledge-base/${kbId}/versions/${version}`, { anonymous: true }),
}
