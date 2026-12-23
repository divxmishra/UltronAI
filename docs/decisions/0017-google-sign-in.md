# 0017 — Sign in with Google

- **Date:** 2026-12-24
- **Status:** Accepted. The developer created the OAuth client (Testing mode, their own account
  as test user). Manually verified 2026-12-24: sign-in with the developer's real Google account works locally.

## Need

CLAUDE.md §5 requires Google sign-in alongside email and password.

## Options

1. **Server-side authorization-code flow (OpenID Connect) with PKCE.** Chosen.
2. Google Identity Services JavaScript button. Rejected: it loads Google's script on our pages
   (CSP, privacy and payload cost) and gives no benefit for a server-session app.
3. An OAuth library (Authlib). Rejected for now: the flow is small, and the standard library
   avoids a new dependency.

## Design

- `/auth/google/start`: random `state`, `nonce` and PKCE verifier (S256). They go in a
  10-minute HttpOnly, SameSite=Lax cookie, signed with HMAC-SHA256 under the app secret. Then
  a 303 redirect to Google with `prompt=select_account` and scopes `openid email profile`.
- `/auth/google/callback`: checks the cookie signature, expiry and `state`. Exchanges the code
  server-to-server with the client secret and verifier, then validates the ID token claims:
  issuer, audience (and `azp`), expiry, issued-at, nonce and `email_verified`. Signature
  verification is skipped because the token comes straight from Google's token endpoint over
  TLS (OpenID Connect Core §3.1.3.7). The cookie is deleted after every attempt.
- **Account resolution:**
  - Known Google subject: that account.
  - Same email, already verified: link to it.
  - Same email, never verified: remove the password, revoke sessions and mark it verified,
    then link. This guards against pre-account-takeover.
  - Email already linked to a different Google account: refused.
  - Otherwise: a new account without a password.
  - Restricted accounts can't sign in.
- **Reauth:** accounts without a password confirm sensitive actions (export, account deletion,
  admin) by signing in with the same Google account. Account deletion accepts that instead of
  a password.
- Redirects only go to in-app paths (`/settings`), never to another site.
- The Google button shows only when `/auth/providers` says Google is configured.

## Configuration

`ULTRON_GOOGLE_CLIENT_ID`, `ULTRON_GOOGLE_CLIENT_SECRET` and `ULTRON_PUBLIC_BASE_URL` go in
`.env` (never committed). The redirect URI registered with Google is
`http://localhost:8000/api/v1/auth/google/callback` locally. Production needs its own HTTPS
URI and, before public use, the consent screen published (Google may require verification).

## Limitations

- In Testing mode only listed test users can sign in. This is fine for development.
- Reauth through Google proves control of the Google session, not a freshly typed password.
- No Google account unlinking yet (V1 has no UI for it).

## Evidence

- [Using OAuth 2.0 for Web Server Applications](https://developers.google.com/identity/protocols/oauth2/web-server)
- [OpenID Connect | Sign in with Google](https://developers.google.com/identity/openid-connect/openid-connect)
