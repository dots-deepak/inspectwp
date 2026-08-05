import Link from 'next/link'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'

/**
 * Not found — docs/05_FRONTEND/ERROR_BOUNDARIES.md §7.
 *
 * IT SAYS "NOT FOUND", NEVER "FORBIDDEN". README.md §8: the API answers 404 for a resource that
 * belongs to another account, so a cross-tenant id lands here — and telling that user the
 * resource exists but is not theirs would confirm its existence, which is the disclosure the
 * 404 exists to prevent.
 */
export default function NotFound() {
  return (
    <div className="grid min-h-dvh place-items-center px-4">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle as="h1" className="text-xl">
            Not found
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            This page does not exist, or it is not available to your account.
          </p>
        </CardHeader>
        <CardContent>
          <Button asChild>
            <Link href="/dashboard">Back to dashboard</Link>
          </Button>
        </CardContent>
      </Card>
    </div>
  )
}
