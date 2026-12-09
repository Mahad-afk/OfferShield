# Deployment notes

## Current boundary

The same container serves the FastAPI backend and minimal frontend. CI can
publish a checked image to GHCR; no VM deployment is configured. A registry image,
a public demo and a production deployment are different outcomes. Record each
only after it has been verified.

## Validate a candidate

Follow the [release checklist](RELEASE_CHECKLIST.md). Confirm the four PR gates
pass for the actual candidate commit, then inspect the `main` run and its
`publish-image` result after merge. Record the full source SHA and the published
`sha256:` digest. Use that digest for deployment so an overwritten tag cannot
silently change the running artifact.

For a local build:

```bash
docker build --pull -t offershield-api:local ./backend
python scripts/smoke_container.py offershield-api:local
```

For a published image, replace `VERIFIED_DIGEST` with the digest from the
successful publishing job before running:

```bash
docker pull ghcr.io/mahad-afk/offershield@sha256:VERIFIED_DIGEST
docker run --rm -p 127.0.0.1:8000:8000 \
  ghcr.io/mahad-afk/offershield@sha256:VERIFIED_DIGEST
```

A new GHCR package starts private. An authenticated publish is not evidence that
anonymous pulls work. Check the package's visibility and pull access explicitly;
do not change account/package settings as a side effect of a source-code update.

## Configuration and network requirements

- Keep provider credentials and tokens outside the image and repository. Do not
  add real values to example files, logs, workflow output or progress notes.
- `REDIS_URL` is optional. Use a private Redis endpoint and appropriate transport
  protection for the deployment network. Cache errors fall back locally.
- RDAP uses reviewed HTTPS registry endpoints; MX uses the host's DNS resolver.
  Test both from the actual deployment network. A fixture-based test cannot
  establish that an egress policy permits those requests.
- Put TLS, request/body limits and an explicit proxy trust boundary in front of
  the service. Keep cache and monitoring ports private. The built-in lookup
  limits are per process, not a cluster-wide quota.
- Review proxy/access-log retention. The application does not persist submitted
  listings, but deployment logging is a separate configuration responsibility.

The [local Compose stage](COMPOSE.md) includes the reverse proxy, private cache,
monitoring and an outage/recovery alert drill. A cloud host/account, DNS control
and any paid resource need actual availability and authorization before an
automatic public deployment can be enabled.
See [the three-day roadmap](../ROADMAP.md) for the remaining acceptance checks.

## Rollback

Keep the last verified image digest and its configuration before deploying a new
one. On a failed rollout, stop the new instance and start the previous digest,
then check health, a synthetic analysis and the expected monitoring signal.
Record what failed and the restored digest. A rollback command has not been
validated against a VM until that VM exists and the drill has actually run.
