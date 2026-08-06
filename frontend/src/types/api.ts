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
  /**
   * What the user must place on the site, and where — `websites.md` §8.3/§8.4.
   *
   * THESE KEY NAMES COME FROM THE API AND WERE PREVIOUSLY GUESSED. The first
   * version invented `meta_tag` and `dns_record`; the API sends `snippet`. The
   * page therefore fell through to its own fallback and displayed a bare token
   * under the heading "Add this meta tag" — which is not a meta tag and is not
   * something a user can act on.
   *
   * §8.3 is explicit that the guidance belongs here rather than in a client:
   * "Returning instructions from the API rather than hardcoding them in the
   * frontend means the WordPress plugin, the CLI, and the web application all
   * present identical guidance, and a change to the verification mechanism does
   * not require a frontend release."
   */
  instructions?: {
    method?: string
    /** One line describing what to do. */
    summary?: string
    /** The complete `<meta …>` tag, for the meta-tag method. */
    snippet?: string
    /** Where the file goes, and what it contains — the file method. */
    file_path?: string
    file_content?: string
    /** The URL the checker will request. */
    check_url?: string
    /** Caveats worth reading before running the check — caching, in particular. */
    notes?: string[]
  }
  /**
   * The methods this deployment supports.
   *
   * READ, NOT ASSUMED. Phase 1 supports the meta tag and the file; the page used
   * to offer DNS as well, which the API rejects — a user picking it got an error
   * for choosing something the interface presented as available.
   */
  available_methods?: string[]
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

/**
 * `GET /profile` — docs/04_API/profile.md §5.2.
 *
 * SIX GROUPS, EVERY FIELD REQUIRED. §269: "Every group and every field is always
 * present, populated with the stored value or its default. A client can rely on a
 * stable shape and never has to test for the existence of a preference — which is
 * what allows the frontend to bind directly to the response."
 *
 * So nothing here is optional. An earlier version of this type was flat and made
 * every field `?`, which quietly turned the server's guarantee into a client-side
 * `if` at every use — and would have compiled just as happily against a response
 * missing half its groups.
 */
export interface Profile {
  profile_id: string
  user_id: string
  identity: {
    display_name: string | null
    first_name: string | null
    last_name: string | null
    avatar_url: string | null
    job_title: string | null
    company_name: string | null
  }
  localization: {
    timezone: string
    language: 'en'
    date_format: 'dd/MM/yyyy' | 'MM/dd/yyyy' | 'yyyy-MM-dd'
    time_format: '12h' | '24h'
    first_day_of_week: 'monday' | 'sunday'
  }
  dashboard: {
    default_dashboard: 'overview' | 'projects' | 'websites' | 'findings'
    default_project_id: string | null
    default_website_id: string | null
    preferred_scan_view: 'grouped_by_severity' | 'grouped_by_category' | 'chronological'
    default_report_format: 'pdf' | 'html' | 'json'
    default_report_type: 'technical' | 'executive'
  }
  notifications: {
    email_enabled: boolean
    scan_completion: boolean
    scan_failure: boolean
    critical_findings: boolean
    security_alerts: boolean
    weekly_summary: boolean
    monthly_summary: boolean
    product_updates: boolean
  }
  appearance: {
    theme: 'system' | 'light' | 'dark'
    accent_color: 'neutral' | 'blue' | 'violet' | 'emerald' | 'amber'
    table_density: 'compact' | 'comfortable' | 'spacious'
    sidebar_collapsed: boolean
  }
  accessibility: {
    high_contrast: boolean
    reduced_motion: boolean
    /** §201 — 0.875 to 1.5 in steps of 0.125. A ratio, not a percentage. */
    font_scale: number
  }
  created_at: string
  updated_at: string
}

/**
 * A `PATCH /profile` body — §6.2's field-level merge.
 *
 * DEEP-PARTIAL, AND THE NESTING MATTERS. An omitted group changes nothing and an
 * omitted field within a supplied group changes nothing, so every level has to be
 * optional. Sending a whole group with one field filled in would clear the rest.
 */
