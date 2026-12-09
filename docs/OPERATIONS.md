# Operations guide

## Local checks

Use Python 3.12 and run these commands from the repository root:

```bash
python -m pip install --require-hashes -r backend/requirements-dev.txt
(cd backend && python -m ruff check offershield tests ../scripts && python -m pytest -q)
python -m playwright install --with-deps chromium
python scripts/smoke_frontend.py --artifacts-dir artifacts/frontend
```

The browser check starts and stops its own API process. It exercises the actual
rule scanner and controlled domain-response fixtures, including failure and
rate-limit states. It does not establish the current availability of external
registry or DNS services. Screenshots contain synthetic examples only.

The Redis integration test runs when `REDIS_TEST_URL` is set to a disposable
Redis database. CI supplies a dedicated Redis service at
`redis://127.0.0.1:6379/15`. Do not point this test at a production cache.

Start the app for manual checks:

```bash
uvicorn offershield.main:app --app-dir backend --host 127.0.0.1 --port 8000
curl --fail http://127.0.0.1:8000/health
curl --fail http://127.0.0.1:8000/metrics
```

Open `http://127.0.0.1:8000` for the frontend and `/docs` for the API contract.

## Domain lookup configuration

`POST /api/v1/verify-domain` is a separate, explicit action. An ordinary analysis
request never starts external lookups. The service contacts fixed registry
providers and DNS for domain facts; it does not visit a submitted company URL.
See [Domain verification](DOMAIN_VERIFICATION.md) for the network boundary,
provider coverage, response meanings and validation limits.

Without `REDIS_URL`, the API uses a bounded in-memory cache. Set `REDIS_URL` to a
private `redis://` or `rediss://` endpoint to share cached facts. Redis timeouts
fall back to the local cache; provider failures remain visible as unavailable.
Redis should never be exposed directly to the public internet. The cache stores
normalized domain facts, not the pasted listing or a full recruiter address.

Lookup limits are six requests per client per minute, sixty requests per API
process per minute, and four in-flight lookups per process. These limits include
cache hits. They provide backpressure for the initial single-process service;
they are not a shared multi-replica limiter. Configure trusted proxies explicitly
before relying on client addresses, and apply edge request/body limits before
public deployment. Do not trust arbitrary forwarded headers.

## Container smoke check

```bash
docker build --pull -t offershield-api:local ./backend
python scripts/smoke_container.py offershield-api:local
```

The script needs Docker and Python 3.11 or newer. It starts the image with a
read-only filesystem, dropped capabilities, no-new-privileges and a temporary
loopback port. It waits up to 30 seconds for readiness, verifies that the runtime
UID is not root, and checks the frontend assets, health, a synthetic analysis
request and request metrics. The container is removed on success or failure;
failures also print its logs.

To keep the image running for manual checks:

```bash
docker run --rm -p 127.0.0.1:8000:8000 offershield-api:local
```

## CI and image publication

The `Backend checks` workflow runs on pull requests to `main` and pushes to
`main`. A feature-branch push needs an open pull request to trigger these checks.
The required source and runtime jobs are:

| Job | Evidence |
| --- | --- |
| `test-and-lint` | Hashed dependency installation, Ruff, unit/API tests and a real Redis integration test |
| `frontend-smoke` | Chromium exercises the frontend, exports, failure states and narrow viewports |
| `container-smoke` | Multi-stage image build, non-root runtime smoke check and Trivy scan that fails on critical vulnerabilities |
| `compose-smoke` | Loopback proxy, private Redis and monitoring, cache outage/recovery, real host metrics, dashboard queries, and firing/resolved local alert delivery |

On a successful `main` push, `publish-image` builds and runs the same smoke/scan
procedure on its own image, then pushes that exact local image as
`ghcr.io/mahad-afk/offershield:<full-commit-sha>`. It records the resulting registry
digest in the job summary. It never publishes a `latest` tag. Only this main-only
job receives package-write permission; PR jobs do not.

A successful push does not prove that anonymous users can pull the package or
that a service is deployed. GitHub initially creates container packages as
private. Verify package visibility and the actual deployment separately.

The main-only `Observe live public domain providers` step makes one bounded
`example.com` lookup and records independent RDAP/MX outcomes in the job summary.
It is deliberately separate from the deterministic gates: external-provider
unavailability does not fail a unit test. Inspect its actual result before
claiming that lookup connectivity works from the runner or deployment network.

## Operational boundaries

The [Compose stack](COMPOSE.md) keeps `/metrics` behind the private monitoring
network and denies it at the app's reverse proxy. Metric labels use route
templates rather than arbitrary request paths; listing text, emails and domains
are not metric labels. Prometheus, Grafana and Node Exporter cover API and host
measurements. Alertmanager sends firing and resolved events to a private local
receiver; no external notification destination is configured.

External alert delivery, optional AI reasoning and VM deployment are still
tracked in [the release roadmap](../ROADMAP.md). There is no configured cloud
host, paid provider or LLM credential in this repository.
