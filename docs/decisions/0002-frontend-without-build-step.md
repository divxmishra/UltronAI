# 0002 — Frontend: HTML5, CSS3 and ES modules with no build step

- **Date:** 2026-12-15
- **Status:** Accepted (locked by CLAUDE.md §2)

## Decision
- FastAPI serves static files from `frontend/` via `StaticFiles`. There is no Node toolchain.
- CSS is split into `tokens.css` (design tokens and themes), `base.css` (reset and shared
  components) and per-page stylesheets.
- JavaScript uses ES modules under `js/core/` (shared) and `js/pages/` (one entry per page). The
  authenticated app adds `js/features/<area>/` in Phase 1.
- The Content-Security-Policy forbids inline scripts and styles. Theme bootstrapping therefore
  runs from a tiny external synchronous script, `js/core/theme-init.js`, to avoid a theme flash.
- Fonts come from the system font stack, so there are no third-party font requests. This is
  better for privacy and for slow mobile data. `Noto Sans Devanagari` is included in the stack
  for Hindi.
- Browser tests use Playwright for Python with the installed Edge or Chrome and axe-core, so
  no Node or extra browser download is needed.
- Windows `mimetypes` can map `.js` to `text/plain`, which breaks ES modules. The app registers
  JS, CSS, webmanifest and SVG types explicitly, and a test covers this.

## Consequences
Shared header and footer markup is duplicated across the few static pages. The Phase 1 app
shell renders its chrome from JS modules, so this duplication stays confined to public pages.
