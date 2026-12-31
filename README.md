# Inspect WP — MVP Developer Pack

**Version:** 1.0 | **Prepared:** 30 December 2026

**Working name only:** Inspect WP is an internal codename, not the brand of the existing InspectWP service. Choose and clear a distinct public brand before launch.

This starter pack is for building an independent, free, lightweight, external website and WordPress scanner. Open the `Inspect-WP/` project root in VS Code with the official Codex extension (or Codex desktop app). Backend code, dependencies and tests belong in `backend/`. `frontend/` is reserved for later and must remain unused until backend modules are complete and validated. Project docs and harness files stay at the root.

## Start here

1. Open this folder as the project root in VS Code.
2. Use this single private local Git repository for the project; do not create separate repositories for `backend/` or `frontend/`, and do not push without approval. Backend setup currently targets Python 3.14.6 (`py -3.14` on Windows); check the interpreter and Git availability before use.
3. Open the Codex sidebar. Use workspace-scoped agent permissions; permit ordinary local file edits/tests, not unrestricted access to your machine.
4. Check `harness/STATUS.md` for the active phase. Review that phase's spec and evidence, and authorize one next phase at a time after accepting the current one.

## Backend environment

From the project root on Windows, create and activate the backend virtual environment, then install only its declared dependencies:

```powershell
py -3.14 -m venv backend/.venv
backend/.venv/Scripts/Activate.ps1
python -m pip install -r backend/requirements-lock.txt
```

`backend/requirements.txt` records direct runtime dependencies. `backend/requirements-dev.txt` adds local test dependencies. `backend/requirements-lock.txt` pins the complete backend development environment.

Run backend tests from `backend/` with `python -m unittest discover -s tests`. Start the local health service there with `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`. Backend application modules and tests stay under `backend/`. Do not create a frontend environment or install frontend tooling yet.

The current API includes `GET /health` and `POST /api/v1/audit/server`, `/security`, `/dns`, `/cms`, `/seo`, `/content`, `/plugins`, and `/themes`; `/docs` lists the available routes. The DNS endpoint reports DNS records and consistency, SPF/DMARC/MX findings, an optional DKIM selector check, and low-confidence DNS-derived hosting hints. You may supply `email_domain` (the target host or a parent domain) and `dkim_selector`; selectors are never guessed. TXT values remain redacted. The CMS endpoint checks the submitted page and, only with positive WordPress evidence, makes up to three additional bounded same-origin GET requests for public WordPress endpoints. It reports fingerprints and hints, not complete software inventories. The SEO endpoint checks static metadata, robots, one sitemap and structured data with a maximum of three SafeFetch requests. The content endpoint reports static HTML structure, text/heading/image signals, selected favicon/feed availability and visible tool markers with a maximum of three SafeFetch requests; it does not run browser checks or download image assets. The plugins endpoint detects deduplicated slugs from public WordPress plugin asset paths and low-confidence asset version hints from the submitted page only. It does not probe plugin paths, query a directory metadata provider, or claim a complete installed inventory. The themes endpoint reports public theme paths, stylesheet candidates, version-shaped asset hints, and direct block-template markers from the submitted page. It does not claim an active theme or query theme metadata. HTTP audit endpoints make bounded read-only requests to submitted public HTTP(S) targets. Only submit a target you are authorized to inspect. Automated tests use fixtures and do not contact external sites.

## Documents

| File | Purpose |
|---|---|
| `AGENTS.md` | Persistent, concise Codex rules and permission/stop boundaries |
| `docs/PROJECT_PLAN.md` | MVP scope, architecture, dependency map, APIs and phase order |
| `docs/AUDIT_CHECKLIST.md` | Master audit requirements and public benchmark mapping |
| `docs/ENGINEERING_STANDARDS.md` | Code, security, API, test, performance and maintainability standards |
| `docs/CODEX_WORKFLOW.md` | Harness, bounded loop, test evidence, escalation and review protocol |
| `docs/CODEX_SKILLS.md` | Lean, on-demand skills/tools and context strategy |
| `harness/STATUS.md` | Current phase, acceptance status, decisions and blockers |
| `harness/phases/00-core.md` | First phase specification with acceptance tests |
| `harness/phases/01-server.md` | Server and response-header phase specification/evidence |
| `harness/phases/02-security.md` | Generic security phase specification/evidence |
| `harness/phases/03-dns-email-hosting.md` | DNS, email and hosting phase specification/evidence |
| `harness/phases/04-cms-wordpress.md` | CMS and WordPress phase specification/evidence |
| `harness/phases/05-seo-html-content.md` | SEO and HTML/content phase specification/evidence |

The checklist is based on publicly documented functionality of the reference product, not access to its private implementation or a verified exhaustive field-by-field live report. Do not claim parity until the coverage gate in the plan is complete.

No user account, database, queue, LLM, billing, paid API, full-site crawl or WordPress agent/plugin in the MVP. The scanner inspects public resources and reports evidence and limitations; it is not a penetration test, legal compliance certification or complete inventory of hidden plugins.
