# Jeseci Smart Learning Academy - Deployment and CI/CD Plan

**Author:** Cavin Otieno  
**Date:** December 29, 2026  
**Scope:** Deployment platform, continuous delivery, the fixes required for a
deployed instance to start and stay usable, and the end-to-end verification of
the feature surface.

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
Both email helpers returned `{"success": True}` when no email password was
configured, logging only that a message "would be sent". The API therefore
reported a successful delivery to the browser while nothing left the process.

**The deployment dependencies were incomplete.** `backend/requirements.txt`
declared `python-jose`, but the authentication modules import `jwt`. A clean
install of the declared file failed at import with
`No module named 'jwt'`.

## Platform Decision

**Render** was selected, and the deciding factor was not pricing but topology.

The project is a monorepo with a React single page application, a Python API
and a PostgreSQL dependency. Render's `render.yaml` blueprint expresses all
three in one declarative file at the repository root. The static site and the
web service are both declared under `services:`, distinguished by
`runtime: static` versus a native `runtime: python`, and the Postgres
instance is declared under a parallel `databases:` list. That single-file
topology matters for a solo maintainer: the entire production shape is
reviewable in a pull request and can be validated against the published JSON
Schema before it ever reaches a dashboard.

The continuous delivery mechanism decided it. Render exposes
`autoDeployTrigger` with three values, `commit`, `checksPass` and `off`,
and `checksPass` makes the platform itself wait on the repository's CI checks
before it deploys. The GitHub Actions workflow is the quality gate and Render is
the delivery mechanism, with no third-party deploy token and no second CI
vendor. The competing patterns are heavier: Fly.io requires a committed
`fly.toml` plus a `FLY_API_TOKEN` secret and a `flyctl deploy --remote-only`
step, while Railway depends on a "Wait for CI" toggle per service or the
Railway CLI driven by its own token.

One subtlety is decisive for the workflow design. Render treats a GitHub check as
passed only when its conclusion is `success`, `neutral` or `skipped`, and it
will not deploy if zero checks are detected for the new commit or if any check
fails. A workflow that fails to start therefore blocks every subsequent
deployment silently: no error, no deploy, no obvious cause. The CI workflow must
be structured so that a check always registers on each commit to the target
branch.

### Free-tier constraints

| Constraint | Effect on the design |
|---|---|
| `preDeployCommand` is a paid-plan feature | The schema bootstrap runs in the application startup path instead. |
| Outbound SMTP is blocked | Transactional email uses an HTTPS API rather than a raw SMTP connection. |
| Free web services spin down after 15 minutes | The static site carries the demonstration traffic, because it is served from a CDN and never sleeps. |
| Free Postgres expires after 30 days | The schema bootstrap is idempotent and re-runnable, so a replacement database is restored with one command. |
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

`backend/scripts/start_api.sh` supervises both processes, waits for the engine
to accept connections before the edge starts, and terminates both when the
service receives a stop signal.

### Identity bridge

The engine authenticates requests against its own session store, which is a
different system from the application token. The application token was
therefore never visible to the walkers. `backend/walker_auth.py` closes that
gap: it patches the engine so that an application token resolves to a user, and
so that the authenticated identity is lifted into the request context that the
walkers read through `request_context.get_user_id()`.

Before the bridge existed, `request_context.set_context()` was never called
from anywhere, so 119 walkers answered "Authentication required" even for a
correctly signed in user, and the walkers that did not check the context
exposed their data to anonymous callers.

The administrative scope is enforced centrally in the proxy rather than in each
walker, because a walker that forgets its own check would otherwise publish
administrative data to anonymous callers.

## Defects Found by the End-to-End Sweep

Every walker was exercised as an anonymous caller, as a student and as a
super administrator, with a payload built from the walker's own field
signature. That surfaced defects that a smoke test never reaches.

| Area | Defect | Repair |
|---|---|---|
| Authentication | The request context was never populated | The engine bridge and the proxy identity injection |
| Authorization | Administrative walkers answered anonymous callers | Central scope enforcement in the proxy |
| Connection pool | `conn.close()` on a pooled connection closes it instead of returning it, so the pool drained after 20 requests | A pooled connection wrapper that returns the connection and rolls back the transaction |
| Transactions | Nine expressions called `cursor.fetchone()` twice, so the second call returned nothing and the expression raised, leaking the connection in a transaction | The single-fetch form |
| Schema | The SQLAlchemy models declare 150 columns and 2 tables that the bootstrap never created | A schema alignment step that derives the difference from the model metadata |
| Model types | Six columns were mapped as `Float` or `Integer` while the database stores text or a UUID | The model declarations now match the schema |
| SQL | Ninety-five statements interpolated `{{DB_SCHEMA}}`, which escapes the interpolation and sends the literal braces to PostgreSQL | Single braces |
| Language | The bare word `null` is not a Jaclang keyword; 48 occurrences broke the walkers that used it | `None` |
| Imports | Five walkers used `datetime` without importing it, and two store modules missed an import | Explicit imports |
| API surface | Seven walkers called store methods that had no module-level wrapper | The wrappers |
| Code execution | `compile_to_ir` invoked `jac compile`, a subcommand that does not exist, and read a binary file as text | `jac build`, with the binary intermediate representation reported as a size |
| Start-up | The launcher kept a stale Jaclang session file, so every walker failed after a restart | The session is rebuilt on start-up |
| Administration | The super administrator bootstrap created an unverified account that could never log in | The account is created verified |
| Users | `get_user_by_id` selected columns from the wrong table and matched the wrong identifier form | A corrected query with joins |
| Data | The user identifier was a string while thirty-one tables store an integer | The proxy resolves the numeric identifier |
| Dead code | Fifteen walkers are defined twice, and the later definition silently wins | Recorded as a code-health issue |

## Verification

The pipeline was validated against a real stack rather than a mock.

- PostgreSQL 16 with the application schema, the role and every table
  provisioned by the bootstrap and by the schema alignment.
- Neo4j 5.26 running locally, with the graph seeded through the walker API.
- The Jaclang walker engine and the FastAPI edge running together behind one
  origin, with the walker contract proxied.
- A registration, verification and sign-in sequence through the browser, with
  every dashboard view loaded from live data.
- A headless browser run against the production bundle: twelve screenshots, no
  console errors and no failed network requests.
- The code execution engine exercised directly: Python execution with its
  output and timing, the execution history, folders, snippet versions, test
  cases, intermediate representation compilation and Jaclang formatting.
- All 265 walkers exercised as three different roles.

The sweep result before and after the repairs:

| Role | Passing before | Passing after |
|---|---|---|
| Anonymous caller | 44 | 63 |
| Student | 47 | 78 |
| Super administrator | 98 | 134 |

The administrative walkers that answered anonymous callers now return a
rejection, and the connection pool no longer exhausts under sustained load.

## Known Gaps

Thirty-seven walkers still call a store function that does not exist. The
community features, the study groups, the saved and liked content, the
notification details, the mentorship, the peer review and the moderation
actions are declared in the Jaclang module but were never implemented in the
stores. The Jaclang service exposes thirty-two of them.

The walkers that remain the source of a validation error were mostly called
with synthetic identifiers that do not exist in the database, so the rejection
is correct behaviour rather than a defect.

The legacy backend suites still report failures that predate this work. They
are reported for visibility and do not block a deployment.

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
