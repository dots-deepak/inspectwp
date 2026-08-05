import { ApiError, type ApiErrorBody, NetworkError } from './errors'

/**
 * The API client — docs/05_FRONTEND/API_CLIENT.md.
 *
 * ONE FETCH WRAPPER FOR THE WHOLE APPLICATION. Every request goes through `request()`, which
 * is what makes four guarantees hold everywhere rather than in the places someone
 * remembered: the access token is attached, the refresh cookie is sent, a `401
 * token_expired` refreshes once and retries once, and an error envelope becomes a typed
 * `ApiError`.
 *
 * THE ACCESS TOKEN LIVES IN A MODULE-LEVEL VARIABLE, IN MEMORY, AND NOWHERE ELSE.
 * AUTH_FLOW.md is explicit and the reasoning is not stylistic: "`localStorage` and
 * `sessionStorage` are readable by any script running on the origin. A single cross-site
 * scripting flaw — in the application, in a dependency, in an ad script that should never
 * have been added — yields a working credential."
 *
 * docs/04_API/AUTHENTICATION.md §3.4 keeps the refresh token in an `HttpOnly` cookie and the
 * access token out of persistent storage — "but only the client can honour the second half
 * of that. A frontend that writes the access token to `localStorage` for convenience defeats
 * the protection entirely while leaving the API contract untouched."
 *
 * The cost is that a page reload loses the token. That is paid for by `bootstrapSession()`,
 * which spends one refresh call at startup — see `providers/auth-provider.tsx`.
 */

const BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? 'http://localhost:8000/api/v1'

/** In memory. NOT localStorage, sessionStorage, a cookie, or React state. */
let accessToken: string | null = null

/** Notified when the session ends, so the provider can redirect without importing a router. */
let onSessionEnded: (() => void) | null = null

export function setAccessToken(token: string | null): void {
  accessToken = token
}

export function getAccessToken(): string | null {
  return accessToken
}

export function onSessionEnd(handler: () => void): void {
  onSessionEnded = handler
}

export interface RequestOptions extends Omit<RequestInit, 'body'> {
  /** Serialised as JSON. `Content-Type` is set for you. */
  body?: unknown
  /** Appended as a query string. `undefined` and `null` values are dropped. */
  query?: Record<string, string | number | boolean | undefined | null>
  /** Skip the Authorization header — used by login, register and refresh. */
  anonymous?: boolean
}

/**
 * A single in-flight refresh, shared by every request that needs one.
 *
 * WHY A SHARED PROMISE. A dashboard mounts six queries at once. If each got a 401 and each
 * called refresh, six refreshes would race — and docs/04_API/AUTHENTICATION.md rotates the
 * refresh token on use, so five of them would present an already-rotated token and the
 * reuse-detection path would revoke the whole session. The user would be logged out by
 * loading a page.
 *
 * Sharing one promise means six 401s produce one refresh and six retries.
 */
let refreshInFlight: Promise<boolean> | null = null

