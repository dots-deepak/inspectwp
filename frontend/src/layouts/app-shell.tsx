'use client'

import Link, { useLinkStatus } from 'next/link'
import { usePathname } from 'next/navigation'
import { useEffect, useState } from 'react'
import {
  BookOpen,
  FolderOpen,
  Globe,
  LayoutDashboard,
  Loader2,
  Menu,
  Moon,
  ScanSearch,
  Settings,
  ShieldAlert,
  Sun,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { useTheme } from 'next-themes'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { useAuth } from '@/store/auth-context'

/**
 * The application shell — docs/05_FRONTEND/RESPONSIVE_DESIGN.md §5 and DASHBOARD.md §4.1.
 *
 * A PERSISTENT SIDEBAR AT `lg` AND ABOVE, A DRAWER BELOW. §297 of RESPONSIVE_DESIGN.md fixes
 * the sidebar at 240px on desktop. Below `lg` it becomes a drawer, because a 240px rail on a
 * 768px tablet takes a third of the width from the content it exists to navigate to.
 *
 * ONE ICON PER CONCEPT, from DESIGN_SYSTEM.md §8.3's canonical table. §8.3: "Two icons for
 * 'finding' across two screens is a small inconsistency that makes the product feel assembled
 * rather than designed."
 *
 * THE SKIP LINK IS FIRST IN THE DOM. ACCESSIBILITY.md requires it: a keyboard user should not
 * have to tab through seven navigation items on every page to reach the content. It is visually
 * hidden until focused, which is the only way it stays available without occupying space.
 *
 * NAVIGATION IS NEUTRAL, INCLUDING THE ACTIVE STATE. DESIGN_SYSTEM.md §4.6: "Nothing else may
 * introduce colour." The current page is marked with a filled background and `aria-current`,
 * not with a coloured accent — which is what leaves a severity badge in the content area as the
 * only colour on screen.
 */

const NAV = [
  { href: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { href: '/projects', label: 'Projects', icon: FolderOpen },
  { href: '/websites', label: 'Websites', icon: Globe },
  { href: '/scans', label: 'Scans', icon: ScanSearch },
  { href: '/findings', label: 'Findings', icon: ShieldAlert },
  { href: '/knowledge-base', label: 'Knowledge base', icon: BookOpen },
] as const

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname()
  const [drawerOpen, setDrawerOpen] = useState(false)

  // Close the drawer on navigation. Without this, tapping a link on a phone leaves the drawer
  // covering the page the user just asked for.
  useEffect(() => {
    setDrawerOpen(false)
  }, [pathname])

  // Escape closes the drawer — expected of anything modal, and cheap to honour.
  useEffect(() => {
    if (!drawerOpen) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setDrawerOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [drawerOpen])

  return (
    <div className="min-h-dvh bg-background">
      <a
        href="#main"
        className={cn(
          'sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50',
          'focus:rounded-md focus:border focus:bg-card focus:px-3 focus:py-2 focus:text-sm',
        )}
      >
        Skip to content
      </a>

      {/* Desktop sidebar. `lg` and above — RESPONSIVE_DESIGN.md §297. */}
      <aside
        className="fixed inset-y-0 left-0 hidden w-60 flex-col border-r bg-subtle lg:flex"
        aria-label="Main navigation"
      >
        <SidebarContent pathname={pathname} />
      </aside>

      {/* Mobile drawer. */}
      {drawerOpen ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            type="button"
            className="absolute inset-0 bg-foreground/20"
            onClick={() => setDrawerOpen(false)}
            aria-label="Close navigation"
          />
          <aside
            className="absolute inset-y-0 left-0 flex w-72 max-w-[85vw] flex-col border-r bg-card shadow-md"
            aria-label="Main navigation"
          >
            <SidebarContent pathname={pathname} onNavigate={() => setDrawerOpen(false)} />
          </aside>
        </div>
      ) : null}

      <div className="lg:pl-60">
        <TopBar onOpenDrawer={() => setDrawerOpen(true)} />

        {/* 1440px content ceiling — DESIGN_SYSTEM.md §6.3: "Wider rows become hard to track
         * across." */}
        <main id="main" className="mx-auto w-full max-w-[1440px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          {children}
        </main>
      </div>
    </div>
  )
}

function SidebarContent({
  pathname,
  onNavigate,
}: {
  pathname: string
  onNavigate?: () => void
}) {
  return (
    <>
      <div className="flex h-14 items-center gap-2 border-b px-5">
        <Link
          href="/dashboard"
          className="flex items-center gap-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          onClick={onNavigate}
        >
          <span className="grid size-6 place-items-center rounded-md bg-primary text-primary-foreground">
            <ShieldAlert className="size-3.5" aria-hidden="true" />
          </span>
          <span className="text-sm font-semibold tracking-tight">InspectWP</span>
        </Link>
      </div>

      <nav className="flex-1 overflow-y-auto p-3">
        <ul className="flex flex-col gap-0.5">
          {NAV.map((item) => {
            // `startsWith` so `/findings/abc` keeps Findings marked, but `/` is matched
            // exactly or every item would be active on the dashboard.
            const active =
              pathname === item.href || pathname.startsWith(`${item.href}/`)
            return (
              <li key={item.href}>
                <Link
                  href={item.href}
                  onClick={onNavigate}
                  // `aria-current` is what tells a screen reader which page it is on. The
                  // background alone is invisible to it.
                  aria-current={active ? 'page' : undefined}
                  className={cn(
                    'flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm transition-colors duration-fast',
                    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                    active
                      ? 'bg-accent font-medium text-accent-foreground'
                      : 'text-muted-foreground hover:bg-accent/60 hover:text-foreground',
                  )}
                >
                  <NavIcon item={item} />
                  {item.label}
                </Link>
              </li>
            )
          })}
        </ul>
      </nav>

      <div className="border-t p-3">
        <Link
          href="/settings"
          onClick={onNavigate}
          aria-current={pathname.startsWith('/settings') ? 'page' : undefined}
          className={cn(
            'flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm transition-colors duration-fast',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
            pathname.startsWith('/settings')
              ? 'bg-accent font-medium text-accent-foreground'
              : 'text-muted-foreground hover:bg-accent/60 hover:text-foreground',
          )}
        >
          {/* The same treatment as the items above — a Settings click that showed
           * nothing while every other item spun would read as a broken link. */}
          <NavIcon item={{ icon: Settings, label: 'Settings' }} />
          Settings
        </Link>
      </div>
    </>
  )
}

/**
 * A navigation item's icon, replaced by a spinner while that link is loading.
 *
 * WHY THE ICON AND NOT A SEPARATE INDICATOR. The item swaps one 16px glyph for
 * another, so nothing moves — a spinner added beside the label would shift the
 * text sideways at the exact moment the user is looking at it, which reads as a
 * layout bug rather than as feedback.
 *
 * WHY IT EXISTS AT ALL, GIVEN `loading.tsx`. That fills the CONTENT area, which is
 * the right place for the wait itself. This answers a different question, and
 * answers it sooner: "did my click register?" A user whose click landed on the
 * wrong row needs to know which item is actually loading, and the content skeleton
 * cannot tell them.
 *
 * `useLinkStatus` MUST BE CALLED FROM A DESCENDANT OF THE `Link` IT REPORTS ON.
 * That is why this is a component rather than a hook call in the list above — the
 * hook reads the pending state of the nearest enclosing `Link`, so it has to be
 * rendered inside one.
 *
 * NEUTRAL, LIKE EVERYTHING ELSE IN THE NAVIGATION. `DESIGN_SYSTEM.md` §4.6 reserves
 * colour for severity; a loading state that introduced any would compete with the
 * one thing on screen allowed to.
 */
function NavIcon({ item }: { item: { icon: LucideIcon; label: string } }) {
  const { pending } = useLinkStatus()

  if (pending) {
    return (
      <Loader2
        className="motion-always size-4 shrink-0 animate-spin"
        aria-hidden="true"
      />
    )
  }
  return <item.icon className="size-4 shrink-0" aria-hidden="true" />
}


function TopBar({ onOpenDrawer }: { onOpenDrawer: () => void }) {
  const { user, signOut } = useAuth()

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b bg-background/95 px-4 backdrop-blur sm:px-6 lg:px-8">
      <Button
        variant="ghost"
        size="icon"
        className="lg:hidden"
        onClick={onOpenDrawer}
        aria-label="Open navigation"
      >
        <Menu aria-hidden="true" />
      </Button>

      <div className="flex-1" />

      <ThemeToggle />

      {user ? (
        <div className="flex items-center gap-3">
          <span className="hidden max-w-[16rem] truncate text-xs text-muted-foreground sm:block">
            {user.display_name ?? user.email}
          </span>
          <Button variant="outline" size="sm" onClick={() => void signOut()}>
            Sign out
          </Button>
        </div>
      ) : null}
    </header>
  )
}

