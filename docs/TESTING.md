# Testing

Results are reported as passed, failed, not run, blocked (external service unavailable) or
manually verified. Never report a test as passing unless it was run.

## Suites

| Suite | Command | Needs |
|---|---|---|
| Backend unit + integration | `.venv\Scripts\python -m pytest` | DB container for `integration` tests. Without it they are **skipped as BLOCKED**, not passed. |
| Browser E2E + accessibility | `.venv\Scripts\python -m pytest e2e` | Installed Edge (`ULTRON_E2E_CHANNEL=chrome` uses Chrome instead) |
| Lint / format | `ruff check .`, `ruff format --check .` | — |
| Types | `mypy` (strict) | — |
| Dependency audit | `pip-audit -r requirements.txt` | Network |

## What E2E covers (landing and public pages)
- No console errors, failed requests or HTTP 4xx/5xx on load.
- Every link resolves; every in-page anchor exists; no external links.
- Top-bar actions and hero CTAs are visible above the fold at 360, 412, 768 and 1366 px.
- No horizontal scroll at any of those widths.
- axe-core WCAG 2.0/2.1/2.2 A/AA plus best-practice rules, with **zero violations** in dark and
  light themes.
- Keyboard: the skip link is the first tab stop and moves focus to main.
- Theme picker persists across reloads; System clears the override.
- Page-weight budget: landing under 100 KB uncompressed.
- Screenshots are written to `e2e/artifacts/` (git-ignored) for visual review.

## Not yet covered
- Firefox (Playwright's Firefox build needs a separate download).
- Real Android devices: manual verification is planned per phase.
- Visual regression baselines: added once the app shell stabilises (Phase 1).
- DeepEval LLM evaluations: they start when the first LLM workflow exists (Phase 1).