async function refreshSession(): Promise<boolean> {
  if (refreshInFlight) return refreshInFlight

  refreshInFlight = (async () => {
    try {
      const response = await fetch(`${BASE_URL}/auth/refresh`, {
        method: 'POST',
        // The refresh token is an HttpOnly cookie; `include` is what sends it
        // cross-origin, and the API sets SameSite=Strict so it travels nowhere else.
        credentials: 'include',
        headers: { Accept: 'application/json' },
      })
      if (!response.ok) return false
      const data = (await response.json()) as { access_token?: string }
      if (!data.access_token) return false
      accessToken = data.access_token
      return true
    } catch {
      return false
    } finally {
      refreshInFlight = null
    }
  })()

  return refreshInFlight
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { body, query, anonymous, headers, ...init } = options
  const url = buildUrl(path, query)

  const send = async (): Promise<Response> => {
    const requestHeaders = new Headers(headers)
    requestHeaders.set('Accept', 'application/json')
    if (body !== undefined) requestHeaders.set('Content-Type', 'application/json')
    if (!anonymous && accessToken) {
      requestHeaders.set('Authorization', `Bearer ${accessToken}`)
    }

    try {
      return await fetch(url, {
        ...init,
        headers: requestHeaders,
        credentials: 'include',
        body: body === undefined ? undefined : JSON.stringify(body),
      })
    } catch (cause) {
      throw new NetworkError(cause)
    }
  }

  let response = await send()

  /**
   * REFRESH ONCE, RETRY ONCE. THEN STOP.
   *
   * README.md §8: "`401 token_expired` → Refresh once, retry once, then redirect."
   *
   * The `attempted` guard is what prevents an infinite loop: if the retry also returns
   * `token_expired` — a clock skew, a revoked session — the second 401 propagates instead of
   * triggering another refresh. Without it a broken session would spin refresh requests
   * until the rate limiter stopped it.
   */
  if (response.status === 401 && !anonymous) {
    const error = await parseError(response)
    if (error.isExpiredToken) {
      const refreshed = await refreshSession()
      if (refreshed) {
        response = await send()
      } else {
        endSession()
        throw error
      }
    } else {
      endSession()
      throw error
    }
  }

  if (!response.ok) {
    const error = await parseError(response)
    if (error.isSessionEnded) endSession()
    throw error
  }

  // 204 and 205 carry no body; `json()` on an empty body throws.
  if (response.status === 204 || response.status === 205) return undefined as T
  const text = await response.text()
  if (!text) return undefined as T
  return JSON.parse(text) as T
}

function endSession(): void {
  accessToken = null
  onSessionEnded?.()
}

/**
 * Turn a failed response into an `ApiError`.
 *
 * A RESPONSE THAT IS NOT THE DOCUMENTED ENVELOPE STILL BECOMES A TYPED ERROR. A proxy
 * returning an HTML 502, a gateway timeout with an empty body — neither has a `code`, and
 * throwing a parse error there would replace a useful status with a confusing one. The status
 * is mapped to a category so the fallback message at least describes the right kind of
 * problem.
 */
async function parseError(response: Response): Promise<ApiError> {
  let body: ApiErrorBody | null = null
  try {
    const parsed = (await response.json()) as { error?: ApiErrorBody }
    body = parsed.error ?? null
  } catch {
    body = null
  }

  if (body?.code) return new ApiError(response.status, body)

  return new ApiError(response.status, {
    code: response.status === 404 ? 'resource_not_found' : 'internal_error',
    message: '',
    category:
      response.status === 401
        ? 'authentication'
        : response.status === 403
          ? 'authorization'
          : response.status === 404 || response.status === 422
            ? 'validation'
            : 'infrastructure',
  })
}

function buildUrl(path: string, query?: RequestOptions['query']): string {
  const url = new URL(`${BASE_URL}${path}`)
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value === undefined || value === null || value === '') continue
      url.searchParams.set(key, String(value))
    }
  }
  return url.toString()
}

/** Verbs, so a call site reads as the operation rather than as an options object. */
export const api = {
  get: <T>(path: string, options?: Omit<RequestOptions, 'body' | 'method'>) =>
    request<T>(path, { ...options, method: 'GET' }),
  post: <T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'body' | 'method'>) =>
    request<T>(path, { ...options, method: 'POST', body }),
  patch: <T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'body' | 'method'>) =>
    request<T>(path, { ...options, method: 'PATCH', body }),
  delete: <T>(path: string, options?: Omit<RequestOptions, 'body' | 'method'>) =>
    request<T>(path, { ...options, method: 'DELETE' }),
}

/**
 * Establish whether a session exists, before rendering anything meaningful.
 *
 * AUTH_FLOW.md: "A page reload loses the in-memory access token. The refresh cookie
 * survives. The application must determine, before rendering anything meaningful, whether a
 * session exists."
 *
 * This is the price of keeping the token out of storage, and it is one request.
 */
export async function bootstrapSession(): Promise<boolean> {
  return refreshSession()
}
