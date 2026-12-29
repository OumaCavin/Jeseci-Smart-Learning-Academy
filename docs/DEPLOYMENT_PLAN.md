# Jeseci Smart Learning Academy - Deployment and CI/CD Plan

**Author:** Cavin Otieno  
**Date:** December 29, 2026  
**Scope:** Deployment platform, continuous delivery, and the fixes required for a
deployed instance to start and stay usable.

---

## Background

The repository had a working local setup but no reproducible deployment. Four
problems were identified while preparing the pipeline, and every one of them
produced the same user-visible symptom: the deployed application did not load
correctly.

**The frontend could not reach the API in production.** The main API client in
`frontend/src/services/api.ts` ignored `VITE_API_BASE_URL` entirely and
returned a hard-coded placeholder domain for any host that was not localhost.
Two other clients assumed the API was served from the same origin as the SPA,
which is not the case on a platform that hosts the two separately. The build
succeeded, the site loaded, and every API call failed.

**The backend could crash before it bound its port.** The schema bootstrap ran
as a side effect of a module-level import, and every PostgreSQL connection was
opened without a connect timeout. An unreachable database therefore blocked the
import for the operating system TCP timeout, so the process never bound a port
and the platform reported a crash-looping service.

**The verification email was reported as sent when nothing had been sent.**
Both email helpers returned `{"success": True}` when no credentials were
configured, and the API surfaced that as a successful delivery. The user was
told to check their inbox and no message was ever transmitted.

**The deployment dependencies were incomplete.** `backend/requirements.txt`
declared `python-jose`, but the authentication modules import `jwt`. A clean
install of the declared file therefore failed at import with
`No module named 'jwt'`.

## Platform Decision

**Render** was selected, and the deciding factor was topology rather than
price.

The project is a monorepo with a React single page application, a Python API
and a PostgreSQL dependency. Render expresses all three in one declarative
`render.yaml` file at the repository root, and the Blueprint specification
supports exactly the fields this project needs: `rootDir` for a monorepo,
`runtime: static` with a `routes:` rewrite for the single page application,
`runtime: python` with a `healthCheckPath` for the API, and a `databases:`
block for PostgreSQL.

The continuous delivery mechanism decided it. `autoDeployTrigger: checksPass`
makes Render wait for the GitHub Actions checks on the target branch before it
deploys. That turns the CI workflow into the quality gate and Render into the
delivery mechanism, with no third-party deploy token and no second CI vendor.
The alternatives each need more moving parts: Fly.io requires a committed
`fly.toml`, a `FLY_API_TOKEN` secret and a `flyctl deploy` step, while
Railway depends on a per-service "Wait for CI" toggle or the Railway CLI
driven by its own token.

Two free-tier constraints shaped the design and are recorded here because they
are easy to rediscover the hard way.

| Constraint | Effect on this design |
|---|---|
| `preDeployCommand` is a paid-plan feature | The schema bootstrap runs in the application startup path instead, with a bounded retry. |
| Outbound SMTP is blocked on ports 25, 465 and 587 | Transactional email uses an HTTPS API rather than a raw SMTP connection. |
| A free web service spins down after 15 minutes idle | The static site carries the demonstration traffic, because it is served from a CDN and never sleeps. |
| A free Postgres instance expires after 30 days | The schema bootstrap is idempotent and re-runnable, so a replacement database is restored with one command. |
| `VITE_` values are replaced at build time | The API URL is baked into the bundle, so changing it requires a rebuild of the static site. |

## API Architecture

The frontend calls roughly one hundred and eighty `/walker/*` endpoints, and
those are served by the Jaclang walker engine rather than by FastAPI. The
Jaclang runtime is a standard library HTTP server and not an ASGI
application, so it cannot be mounted into FastAPI.

The design keeps a single public origin by running both processes inside one
service. The FastAPI edge owns the REST surface, the health endpoint and the
CORS policy, and forwards the `/walker/*` contract to the walker engine over
the loopback interface. The browser therefore makes cross-origin requests to
one host only, and the platform health check has a single endpoint to poll.

`backend/scripts/start_api.sh` supervises both processes, waits for the
engine to accept connections before the edge starts, and terminates both when
the service receives a stop signal.

## Changes Applied

| Area | Change |
|---|---|
| Frontend | `frontend/src/lib/apiConfig.ts` resolves the API base URL once, from `VITE_API_BASE_URL` first. All four API clients use it. The placeholder domain is gone. |
| Backend boot | Connect timeouts on every PostgreSQL connection, an idempotent schema bootstrap that creates the schema itself, and a FastAPI lifespan handler with bounded retries. |
| Health | `/health` reports the real database state and a `healthy` or `degraded` status. `/db/health` no longer calls a function that only exists in the archived module. |
| CORS | Allowed origins come from `CORS_ORIGINS`. A wildcard origin is only accepted with credentials disabled. |
| Email | An HTTPS transactional provider was added, an unconfigured provider now returns a failure instead of a false success, and the registration response states whether delivery failed. |
| Dependencies | `backend/requirements.txt` now declares every module the API imports, including the authentication library that was missing, and pins the HTTP client below the release that changed its client API. |
| Tests | `backend/tests/test_deployment_health.py` covers the start-up, health, CORS and email behaviours that decide whether a deployment is usable. |

## Continuous Delivery

The workflow at `.github/workflows/ci.yml` runs three jobs.

| Job | Checks |
|---|---|
| Backend quality gate | Compiles every source file, provisions the schema against a PostgreSQL service container, runs the deployment health tests, and proves the API still starts and reports a degraded state when the database is unreachable. |
| Frontend quality gate | Installs the locked dependencies, runs the TypeScript type check, and produces the production bundle. |
| Deployment configuration | Parses `render.yaml` and asserts that the CI gate and the single page application rewrite are still in place. |

The legacy suites under `backend/test_phase4.py` and
`backend/test_quiz_and_analytics.py` still report failures. Those failures
predate this work: they were reproduced on an unmodified checkout of the
previous commit, and their cause is that the tests patch a module attribute
while FastAPI captures the dependency function when the route is declared. The
suites are reported for visibility and do not block a deployment.

Actions are pinned to full commit SHAs and the workflow runs with
`permissions: contents: read`.

## Verification

The pipeline was validated against a real stack rather than a mock.

- PostgreSQL 16 with the application schema, the role and all tables provisioned
  by the bootstrap.
- The Jaclang walker engine and the FastAPI edge running together behind one
  origin, with the walker contract proxied and every request returning 200.
- A full registration, verification and login sequence, producing a signed token.
- A headless browser run against the production bundle: nine screenshots, no
  console errors, no failed network requests, and seventeen walker calls
  returning 200.
- All twenty-two Mermaid diagrams rendered through the official command line
  renderer.

## Next Step

Create the Render resources and apply the blueprint.

1. Push the branch and let the GitHub Actions checks run.
2. In the Render dashboard, choose **New > Blueprint** and point it at the
   repository. Render reads `render.yaml` and creates the static site, the web
   service and the Postgres instance.
3. Provide the values for every secret marked `sync: false`: the
   `RESEND_API_KEY`, the sender address, the Neo4j AuraDB connection details
   and, optionally, the OpenAI key.
4. Confirm the health endpoint answers on the new service address and that the
   static site loads its bundle with the correct API URL baked in.
