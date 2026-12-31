# Codex skills and tools — minimal on-demand setup

## Recommended development environment

Use VS Code with the official Codex extension, open the extracted project root, and sign in. The extension can work agentically on scoped files and run commands subject to permissions. Keep the terminal, Python debugger, Git diff and Swagger UI available. Codex Desktop/CLI can also follow these repository instructions; no need to run both simultaneously against the same working tree.

Start with the extension, installed Python/Git, and the documents in this pack. Do not install a large AI toolchain just to begin. Verify actual environment and extension settings rather than assuming a specific model, mode or capability is available. Use workspace-scoped access; allow safe local tests/edits, not unrestricted permission across your machine. Network/package installation may require separate approval.

## Skills: activate only by phase

Skills are reusable procedural guidance, not additional runtime libraries. These are recommended workflows/skill candidates, not a claim that the named skills are preinstalled or implemented. Use existing relevant skills if available, otherwise create only when repeated work warrants it.

| Skill/workflow | Use when | Outputs and rules |
|---|---|---|
| Python/FastAPI engineering | Core, routers, validation, contracts | Focused implementation, typed schemas, smallest dependency set |
| Test-driven module verification | Every active phase, especially a repeating test/fix workflow | Fixtures, targeted tests, regression, genuine evidence, bounded repair |
| Secure external scanner review | Core/security/network/browser gates | SSRF/redirect/egress controls, limits, redaction, authorized read-only behavior; fail closed |
| Website/WordPress fingerprinting | CMS/plugins/themes/builders | Independently authored signatures, version confidence, no hidden inventory claims |
| Advisory correlation | Vulnerability phase | Approved free/licensed feed, version boundary tests, no exploitation |
| Playwright browser verification | Browser/privacy/accessibility and UI phase | Isolated network/capture, synthetic fixtures, bounded resources, screenshot/UI verification |
| Tailwind/accessibility frontend | Final frontend only | Minimal original responsive UI, semantic markup, safe report rendering |
| Harness review | When repeated workflow failure is identified | Small improvements to tests/status/gates, not a new orchestration system |
| Module status report | Whenever the user asks for status, progress, or what remains | Evidence-based table covering every major phase; no phase transitions or tests |

The first two workflows are already represented in AGENTS.md and CODEX_WORKFLOW.md. The scope-specific rules reside in ENGINEERING_STANDARDS.md and AUDIT_CHECKLIST.md. Avoid empty skill wrappers that duplicate documents.

The project-local `.agents/skills/module-status-report/SKILL.md` defines the recurring status table and its evidence labels.

## Optional repository skill creation

If you repeatedly perform a workflow with distinct steps, ask Codex's available `$skill-creator` to propose a concise project-scoped skill (official convention for the current installation may use `.agents/skills/<name>/SKILL.md`; check current docs/settings). Prefer one focused reusable workflow over numerous generic roles. Keep metadata short, optional reference material external, and test it on synthetic tasks. Do not create or install skills automatically merely because they are suggested here.

Example prompt after the need is real:

> Use the available skill-creator workflow to propose a project-local skill called scanner-phase-verification. It should apply only when validating an authorized Inspect WP module, use existing AGENTS.md and docs/CODEX_WORKFLOW.md, run deterministic targeted and regression tests, record actual evidence, enforce the default repair budget and stop at the developer review gate. Do not implement application code or install third-party tools. Confirm the intended path and show what you would add first.

Possible second custom skill later: `external-scanner-safety-review`, triggered only by fetch/network/browser/security changes. It references the existing standards and verifies the safety gate; it never runs live probing by default. Evaluate each skill for trigger accuracy, outcome quality, and reduced duplicated context. Retire skills if built-in behavior is sufficient.

## Tools — scoped by need

- Local Python, Git, VS Code terminal/debugger and FastAPI's generated OpenAPI UI. No required MCP server in MVP.
- HTTPX mocks/fixture server and selected test runner. Postman optional for manual API validation.
- Web/official documentation when uncertain; no scraping private comparator implementation. Only approved public vulnerability metadata/data.
- Playwright only when its phase is active; use fixture targets and the approved isolated browser egress policy.
- Optional official docs/MCP (e.g. installed documentation connector) only if available and it materially saves time; no mandatory external service or API key.
- GitHub integration optional; private repository and explicit push permissions. No requirement to connect a provider initially.

## Useful official references

- VS Code IDE extension: https://learn.chatgpt.com/docs/ide
- Permissions: https://learn.chatgpt.com/docs/permission-modes
- Long horizon milestone workflow: https://developers.openai.com/blog/run-long-horizon-tasks-with-codex
- Right-sizing skills and instructions: https://developers.openai.com/blog/rethinking-skills-and-prompts-for-gpt-6-astra
- Skill testing: https://developers.openai.com/blog/eval-skills
- Harness practices: https://developers.openai.com/cookbook/examples/codex/workflow_review/readme

This file recommends practical workflows; no specific third-party skill installation or autonomous permission change is included in the ZIP.
