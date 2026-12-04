# NetPulse Security Assessment

## Scope

This assessment covers the current FastAPI application, route/service/repository
layers, SQLAlchemy models and database setup, configuration and logging, tests,
and the React dashboard. It records observable controls and gaps; it does not
assume an unimplemented feature is present.

## Findings

| Area | Classification | Evidence and notes |
|---|---|---|
| Authentication | Already protected | `/auth/login` verifies Argon2 hashes, performs dummy verification for unknown users, safely rejects malformed hashes, and issues 30-minute HS256 bearer tokens. Validation requires `sub`, `iat`, and `exp`, verifies the signature with a fixed algorithm, and rejects expired tokens. Protected routes look up the active user on each request. `JWT_SECRET_KEY` is generated into an ignored owner-only `.env` for local use or supplied by deployment secret management; there is no hardcoded fallback. |
| Authorization | Already protected | Device and alert reads and the simulated probe require an active user token; only `admin` may register devices or change status. Current role is queried from the database, so changes take effect without waiting for token expiry. |
| Validation | Already protected | Pydantic validates request bodies and query bounds; login fields, device IDs/names, path IDs, and search text have explicit length limits; device type/status use literals and IP addresses are parsed as IPv4. |
| SQL queries | Already protected | Repository reads use SQLAlchemy `select()` expressions with bound comparisons; no raw SQL or string-built query was found in the reviewed application code. |
| XSS | Already protected | The dashboard renders server data and errors through React JSX text interpolation. No `dangerouslySetInnerHTML`, `innerHTML`, or equivalent raw HTML sink was found in `frontend/src`. Login errors are generic and server error bodies are not injected as markup. |
| Error handling | Already protected | Known device errors map to 404/409 responses, request validation returns framework 422 responses, and unexpected errors are re-raised rather than returned with exception details. Logging records the error type and sanitized stack metadata rather than exception messages. |
| Secrets | Requires review | No credentials or token-signing secrets are embedded in application source. Local `JWT_SECRET_KEY` generation is strong, persisted to ignored `.env`, and restricted to owner read/write. Deployment secret storage, rotation, and backups remain operator responsibilities; the SQLite URL contains no credential. |
| Logging | Already protected | Request logs use route templates and omit query strings and bodies. An allowlist, sensitive-field redaction, hashed device identifiers, and tests for privacy and sanitized exception logging are present. |
| CORS | Already protected | CORS is restricted to explicit configured HTTP(S) origins, with Vite localhost defaults; wildcard origins are rejected. Only `GET`, `POST`, and `PATCH` and the required authorization/content/request-ID headers are allowed, with credentials disabled. Set exact production frontend origins before deployment. |
| Response headers | Already protected | All HTTP responses, including preflight and error responses, carry `nosniff`, `DENY`, and `strict-origin-when-cross-origin` headers. |

## Baseline and change boundary

Before the user-model changes, the backend suite passed **78 tests** and the
frontend production build passed. The repository reference of 54 tests did not
match the actual baseline. The `users` table is added through the existing
`Base.metadata.create_all()` call, preserving existing device and alert tables.
No accounts are seeded. The route matrix and operator configuration are
documented in the project README. Probe behavior was checked: it only returns
a simulated result and does not alter a device or create an alert.

The React dashboard now has an in-memory authentication context and token,
posts login and profile requests through the `/api` Vite proxy to port 8001,
gates all protected data loading until profile verification, and aborts active
requests on logout. The token and password are not persisted to browser
storage. Browser checks confirmed the unauthenticated login screen and generic
invalid credentials message, password visibility toggle, password clearing
after submission, and no horizontal overflow at 375px width. Automated checks
confirm both configured localhost Vite origins. The persistent demo accounts
were seeded after local password configuration; live API login and safe
profile responses were verified for both roles. Viewer read access and
write-denial were verified live. Admin write operations were verified by
isolated-database tests to avoid changing persistent inventory. Browser
authenticated flows remain pending.

## Route access matrix

| Route | Access |
|---|---|
| `/health`, `/docs`, `/redoc`, `/openapi.json` | Public |
| `POST /auth/login` | Public |
| `GET /auth/me` | Authenticated active user |
| `GET /devices`, `/devices/summary`, `/devices/{device_id}`, `/devices/{device_id}/probe`, `GET /alerts` | Authenticated viewer or admin |
| `POST /devices`, `PATCH /devices/{device_id}/status` | Admin only |

Validation includes generic `401` responses with `WWW-Authenticate: Bearer`,
`403` on insufficient permissions, and no password material in responses or
logs. Isolated-database tests cover expired, tampered, and incomplete tokens,
inactive/deleted accounts, current-role lookup, CORS, response headers, and
credential redaction. User seeding is tested for missing/weak passwords,
Argon2 hashes, active roles, idempotency, and no overwrite. The test baseline
was **78 passing tests**; latest
verification is **107 passing backend tests** (one upstream
Starlette/httpx deprecation warning) and a successful frontend production
build. The seeder ran twice against the persistent database: first inserted
two accounts, then skipped both existing accounts. Live login/profile and
viewer access checks passed. Verified persistent counts are **15 devices, 0
alerts, and 2 active users** (`admin`, `viewer`); no device or alert records
were changed. The requested backend and frontend ports return HTTP 200, and
the Vite `/api/health` proxy returns HTTP 200 through port 8001.

## Remaining limitations

- Local development uses HTTP; production must use HTTPS.
- MFA is not implemented.
- Refresh tokens and refresh flows are not implemented.
- Password reset/change flows are not implemented.
- There is no global immediate token-revocation list; database user deletion,
  deactivation, and role changes are checked on each request, while a
  compromised token for an otherwise active account remains valid until its
  30-minute expiration.
