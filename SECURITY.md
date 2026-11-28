# Security Policy

## Reporting a vulnerability

Open a private report via GitHub Security Advisories on this repository, or contact the maintainer through the channel listed at <https://ansapra.com>. Do not open a public issue for an unpatched vulnerability, and do not test against the production instance with data that is not yours.

Expected first response within 7 days. Please include: affected endpoint or file, reproduction steps, and impact.

## Scope

In scope: authentication and session handling, file upload and parsing, prompt handling, the model-facing API surface, stored user data.

Out of scope: the accuracy of model output (see the advisory note below), and the hosting provider's network policy.

## Credential handling rules

1. **No secret in source.** Keys are read from the environment only. A committed key is treated as already compromised.
2. **Rotate, then rewrite history.** Replacing a leaked key in a later commit is not remediation — revoke it first, then purge the commit.
3. **One key per environment.** Local development must use a separate, low-quota key from production.
4. **No key in logs or error bodies.** Errors return a correlation id, not the upstream response.

## Hardening checklist

- [ ] `SECRET_KEY` and `DEEPSEEK_API_KEY` present in env; grepping for `sk-` in the tree returns nothing
- [ ] `SESSION_COOKIE_SECURE=True`, `HTTPONLY=True`, `SAMESITE=Lax` in production
- [ ] `/api/debug/pdf` reachable only by an authenticated admin
- [ ] Rate limits on `/api/interpret`, `/api/generate-charts`, `/api/chat`
- [ ] Per-user token budget enforced
- [ ] Upload ownership verified on `/api/files/<name>`
- [ ] Upload retention sweep and deletion on account removal
- [ ] DOMPurify on every path that writes model output into the DOM
- [ ] CSP, `X-Content-Type-Options: nosniff`, `Referrer-Policy` headers set at the proxy
- [ ] `debug=True` never exposed off loopback
- [ ] Logs at INFO in production; no paper text in logs
- [ ] Dependencies pinned and audited (`pip-audit`)

## Data privacy

The service stores: email, username, password hash (PBKDF2 via Werkzeug), questionnaire responses, reading and conversation history, and uploaded files. Account deletion removes the JSON record; **uploaded files must be deleted explicitly** — this is a known gap tracked in `REVIEW.md`.

## Advisory on model output

Interpretations and answers are generated. They can be confidently wrong, omit a paper's stated limitations, or misattribute a citation. The interface already labels output as AI-generated; this policy does not extend that label into a warranty of correctness. Every claim in a generated interpretation should be checked against the cited passage.
