# Compose staging and recovery

This is a local single-host demonstration, not a hosted service. From the repository root on a Docker Compose v2 host:

```bash
export GRAFANA_ADMIN_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
docker build -t offershield-api:local ./backend
docker compose config --quiet
docker compose up -d
```

Open http://127.0.0.1:8080 for the app, http://127.0.0.1:9090 for Prometheus,
and http://127.0.0.1:3000/d/offershield-overview for the provisioned Grafana
dashboard. Grafana is a loopback-only anonymous viewer demonstration. Do not
expose these ports to untrusted networks. The API and Redis have no published
ports; Redis uses an internal network and a bounded, disposable cache.
The proxy allows only the review routes, disables access logging, limits
requests and bodies, and strips forwarded identities. The API intentionally
ignores forwarded headers, so all proxied domain lookups share its conservative
per-client limit. Public deployment needs TLS, authenticated monitoring,
reviewed proxy trust, abuse protection, and log retention.

Run `python scripts/smoke_stack.py` with free loopback ports and no existing
stack on those ports. The drill builds an isolated local image, checks port
bindings, exercises the real Redis adapter, stops/restarts Redis and the API,
checks Prometheus and Grafana, and observes actual firing/resolved webhook
delivery to a private local receiver. It uses synthetic listings and reserved
example domains. It removes only its own project volumes. No email or external
notification is configured. The alert measures scrape availability, not
every user's experience. The dashboard's API error rate excludes proxy errors.

The four CI gates must pass on the actual PR revision before merge. The
supporting images use version/series tags rather than immutable digests.
The app-only Trivy gate does not scan all support images. Record resolved
digests and assess support-image vulnerabilities before public deployment.

For a registry rollout, first pull the verified full digest (authenticate if
needed), retain the previous image and reviewed configuration, then set
OFFERSHIELD_IMAGE to the new digest and run:

```bash
docker compose up -d api alert-receiver
curl --fail http://127.0.0.1:8080/health
curl --fail http://127.0.0.1:8080/api/v1/analyze -H 'Content-Type: application/json' -d '{"listing_text":"A registration fee is required to apply."}'
```

Check monitoring. If the rollout fails, set OFFERSHIELD_IMAGE back to the
previous verified locally pulled digest and repeat the commands. This drill
tests service recovery, not a two-version registry rollback. No live host
or rollback is claimed. Use `docker compose down` for normal shutdown;
`-v` deliberately deletes the monitoring volumes.
