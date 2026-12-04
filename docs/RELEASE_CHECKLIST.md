# Release Checklist

Use this checklist before merging or publishing an OfferShield backend image.

## 1. Validate the source tree

Run from the repository root:

    pytest
    ruff check .

Both commands must finish successfully. Do not treat a local-only result as a substitute for the GitHub Actions check for the exact commit.

## 2. Validate the image

    docker build -t offershield-api .
    docker run --rm -p 8000:8000 offershield-api

In a second shell:

    curl --fail http://localhost:8000/health
    curl --fail http://localhost:8000/metrics

Stop the container after the smoke test.

## 3. Check CI

Open the **Backend checks** workflow for the exact commit and confirm the run is completed with a successful conclusion. If the run is missing, still running, or failed, do not publish or merge.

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
