/**
 * API types.
 *
 * A NOTE ON PROVENANCE, because it matters. docs/05_FRONTEND/README.md §3.2 requires types to
 * be "generated from the OpenAPI schema, never hand-written", and `openapi.md` §10.2 makes it
 * a build step: `npm run types:generate` writes `src/types/api-generated.ts` from the live
 * schema, so a contract change surfaces as a compile error rather than as a broken page.
 *
 * The interfaces below are the DOMAIN VIEW the application codes against — narrower than the
 * generated schema, and named for the concepts the screens use. They exist for two reasons a
 * generated file cannot serve:
 *
 *   * A generated type is `components['schemas']['FindingResponse']`, which reads badly at
 *     every call site and changes name when the schema does.
 *   * Several fields are documented as OPEN ENUMS (VERSIONING.md §4 permits new members
 *     within a major version), so `severity` is `string` here rather than a union. A union
 *     would make a permitted API change a compile error in the wrong direction — the client
 *     is supposed to render an unknown severity through a neutral fallback, not fail to
 *     build.
 *
 * The generated file is the source of truth for SHAPE; this is the vocabulary. Where they
 * disagree, the generated file is right and this is stale.
 */

/* ── Pagination — docs/04_API/PAGINATION.md ────────────────────────── */

export interface Pagination {
  limit: number
  has_more: boolean
  next_cursor: string | null
  prev_cursor: string | null
  /** Omitted when counting is expensive. `null` means "not computed", never "zero". */
  total_count: number | null
}

export interface Collection<T> {
  data: T[]
  pagination: Pagination
}

/* ── Auth ──────────────────────────────────────────────────────────── */

export interface LoginResponse {
  access_token: string
  token_type: string
  expires_in: number
}

export interface CurrentUser {
  user_id: string
  email: string
  display_name: string | null
  role: string
  status: string
  email_verified: boolean
  created_at: string
}

/* ── Projects ──────────────────────────────────────────────────────── */

export interface Project {
  project_id: string
  project_name: string
  slug: string
  description: string | null
  status: string
  website_count: number
  created_at: string
  updated_at: string
}

/* ── Websites ──────────────────────────────────────────────────────── */

export interface Website {
  website_id: string
  project_id: string
  website_name: string
  primary_url: string
  normalized_domain: string
  status: string
  verification_status: string
  verified_at: string | null
  platform: string | null
  /** `null` means never scanned. NOT zero — see `utils/format.ts`. */
  latest_security_score: number | null
  latest_grade: string | null
  latest_scan_id: string | null
  latest_scan_at: string | null
  auto_scan_enabled: boolean
  created_at: string
}

export interface VerificationState {
  website_id: string
  verification_status: string
  verification_method: string | null
  verification_token: string | null
  expires_at: string | null
  verified_at: string | null
  /** What the user must place on the site, and where. */
  instructions?: {
    meta_tag?: string
    file_path?: string
    file_content?: string
    dns_record?: string
  }
}

/* ── Scans ─────────────────────────────────────────────────────────── */

export interface Scan {
  scan_id: string
  website_id: string
  project_id: string
  scan_number: number
  scan_type: string
  scan_status: string
  trigger_source: string
  created_at: string
  queued_at: string | null
  started_at: string | null
  completed_at: string | null
  duration_seconds: number | null
  security_score: number | null
  grade: string | null
  risk_level: string | null
  finding_count: number | null
  critical_count: number | null
  high_count: number | null
  medium_count: number | null
  low_count: number | null
  info_count: number | null
  rules_total: number | null
  rules_executed: number | null
  rules_passed: number | null
  rules_skipped: number | null
  rules_failed: number | null
  failure: { reason?: string; detail?: string } | null
}

export interface ScanProgress {
  scan_id: string
  scan_status: string
  progress_percent: number
  current_stage: string | null
  stages_completed: number
  stages_total: number
  rules_executed: number
  rules_total: number
  findings_so_far: number
  elapsed_seconds: number | null
  estimated_remaining_seconds: number | null
  /** Derived server-side so a client never enumerates the terminal states — scans.md §6.4. */
  is_terminal: boolean
  security_score: number | null
  grade: string | null
}

