import type { NextConfig } from 'next'

/**
 * Next.js configuration.
 *
 * `reactStrictMode` is on: it double-invokes effects in development, which surfaces the
 * missing-cleanup bugs that otherwise appear only under fast navigation in production.
 *
 * The API base URL is read from the environment rather than hard-coded, because
 * `docs/10_DEPLOYMENT/` runs the API on a different origin in every environment.
 */
const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  experimental: {
    // `docs/05_FRONTEND/PERFORMANCE.md` — barrel imports from icon packs pull the whole
    // library into a bundle unless the compiler is told to treat them as per-icon modules.
    optimizePackageImports: ['lucide-react', 'recharts'],
  },
}

export default nextConfig
