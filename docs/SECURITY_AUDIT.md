# BriefReady Security Audit

Audit scope: Flask API, Gemini integration boundary, frontend rendering, configuration, and dependency metadata.

## Fixed controls

| Area | Result |
| --- | --- |
| Gemini API key exposure | `GEMINI_API_KEY` is read only by backend Python code. No frontend reference exists. |
| `.env` tracking | `.env` is excluded by `.gitignore`. This workspace does not contain Git metadata, so remote/index tracking could not be independently verified. |
| Input validation | JSON content type, object shape, string type, empty input, and 10,000-character message limit are enforced server-side. |
| Request size | Flask rejects bodies over 16 KiB with `413`. |
| XSS / unsafe rendering | Frontend API values pass through `escapeHtml` before dynamic HTML insertion. No `eval`, `document.write`, or `insertAdjacentHTML` is used. |
| Security headers | CSP, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, COOP, CORP, and conditional HSTS are set. |
| CORS | No CORS middleware or `Access-Control-Allow-Origin` header is configured. The API remains same-origin by default. |
| API errors | Client responses use safe generic messages; provider exception details are not returned. |
| Gemini timeouts | The SDK timeout remains configured at 30 seconds and timeout failures map to a safe API response. |
| Abuse protection | `/api/analyze` has a 20 requests / 60 seconds per-instance limit and returns `429` with `Retry-After`. Limiter memory is pruned. |
| Logging | Provider and unexpected failures log only exception class names. Submitted client messages and API keys are not logged by application code. |
| Privacy disclosure | The request workspace warns users not to submit passwords, payment details, or confidential client information. |

## Verification performed

```text
18 unit tests passed
Python compilation passed
Security static scan passed
Health endpoint returned 200
Oversized request returned 413
Rate limit returned 429
No-CORS header assertion passed
```

## Dependency status

`requirements.txt` declares Flask and `google-genai` with bounded major versions. `pip-audit` was not installed in this environment, so a live advisory database scan was not available. Run `pip-audit -r requirements.txt` in CI or an approved security environment before release, and commit a lock/constraints file for reproducible deployments.

## Remaining risks

- The in-memory rate limiter is per process/instance. It is not a distributed control on a horizontally scaled or serverless deployment. Use an edge/WAF or shared rate-limit store for production abuse resistance.
- Gemini receives the submitted client request by design. Do not send secrets or regulated personal data; add redaction and retention controls before handling sensitive production workloads.
- CSP currently permits inline styles because the existing design contains inline progress-width styles. Inline scripts remain disallowed. Moving all style attributes to CSS classes would allow removal of `'unsafe-inline'` from `style-src`.
- Dependency ranges are not a substitute for continuous vulnerability scanning and lockfile review.
- This audit does not establish perfect security; production deployment, TLS termination, Vercel settings, DNS, secrets management, monitoring, and organizational access controls require separate review.
