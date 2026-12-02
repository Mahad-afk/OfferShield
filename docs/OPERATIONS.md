# Operations Guide

## Local checks

Run the backend test and lint checks from the repository root:

```bash
pytest
ruff check .
```

If the project exposes the API locally, verify the lightweight operational endpoints:

```bash
curl http://localhost:8000/health
curl http://localhost:8000/metrics
```

## Container smoke check

Build and run the API image locally before treating a container change as ready:

```bash
docker build -t offershield-api .
docker run --rm -p 8000:8000 offershield-api
```

Then repeat the health check against `http://localhost:8000/health`.

## Release checklist

- Keep secrets out of source control and image layers.
- Confirm the image runs as a non-root user.
- Run the test suite and Ruff before publishing an image.
- Confirm `/health` responds successfully after startup.
- Check `/metrics` is reachable only where operational telemetry is intended to be exposed.
- Review the GitHub Actions result for the commit before merging.

## Current scope

OfferShield currently provides deterministic job-offer risk analysis through the API. AI-assisted reasoning, external domain verification, and production deployment remain follow-up roadmap items.
