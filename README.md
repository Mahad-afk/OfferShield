# OfferShield

[![Backend checks](https://github.com/Mahad-afk/OfferShield/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Mahad-afk/OfferShield/actions/workflows/tests.yml?query=branch%3Amain)

Check a job or internship message and keep a record of what to verify next.
OfferShield shows the wording that triggered a rule, lets you request public
domain facts separately, and gives you a checklist you can save locally.

The findings are signals to investigate. They do not establish that an offer
is fraudulent, or that an offer with no findings is safe.

## Run it

Use Python 3.12 in a virtual environment. From the repository root:

```bash
python -m pip install --require-hashes -r backend/requirements-dev.txt
python -m uvicorn offershield.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. The three example messages are synthetic and can be
used without entering personal information. API documentation is at `/docs`.

To call the scanner directly:

```bash
curl -s http://127.0.0.1:8000/api/v1/analyze \
  -H 'Content-Type: application/json' \
  -d '{"listing_text":"A registration fee is required to apply."}'
```

The response includes an `upfront_payment` finding with `registration fee` as
evidence. Change the message to **We never charge a registration fee.** and the
flag list is empty. Add **A training fee is required.** as a second sentence and
the scanner returns that separate request. These rules cover specific wording
and can still miss context.

To use Docker:

```bash
docker build -t offershield-api:local ./backend
python scripts/smoke_container.py offershield-api:local
docker run --rm -p 127.0.0.1:8000:8000 offershield-api:local
```

## Local staging stack

See [Compose staging and recovery](docs/COMPOSE.md) for the private cache, reverse proxy, monitoring and local alert drill. This is not a public deployment.

## What the checks mean

- **Listing rules** identify supported payment requests, messaging-app contact,
  free email providers and different email/website domains. Each finding has
  visible evidence. These are English-language heuristics with known limits.
- **Domain verification** is a separate action. RDAP can return registration
  information for supported suffixes; DNS can return the exact hostname's MX
  records. Registration age describes the registered parent domain, which may
  differ from the website you are checking.
- **Unavailable checks** stay unavailable. A timeout or unsupported registry
  does not become a low-risk result. Domain age and MX records do not verify a
  mailbox, employer, or person's identity.
- **Checklist and export** help you keep track of your own verification steps.
  Checking a box records your decision; it is not an automated verification.

The optional AI adapter is present as a separately consented, operator-enabled
API endpoint. It is **disabled by default**; the frontend shows a separate
consent-only action when an operator enables it. No
paid provider call has been validated. The standard scanner and domain checks
never send listing text to an AI provider. See [AI boundaries](docs/AI_REVIEW.md).
Employer identity checks remain unconnected. The earlier schema in `schemas/`
is not the active provider contract.

## Data handling

The listing is sent to the API for rule checks. The application does not save
listing text or checklist history. The browser holds the current review in
memory and creates a text download only when requested.

External verification sends a normalized domain to the relevant public RDAP
and DNS services. It does not send the listing or the email's local part.
Domain facts are cached briefly in memory, or in Redis when `REDIS_URL` is
configured. Rate limiting keeps temporary per-client request counts.
Operators must review proxy logs and retention before exposing a deployment.

## Validate changes

```bash
(cd backend && python -m ruff check offershield tests ../scripts && python -m pytest -q)
python -m playwright install --with-deps chromium
python scripts/smoke_frontend.py
```

The Redis integration test uses an isolated database supplied through
`REDIS_TEST_URL`. GitHub Actions provides that service. Browser checks use
synthetic messages and controlled verification responses; they do not claim
that external registries are always available.

CI tests and lints the backend, exercises the browser, builds and smoke-tests
the container, and blocks critical vulnerabilities with Trivy. Publishing runs
only on verified `main` revisions. It checks the image built in the publishing
job before pushing that same image to GHCR under the full Git commit SHA.
No `latest` tag is used.

GHCR packages start private unless their visibility is changed. A successful
push does not establish anonymous download access or a hosted deployment.

## Project notes

- [Release scope and remaining work](ROADMAP.md)
- [Frontend behavior and browser checks](docs/FRONTEND.md)
- [Domain verification boundaries](docs/DOMAIN_VERIFICATION.md)
- [Operations](docs/OPERATIONS.md)
- [Deployment and rollback](docs/DEPLOYMENT.md)
- [Progress](PROGRESS.md)

### Updating dependencies

The `.in` files contain the selected ranges; the `.txt` files pin the resolved
versions and hashes. Update them together using Python 3.12 and `pip-tools`:

```bash
cd backend
python -m piptools compile --generate-hashes --strip-extras -o requirements.txt requirements.in
python -m piptools compile --generate-hashes --strip-extras -o requirements-dev.txt requirements-dev.in
```

Run the full validation after updating a lock. Do not edit hashes by hand or
skip a vulnerability check to publish a release.