/**
 * The theme toggle.
 *
 * MOUNTED-GUARDED. `next-themes` cannot know the resolved theme until the client hydrates, so
 * rendering the icon before then produces a hydration mismatch and a visible icon swap. The
 * placeholder keeps the layout stable — the same width, so nothing beside it moves.
 */
function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme()
  const [mounted, setMounted] = useState(false)

  useEffect(() => setMounted(true), [])

  if (!mounted) return <div className="size-9" aria-hidden="true" />

  const dark = resolvedTheme === 'dark'
  return (
    <Button
      variant="ghost"
      size="icon"
      onClick={() => setTheme(dark ? 'light' : 'dark')}
      aria-label={dark ? 'Switch to light theme' : 'Switch to dark theme'}
    >
      {dark ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
    </Button>
  )
}

/**
 * Page header — the title row every screen shares.
 *
 * ONE `h1` PER PAGE, and it lives here. ACCESSIBILITY.md requires a single top-level heading:
 * a page with two `h1`s gives a screen-reader user two competing answers to "what is this
 * page".
 */
export function PageHeader({
  title,
  description,
  actions,
  breadcrumbs,
}: {
  title: string
  description?: string
  actions?: React.ReactNode
  breadcrumbs?: { label: string; href?: string }[]
}) {
  return (
    <div className="mb-6 flex flex-col gap-3 lg:mb-8">
      {breadcrumbs?.length ? (
        <nav aria-label="Breadcrumb">
          <ol className="flex flex-wrap items-center gap-1.5 text-2xs text-muted-foreground">
            {breadcrumbs.map((crumb, index) => (
              <li key={`${crumb.label}-${index}`} className="flex items-center gap-1.5">
                {index > 0 ? <span aria-hidden="true">/</span> : null}
                {crumb.href ? (
                  <Link
                    href={crumb.href}
                    className="underline underline-offset-2 hover:no-underline"
                  >
                    {crumb.label}
                  </Link>
                ) : (
                  <span className="text-foreground">{crumb.label}</span>
                )}
              </li>
            ))}
          </ol>
        </nav>
      ) : null}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <h1 className="truncate text-2xl font-semibold tracking-tight">{title}</h1>
          {description ? (
            <p className="mt-1 text-sm text-muted-foreground">{description}</p>
          ) : null}
        </div>
        {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
      </div>
    </div>
  )
}
