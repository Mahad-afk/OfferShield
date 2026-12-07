# Operations Guide

## Local checks

Run the backend test and lint checks from the repository root:

```bash
python -m pip install -r backend/requirements-dev.txt
(cd backend && python -m ruff check offershield tests ../scripts && python -m pytest -q)
```

If the project exposes the API locally, verify the lightweight operational endpoints:

```bash
curl --fail http://localhost:8000/health
curl --fail http://localhost:8000/metrics
```

## Container smoke check

Build and run the API image locally before treating a container change as ready:

```bash
docker build -t offershield-api:local ./backend
python scripts/smoke_container.py offershield-api:local
```

The script needs Docker and Python 3.11 or newer. It starts the image with a
read-only filesystem, dropped capabilities and a temporary loopback port. It
waits up to 30 seconds for readiness, verifies the runtime UID is not root, and
checks health, a synthetic analysis request and request metrics. The container
is removed on success or failure; failures also print its logs.

To keep the API running for manual checks:

```bash
docker run --rm -p 127.0.0.1:8000:8000 offershield-api:local
```

The `Backend checks` workflow runs both backend checks and this container smoke
test for pull requests to `main` and pushes to `main`. A feature-branch push
needs an open pull request to trigger these checks.

## Release checklist

- Keep secrets out of source control and image layers.
- Confirm the image runs as a non-root user.
- Run the test suite and Ruff before publishing an image.
- Confirm `/health` responds successfully after startup.
- Check `/metrics` is reachable only where operational telemetry is intended to be exposed.
- Review the GitHub Actions result for the commit before merging.

## Current scope

OfferShield currently provides deterministic job-offer risk analysis through the API. AI-assisted reasoning, external domain verification, and production deployment remain follow-up roadmap items.
