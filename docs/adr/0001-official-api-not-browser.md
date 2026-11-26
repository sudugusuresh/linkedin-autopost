# ADR-0001: Publish through the official LinkedIn API, not browser automation

- Status: accepted
- Date: 2026-11-26

## Context
The manual workflow (POST_INSTRUCTIONS.md §5) drives LinkedIn's web composer through
Claude in Chrome, including a file-input workaround for images. Run unattended from a
server IP, browser automation breaks LinkedIn's terms and hits CAPTCHAs and account checks.

## Decision
Use the self-serve "Share on LinkedIn" product: OAuth with `openid profile w_member_social`,
the Images API (`initializeUpload`) and the Posts API (`/rest/posts`) with a pinned
`LinkedIn-Version` in config.yaml. Commentary is escaped for Little Text Format.

## Consequences
- Supported and stable; one HTTP call per step, easy to test with mocks.
- Tokens last 60 days with no refresh token → re-authorise on a laptop (bot reminds 7 days ahead).
- The API publishes immediately and has no scheduling → our bot owns scheduling (ADR-0003).
- A `w_member_social`-only token can't GET `/rest/images` (403), so image polling tolerates 403.
- The version header must be bumped at least yearly.

## Alternatives considered
- Browser automation on the server: ToS risk, brittle, CAPTCHAs.
- Third-party schedulers (Buffer etc.): extra cost, another account holding the token.
