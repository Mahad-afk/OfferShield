# Deployment Notes

## Current deployment boundary

OfferShield is currently packaged as a backend API image and is not connected to a paid hosting provider. Keep deployment validation local or in GitHub Actions until an explicit hosting decision is made.

## Pre-deployment checks

Run these from the repository root:

```bash
python -m pip install -r backend/requirements-dev.txt
(cd backend && python -m ruff check offershield tests ../scripts && python -m pytest -q)
docker build -t offershield-api:local ./backend
```

Do not publish an image or deploy if any check fails.

## Container smoke test

Run the same check used in CI:

```bash
python scripts/smoke_container.py offershield-api:local
```

This checks the non-root runtime, health, analysis and metrics, then removes the
test container. See the [Operations Guide](OPERATIONS.md) for manual startup.

## Secrets and configuration

- Keep API keys, tokens, and provider credentials outside the image and repository.
- Use environment variables or the target platform's secret manager when a deployment target is selected.
- Never add real secrets to example files, logs, workflow output, or progress notes.
- Recheck that telemetry exposure matches the intended network boundary before production use.

## Release decision

A release is ready for the next stage only when:

1. Both jobs in GitHub Actions' `Backend checks` workflow pass for the exact commit.
2. The application process runs as a non-root user.
3. The container smoke check passes with a read-only filesystem.
4. The deployment target, secret handling, and rollback plan are documented.

## Not yet automated

Image publishing, external domain verification, AI-assisted reasoning, and production deployment are intentionally not automated yet. They require a separate design decision and, for hosting, may create cost or credential implications.