/* ── Findings ──────────────────────────────────────────────────────── */

export interface Finding {
  finding_id: string
  scan_session_id: string
  website_id: string
  project_id: string
  rule_id: string
  rule_version: string
  knowledge_base_id: string | null
  knowledge_base_version: string
  /** The one piece of Knowledge Base text on a finding — findings.md §3.4. */
  title: string
  category: string
  severity: string
  confidence: string
  cvss_score: number | null
  risk_level: string | null
  owasp_category: string | null
  cwe_id: string | null
  status: string
  /** Derived server-side — FILTERING_AND_SORTING.md §5.4.2. */
  is_open: boolean
  detected_value: string | null
  evidence_summary: string | null
  affected_url: string | null
  has_evidence: boolean
  detected_at: string
  resolved_at: string | null
  verified_at: string | null
  status_note: string | null
  created_at: string
  updated_at: string

  /* History — present on the detail payload only. The list omits them rather than
   * defaulting them, because `is_first_occurrence: true` returned because nobody checked
   * would render "new finding" for a three-year-old issue. */
  is_first_occurrence?: boolean | null
  occurrence_count?: number | null
  total_occurrences?: number | null
  first_detected_at?: string | null
  last_detected_at?: string | null
  reappeared?: boolean | null
  severity_changes?: Array<{ at: string; previous_severity: string; severity: string }> | null

  evidence?: EvidencePayload | null
}

export interface EvidenceItem {
  subject: string | null
  observed: string | null
  expected: string | null
  location: string | null
  raw: string | null
  method: string
  type: string
  observed_at: string
}

export interface EvidencePayload {
  type: string
  rule_id: string
  detail_code: string | null
  confidence: string
  collected_at: string
  items: EvidenceItem[]
  redacted: boolean
  excerpt_limit: number
  verification_steps?: string[]
  reproducible?: boolean
  observed_headers?: string[]
  fingerprint?: string
}

export interface EvidenceResponse {
  finding_id: string
  rule_id: string
  rule_version: string
  collected_at: string
  confidence: string
  detection_method: string | null
  evidence: EvidencePayload | null
  verification_steps: string[]
  reproducible: boolean
}

/* ── Score — the Security Score Engine's payloads ──────────────────── */

export interface GradeBand {
  grade: string
  min: number
  max: number
  label: string
}

export interface ScoreObject {
  security_score: number | null
  grade: string | null
  grade_label: string | null
  risk_level: string | null
  algorithm_version: string | null
  score_version: string | null
  scale: GradeBand[]
}

export interface CategoryScore {
  category: string
  score: number | null
  weight: number | null
  effective_weight: number | null
  findings: number | null
  penalty: number | null
  /** False when no rule in this category ran. NOT the same as scoring 100. */
  assessed: boolean
  worst_severity: string | null
}

export interface ScoreRecommendation {
  position?: number
  rule_id: string
  finding_id: string | null
  knowledge_base_id: string | null
  title: string | null
  severity: string
  status?: string | null
  priority_score: number
  factors: Record<string, number>
}

export interface TrendPoint {
  scan_id: string
  scan_number: number
  score: number
  grade: string | null
  completed_at: string
  algorithm_version: string | null
}

export interface ScoreTrend {
  previous_score: number | null
  score_change: number | null
  direction: 'improving' | 'declining' | 'stable' | 'unknown'
  scans_last_30_days: number
  current_score: number | null
  best_score: number | null
  best_at: string | null
  worst_score: number | null
  worst_at: string | null
  weekly_change: number | null
  monthly_change: number | null
  score_change_30_days: number | null
  total_scans_scored: number
  first_scored_at: string | null
  spans_algorithm_versions: boolean
  history: TrendPoint[]
}

