'use client'

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useState } from 'react'
import { ApiError } from '@/services/api/errors'
import { STALE } from '@/services/api/queryKeys'

/**
 * TanStack Query — docs/05_FRONTEND/STATE_MANAGEMENT.md §3.
 *
 * THE CLIENT IS CREATED IN STATE, NOT AT MODULE SCOPE. A module-level client is shared
 * across requests on the server, which would serve one user's cached findings to another.
 * `useState` gives one client per browser session.
 *
 * THE RETRY PREDICATE IS THE IMPORTANT PART. Retrying a 422 produces the identical
 * rejection; retrying a 409 `scan_already_running` produces the identical refusal plus
 * load; retrying a 401 races the refresh the client is already performing. Only
 * infrastructure and database failures can succeed on a second attempt, which is what
 * `ApiError.isRetryable` encodes.
 */
export function QueryProvider({ children }: { children: React.ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: STALE.default,
            gcTime: 5 * 60_000,
            retry: (attempt, error) => {
              if (error instanceof ApiError) return error.isRetryable && attempt < 2
              // A NetworkError is worth one retry: a dropped connection often recovers.
              return attempt < 1
            },
            retryDelay: (attempt) => Math.min(1_000 * 2 ** attempt, 8_000),
            // A security dashboard left open on a second monitor should not refetch every
            // time the window regains focus — `staleTime` already bounds staleness, and
            // the interface invalidates on the events that matter.
            refetchOnWindowFocus: false,
          },
          mutations: {
            // A mutation is a user's deliberate action. Retrying it automatically could
            // create two scans from one click.
            retry: false,
          },
        },
      }),
  )

  return <QueryClientProvider client={client}>{children}</QueryClientProvider>
}
