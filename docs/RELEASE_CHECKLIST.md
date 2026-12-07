# Release Checklist

Use this checklist before merging or publishing an OfferShield backend image.

## 1. Validate the source tree

Run from the repository root:

    python -m pip install -r backend/requirements-dev.txt
    (cd backend && python -m ruff check offershield tests ../scripts && python -m pytest -q)

Both commands must finish successfully. Do not treat a local-only result as a substitute for the GitHub Actions check for the exact commit.

## 2. Validate the image

    docker build -t offershield-api:local ./backend
    python scripts/smoke_container.py offershield-api:local

The script checks non-root execution, health, analysis and request metrics. It
uses a read-only container and removes it after the check.

## 3. Check CI

Open the **Backend checks** workflow for the exact commit and confirm both
`test-and-lint` and `container-smoke` succeed. Feature branches need an open PR
against `main` to run this workflow. If either job is missing, still running,
or failed, do not publish or merge.

## 4. Check runtime safety

- Confirm the image does not run the application as root.
- Keep provider tokens and API keys outside the repository and image layers.
- Review whether the metrics endpoint is exposed on the intended network boundary.
- Do not enable external verification or paid hosting without a documented design decision.

## 5. Rollback note

For a failed release, stop the new container and return to the last commit whose backend checks and smoke tests both passed. Record the failed check and the rollback commit in PROGRESS.md.

## Related docs

- [Operations Guide](OPERATIONS.md)
- [Deployment Notes](DEPLOYMENT.md)