export type ProfilePatch = {
  [G in keyof Pick<
    Profile,
    'identity' | 'localization' | 'dashboard' | 'notifications' | 'appearance' | 'accessibility'
  >]?: Partial<Profile[G]>
}

/** §7.1. Omit `groups` to reset every group except `identity` (§423). */
export interface ProfileResetRequest {
  groups?: Array<
    'localization' | 'dashboard' | 'notifications' | 'appearance' | 'accessibility'
  >
}

/* ── Catalog and Knowledge Base — docs/04_API/knowledge_base.md ────── */

/**
 * `GET /security-checks` — §5.1's 22 fields.
 *
 * `enabled` AND `status` ARE DIFFERENT QUESTIONS. `status` is where the rule is in its own
 * lifecycle (`draft` → `testing` → `production` → `deprecated`); `enabled` is whether it runs.
 * A production rule can be switched off, so the interface must read `enabled` when it wants to
 * say "this check runs" and `status` when it wants to say "this check is finished".
 */
export interface SecurityCheck {
  rule_id: string
  slug: string
  rule_name: string
  rule_version: string
  category: string
  scanner_module: string
  severity: string
  confidence_strategy: string
  status: string
  enabled: boolean
  cvss_base_score: number | null
  cvss_vector: string | null
  owasp_category: string | null
  cwe_id: string | null
  cwe_name: string | null
  knowledge_base_id: string | null
  supports_verification: boolean
  evidence_type: string | null
  documentation_url: string | null
  introduced_in_version: string | null
  deprecated_in_version: string | null
  created_at: string
  updated_at: string
}

/** `GET /security-checks/categories` — §6.5. Counted from the catalog, never written down. */
export interface CategorySummary {
  category: string
  display_name: string
  description: string
  scanner_module: string
  rule_count: number
  enabled_rule_count: number
  severity_breakdown: {
    critical: number
    high: number
    medium: number
    low: number
    info: number
  }
}

/** A row of `GET /knowledge-base` — metadata only, no remediation. */
export interface ArticleSummary {
  knowledge_base_id: string
  rule_id: string
  version: string
  slug: string
  status: string
  title: string
  short_description: string | null
  severity: string
  category: string
  owasp_category: string | null
  cwe_id: string | null
  is_current_version: boolean
  published_at: string | null
  updated_at: string
}

export interface Reference {
  title: string
  url: string
  source: string
}

export interface HostingGuide {
  environment: string
  instructions: string
  example: string | null
}

/**
 * §7.3's remediation object.
 *
 * `steps` MAY BE EMPTY AND THAT IS NOT AN ERROR. The API parses an authored numbered list and
 * publishes prose whole — 19 of 58 articles are lists, the rest are prose. So a renderer must
 * show `summary` always and `steps` only when there are some, rather than treating an empty
 * list as missing content.
 */
export interface Remediation {
  summary: string
  estimated_fix_time: string | null
  difficulty: string | null
  required_skills: string[]
  steps: string[]
  best_practice: string | null
  hosting_guides: HostingGuide[]
  common_mistakes: string[]
}

/** `GET /knowledge-base/{kb_id}` — §7.1. */
export interface Article extends Omit<ArticleSummary, 'category'> {
  summary: string
  technical_explanation: string
  detection_logic_summary: string | null
  common_causes: string[]
  business_impact: string | null
  technical_impact: string | null
  user_impact: string | null
  compliance_impact: string | null
  cvss_score: number | null
  cvss_vector: string | null
  compliance_mappings: string[]
  remediation: Remediation
  verification: { summary: string; steps: string[] }
  references: Reference[]
  related_checks: string[]
  tags: string[]
  current_version: string
  deprecated_at: string | null
  created_at: string
}

export interface VersionSummary {
  version: string
  status: string
  change_type: string | null
  change_summary: string | null
  published_at: string | null
  is_current_version: boolean
}

export interface VersionCollection {
  knowledge_base_id: string
  rule_id: string
  current_version: string | null
  data: VersionSummary[]
}
