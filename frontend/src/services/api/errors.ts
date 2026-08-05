/**
 * Typed API errors — docs/05_FRONTEND/API_CLIENT.md §6.
 *
 * THE CONTRACT IS `code` AND `category`, NEVER `message`.
 * docs/04_API/ERROR_HANDLING.md §3.2: "A client matches on `code` and displays `message`, so
 * a message may be reworded in any release while a code may not."
 *
 * README.md §8 adds the consequence for unknown codes: they are "handled by `category`,
 * never by message text". A client that branched on message text would break the day a
 * copy edit shipped — and the break would be a silently unhandled error path, not a
 * compile failure.
 */

/** docs/04_API/ERROR_HANDLING.md §5. A CLOSED set: a new category is an architecture change. */
export type ErrorCategory =
  | 'validation'
  | 'authentication'
  | 'authorization'
  | 'business'
  | 'scanner'
  | 'ai'
  | 'database'
  | 'infrastructure'
  | 'external_service'

export interface FieldError {
  field: string
  code: string
  message: string
  value?: unknown
  constraint?: Record<string, unknown>
}

/** The error object of docs/04_API/ERROR_HANDLING.md §4.1. */
export interface ApiErrorBody {
  code: string
  message: string
  category: ErrorCategory
  details?: Record<string, unknown> & { fields?: FieldError[] }
  request_id?: string
  timestamp?: string
  documentation_url?: string
  retry_after?: number
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly category: ErrorCategory
  readonly details?: ApiErrorBody['details']
  readonly requestId?: string
  readonly retryAfter?: number

  constructor(status: number, body: ApiErrorBody) {
    super(body.message)
    this.name = 'ApiError'
    this.status = status
    this.code = body.code
    this.category = body.category
    this.details = body.details
    this.requestId = body.request_id
    this.retryAfter = body.retry_after
  }

  /** Field errors for a form, keyed by field path — FORMS.md §8 maps these onto inputs. */
  get fieldErrors(): FieldError[] {
    return this.details?.fields ?? []
  }

  /**
   * Whether retrying unchanged could succeed.
   *
   * INFRASTRUCTURE AND DATABASE ONLY. A `validation` error will fail identically every
   * time, and retrying a `business` error — a scan already running, a quota exhausted —
   * produces the same refusal plus load. `STATE_MANAGEMENT.md` uses this for the query
   * retry predicate.
   */
  get isRetryable(): boolean {
    return (
      this.category === 'infrastructure' ||
      this.category === 'database' ||
      this.status === 429 ||
      this.status >= 500
    )
  }

  /** 401 with an expired token — the one case AUTH_FLOW.md §5 refreshes and retries. */
  get isExpiredToken(): boolean {
    return this.status === 401 && this.code === 'token_expired'
  }

  /**
   * Whether the session is gone and the user must sign in again.
   *
   * EVERY 401 EXCEPT `token_expired`. AUTH_FLOW.md: "`token_expired` means 'refresh
   * silently and retry once', while every other 401 means 'clear the session and redirect to
   * login'. Collapsing them would log every user out every fifteen minutes."
   */
  get isSessionEnded(): boolean {
    return this.status === 401 && !this.isExpiredToken
  }
}

/**
 * A network or parse failure — no HTTP response arrived.
 *
 * DISTINCT FROM AN `ApiError` because the remedies differ: an offline client should be told
 * to check its connection, while a 500 should be reported with a request id. Collapsing them
 * produces "Something went wrong" for both, which helps neither.
 */
export class NetworkError extends Error {
  constructor(cause?: unknown) {
    super('The request could not be completed. Check your connection and try again.')
    this.name = 'NetworkError'
    this.cause = cause
  }
}

/**
 * A user-facing message for any thrown value.
 *
 * FALLS BACK BY CATEGORY, never by parsing text — README.md §8. An unknown code in a known
 * category still gets a sentence that describes the right KIND of problem, which is the most
 * a client can honestly say about an error it has never seen.
 */
export function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.message) return error.message
    return CATEGORY_FALLBACKS[error.category] ?? GENERIC
  }
  if (error instanceof NetworkError) return error.message
  return GENERIC
}

const GENERIC = 'Something went wrong. Please try again.'

const CATEGORY_FALLBACKS: Record<ErrorCategory, string> = {
  validation: 'Some of the information provided is not valid.',
  authentication: 'Please sign in to continue.',
  authorization: 'You do not have access to this.',
  business: 'That action is not available right now.',
  scanner: 'The scanner could not complete this request.',
  ai: 'The assistant is unavailable. Everything else is unaffected.',
  database: 'A storage problem interrupted the request. Please try again.',
  infrastructure: 'A service is temporarily unavailable. Please try again shortly.',
  external_service: 'An external service did not respond.',
}

/** Narrow an unknown thrown value, for `catch` blocks that need the code. */
export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError
}
