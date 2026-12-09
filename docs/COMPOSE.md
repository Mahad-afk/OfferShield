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
ports; Redis uses an internal network and a bounded, disposable cache. The
monitoring network is also internal. The API also joins the edge network for
outbound domain checks. Prometheus and Grafana join a separate admin bridge so
Docker can publish their loopback ports; an internal-only network does not
provide those bindings. Those two services retain outbound connectivity through
the admin bridge. Node Exporter, Alertmanager and the receiver remain on the
internal monitoring network only. This setup does not claim per-service egress
filtering for the administration interfaces.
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

The six dashboard panels cover API availability, throughput, p95 latency,
5xx errors, host CPU busy percentage and host RAM usage. The error panel shows
zero for a healthy API with no recorded errors and no data when the API scrape
is down. The drill queries every panel's expression after generating traffic
across scrapes, and requires finite values. It also waits for the receiver's
own Docker health check, which uses port 9095 rather than the API's port 8000.

Node Exporter runs as UID 65534 with CPU and memory collectors only. It reads
the Docker host's `/proc` and `/sys` through read-only mounts, drops all Linux
capabilities and publishes no host port. It needs a Linux Docker host with
those paths available. On Docker Desktop, these metrics describe its Linux VM,
not the physical computer's operating system or the OfferShield container.
The stack never mounts the Docker socket or the host's root filesystem.

The four CI gates must pass on the actual PR revision before merge. The
supporting images use version/series tags rather than immutable digests.
The app-only Trivy gate does not scan all support images. Record resolved
digests and assess support-image vulnerabilities before public deployment.

For a registry rollout, first pull the verified full digest (authenticate if
needed), retain the previous image and reviewed configuration, then set
OFFERSHIELD_IMAGE to the new digest and run:

```bash
docker compose up -d --no-deps api alert-receiver
curl --fail http://127.0.0.1:8080/health
curl --fail http://127.0.0.1:8080/api/v1/analyze -H 'Content-Type: application/json' -d '{"listing_text":"A registration fee is required to apply."}'
```

Check monitoring. If the rollout fails, set OFFERSHIELD_IMAGE back to the
previous verified locally pulled digest and repeat the commands. This drill
also supports a two-image rollback using locally built source revisions:

```bash
python scripts/smoke_stack.py --rollback-ref a04e1693cdcb69bf58cf35982196add2f8026c3b
```

Use a full Git checkout containing the known historical revision. The drill
builds its prior backend in a temporary directory, switches API and receiver
back to that image, then restores the candidate. It checks Docker image IDs,
proxy health, synthetic analysis, receiver health, monitoring, and unchanged
supporting container IDs. This exercises compatible application-image swaps
using current staging configuration; it does not roll back configuration or
pull two existing registry digests. The actual historical-image checks must
pass in CI before claiming the exercise succeeded. No live host is claimed. Use `docker compose down` for normal shutdown;
`-v` deliberately deletes the monitoring volumes.