export interface SeverityCounts {
  total?: number
  critical?: number
  high?: number
  medium?: number
  low?: number
  info?: number
}

export interface ScorePayload {
  scan_id: string | null
  website_id: string | null
  scan_number: number | null
  completed_at: string | null
  score: ScoreObject
  category_scores: CategoryScore[]
  findings: SeverityCounts
  recommendations: ScoreRecommendation[]
  trend: ScoreTrend | null
  computed_at: string | null
}

export interface ProjectScorePayload {
  scope: string
  scope_id: string
  websites: { total: number; scored: number; never_scanned: number }
  security: {
    average_security_score: number | null
    lowest_security_score: number | null
    highest_security_score: number | null
    average_grade: string | null
    grade_label: string | null
    risk_level: string | null
    grade_distribution: Record<string, number>
    scale: GradeBand[]
  }
  findings: SeverityCounts
  trend: ScoreTrend | null
  computed_at: string | null
}

/* ── Comparison — the Verification Scan Engine's payload ───────────── */

export interface ComparisonEntry {
  rule_id: string
  knowledge_base_id: string | null
  title: string
  severity: string
  location: string | null
  evidence_summary?: string | null
  instances?: number
  locations?: (string | null)[]
  baseline_finding_id?: string
  current_finding_id?: string
  occurrences?: number
  first_detected_at?: string | null
  previous_occurrences?: number
  changed?: boolean
  changes?: Array<{ kind: string; before: string | null; after: string | null }>
}

export interface ComparisonPayload {
  current_scan: ComparisonScanSummary
  baseline_scan: ComparisonScanSummary
  score: {
    change: number | null
    direction: 'improved' | 'declined' | 'unchanged' | 'unknown'
    grade_changed: boolean
    previous_score: number | null
    current_score: number | null
    percentage_change: number | null
    previous_grade: string | null
    current_grade: string | null
    algorithm_changed: boolean
  }
  severity_delta: Record<string, { before: number; after: number; change: number }>
  resolved: ComparisonEntry[]
  introduced: ComparisonEntry[]
  persisting: ComparisonEntry[]
  reappeared: ComparisonEntry[]
  summary: {
    resolved_count: number
    introduced_count: number
    persisting_count: number
    reappeared_count: number
    net_change: number
    changed_count: number
    unavailable_count: number
  }
  rule_set_changed: boolean
  /** Rules that did not run. NEVER counted as fixed — scans.md §11.5. */
  rules_no_longer_available: Array<{
    rule_id: string
    title: string
    severity: string
    instances: number
    reason: string
  }>
  partial_scan: boolean
  verified: boolean
  category_changes: Array<{
    category: string
    previous_score: number | null
    current_score: number | null
    change: number | null
    previous_findings: number | null
    current_findings: number | null
    assessed_previously: boolean
    assessed_currently: boolean
  }>
  changed: Array<{
    rule_id: string
    title: string
    current_finding_id: string
    kinds: string[]
    changes: Array<{ kind: string; before: string | null; after: string | null }>
  }>
  timeline: {
    entries: Array<{
      scan_id: string
      scan_number: number
      scan_type: string
      completed_at: string
      security_score: number | null
      grade: string | null
      findings_count: number
      score_change: number | null
      algorithm_version: string | null
    }>
    returned: number
    total_scans: number
    truncated: boolean
    limit: number
  } | null
  computed_at: string | null
}

export interface ComparisonScanSummary {
  scan_id: string
  scan_number: number
  scan_type: string
  completed_at: string | null
  security_score: number | null
  grade: string | null
  rule_set_version: string | null
  score_algorithm_version: string | null
}

/* ── Profile ───────────────────────────────────────────────────────── */

export interface Profile {
  theme?: string
  table_density?: 'compact' | 'comfortable' | 'spacious'
  high_contrast?: boolean
  reduced_motion?: boolean
  font_scale?: number
  timezone?: string | null
  date_format?: string | null
  [key: string]: unknown
}
