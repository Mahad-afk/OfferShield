# Release checklist

Use this checklist for a specific revision. A green local test run does not
replace the GitHub Actions result for the commit being merged.

## Source and browser behavior

```bash
python -m pip install --require-hashes -r backend/requirements-dev.txt
(cd backend && python -m ruff check offershield tests ../scripts && python -m pytest -q)
python -m playwright install --with-deps chromium
python scripts/smoke_frontend.py --artifacts-dir artifacts/frontend
```

- Review the actual diff, dependency changes and any untracked files for secrets
  and unrelated work.
- Exercise the synthetic examples, no-flags state, lookup failures, checklist
  export, edited-input reset and keyboard/narrow-screen behavior.
- Require the real Redis round-trip/expiry test in CI; a local skip means that
  integration is still unverified locally.
- Check the limits in [Domain verification](DOMAIN_VERIFICATION.md). Record any
  live provider probe separately from fixture-based tests.

## CI and image

```bash
docker build --pull -t offershield-api:local ./backend
python scripts/smoke_container.py offershield-api:local
```

Confirm `test-and-lint`, `frontend-smoke`, `container-smoke` and `compose-smoke` succeed on the
latest PR revision. The container job includes the critical-CVE Trivy gate. A
missing, pending or failed job is not a passing gate. Do not weaken the scan or
ignore an unfixed critical vulnerability to get a green result.

The Compose gate runs `python scripts/smoke_stack.py` on a Linux Docker host.
It checks private ports and networks, real Redis reads and recovery, receiver
health, host CPU/RAM metrics, all six dashboard queries, and actual firing and
resolved webhook delivery. This is a local staging/recovery check; it does not
establish public hosting, external alert delivery. CI also requests the source-built historical image
rollback described in [Compose](COMPOSE.md). Require the image-identity and
health assertions for both switches; this is not a registry-digest or live-host
rollback.

After merge, check the `main` run and `publish-image`. That job checks the exact
local image it pushes. Record the full commit tag and registry digest. Verify
anonymous pull access separately if the package is intended to be public.

## Public deployment and operation

- Keep cache and monitoring ports private; configure TLS, request limits and
  trusted proxy addresses for the actual host.
- Keep credentials out of source, images and logs.
- Test a fresh deployment, health, analysis and domain lookups from its network.
- Demonstrate the monitoring dashboard, an alert delivery and recovery, and a
  rollback to the previous verified digest.
- Keep optional AI disabled and visibly unavailable until its real provider and
  structured-response/failure behavior have passed their checks.
- Distinguish software readiness from a live deployment or a user pilot. Do not
  claim an external prerequisite has been met based on local tests.

See [Operations](OPERATIONS.md), [Deployment](DEPLOYMENT.md) and
[the release roadmap](../ROADMAP.md) for configuration and remaining work.
