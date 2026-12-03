# Deployment Notes

## Current deployment boundary

OfferShield is currently packaged as a backend API image and is not connected to a paid hosting provider. Keep deployment validation local or in GitHub Actions until an explicit hosting decision is made.

## Pre-deployment checks

Run these from the repository root:

```bash
pytest
ruff check .
docker build -t offershield-api .
```

Do not publish an image or deploy if any check fails.

## Container smoke test

Start the image locally:

```bash
docker run --rm -p 8000:8000 offershield-api
```

In another shell, verify:

```bash
curl --fail http://localhost:8000/health
curl --fail http://localhost:8000/metrics
```

The health endpoint should return a successful response before the image is considered runnable.

## Secrets and configuration

- Keep API keys, tokens, and provider credentials outside the image and repository.
- Use environment variables or the target platform's secret manager when a deployment target is selected.
- Never add real secrets to example files, logs, workflow output, or progress notes.
- Recheck that telemetry exposure matches the intended network boundary before production use.

## Release decision

A release is ready for the next stage only when:

1. GitHub Actions reports a successful backend-check run for the exact commit.
2. The image builds without modifying the runtime as root.
3. The local health and metrics smoke checks pass.
4. The deployment target, secret handling, and rollback plan are documented.

## Not yet automated

Image publishing, external domain verification, AI-assisted reasoning, and production deployment are intentionally not automated yet. They require a separate design decision and, for hosting, may create cost or credential implications.
