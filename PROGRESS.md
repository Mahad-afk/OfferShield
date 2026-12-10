# Progress

## 2026-12-01

- Added API tests for the `listing_text` minimum and maximum length constraints.
- Existing API tests already cover health, metrics, successful analysis, and forbidden extra fields.
- Next focus: improve deployment and operational documentation after confirming the backend checks remain green in GitHub Actions.
## 2026-12-02

- Added `docs/OPERATIONS.md` with local checks, container smoke-test steps, release safety checks, and current roadmap scope.
- No application code was changed in this run; GitHub Actions status for the latest commit was unavailable through the connected workflow-run endpoint.
- Next focus: inspect the repository's deployment configuration and add only validated operational improvements.

## 2026-12-03

- Added `docs/DEPLOYMENT.md` to define the current no-cost deployment boundary, pre-deployment checks, smoke tests, secret handling, and release criteria.
- Latest GitHub Actions backend-check run for the previous commit completed successfully.
- Next focus: verify the repository's actual application layout before making any code or container changes.


## 2026-12-04

- Added `docs/RELEASE_CHECKLIST.md` with source validation, container smoke-test, CI verification, runtime-safety, and rollback steps.
- Confirmed the latest `Backend checks` workflow for commit `e02cb87e627468b1d401c34dec5a9d08a6e4eca2` completed successfully.
- Next focus: inspect the repository's application files before making any runtime changes.

## 2026-12-08

- Added a CI job that builds the API image and checks non-root execution, health, a synthetic listing analysis and request metrics with a read-only filesystem.
- Added `scripts/smoke_container.py` so local checks and CI exercise the same image behavior, with bounded startup waiting and container cleanup.
- Fixed the operational guides to run tests from `backend/` and use `backend/` as the Docker build context.
- Local validation: 14 tests passed (one dependency deprecation warning), Ruff passed, and workflow YAML plus Python syntax checks passed. Docker is unavailable in the editing environment; the PR's `container-smoke` job is the required image validation before merge.
- Next: add the critical-vulnerability scan and SHA-tagged image publishing once this container gate passes.

### Fee wording and first-run example

- Fixed a false positive for explicit fee denials and added regression tests for separate payment requests and independent warning signs in the same listing.
- Added a root README with a Docker quick start and checked the documented examples against the API. The README and API description now describe the current rule-based scanner.

### Usable review flow and release foundation

- Added a minimal frontend with three synthetic examples, visible rule evidence, an interactive verification checklist and a local text export. Input edits clear stale results; provider failures remain visible.
- Added an explicit domain-lookup API with independent RDAP/MX facts, reviewed registry destinations, bounded provider requests, optional Redis caching and per-process request/concurrency limits. Listing analysis never starts external requests.
- Expanded the heuristic regressions with 25 synthetic listing fixtures, accurate text spans, narrower contact matching, fee-denial handling and registrable-domain comparisons. Preserved the regressions merged in PR #2 while integrating this work.
- Added hashed runtime/development dependency locks and CI jobs for real Redis, Chromium, critical-CVE scanning and main-only SHA-tagged GHCR publishing. The publishing job smoke-tests and scans the exact image it pushes.
- Local validation: 208 tests passed, one real-Redis test skipped because no server is configured, Ruff passed, JavaScript syntax and workflow YAML checks passed. One dependency deprecation warning remains. Docker and Chromium are unavailable in this editing environment; those remote CI gates must pass before merge.
- The first PR #3 CI run passed all 209 backend tests with real Redis, the non-root container smoke check (UID 999), and the critical-CVE scan. Chromium exercised the application flow but failed an assertion about the disabled fieldset. The corrected check verifies its native attribute and every actual form control; the latest PR revision must rerun successfully before merge.
- A bounded live provider observation returned independent `unavailable / lookup_failed` results for RDAP and MX locally. CI records a separate main-only observation; fixture tests do not establish external-provider availability.
- The Dec 8–10 release roadmap now separates software readiness, a registry image, a hosted deployment and a user pilot. Compose, private monitoring, tested alert delivery, optional AI and deployment/rollback remain follow-up work.

## 2026-12-09

- Resumed draft PR #4 and preserved its proxy/cache foundation. Added Prometheus, Grafana, Alertmanager, a bounded private webhook receiver, and a Compose outage/recovery smoke gate required before publication.
- The earlier PR head `241b120` passed the three existing CI jobs, which did not exercise Compose. Docker is unavailable locally and the GitHub hostname did not resolve from the editing environment. The new stack is unverified until the new CI job executes. No public deployment or live AI integration is claimed.
- Next: inspect compose-smoke, fix actual failures, verify all gates and then consider merge. Keep external deployment/rollback and provider credentials separate.

### Complete monitoring and receiver health

- Inspected CI run [48232374651](https://github.com/Mahad-afk/OfferShield/actions/runs/48232374651): the Compose outage/recovery drill, browser and container checks passed. Ruff rejected an unused suppression and an implicit subprocess check setting, so backend tests did not run. Fixed both lint errors without changing the gate.
- Found that the private alert receiver inherited the API image's port-8000 health check. Added its own port-9095 health endpoint and Compose override, with 13 HTTP regressions covering health, firing/resolution, malformed or oversized bodies, private-label logging and atomic rejection of invalid batches.
- Added a non-root, private Node Exporter with read-only host mounts and CPU/memory collectors, plus host CPU/RAM dashboard panels. The monitoring network is internal. The API error panel shows zero only while its scrape is healthy.
- Expanded the real Compose gate to check receiver health, exporter collector success, private networks and finite data for all six dashboard queries. It still exercises real Redis fallback/recovery and actual firing/resolved webhook delivery.
- Local validation: Ruff passed; 221 tests passed and one real-Redis test skipped because no Redis server is installed. One dependency deprecation warning remains. Docker is unavailable locally; the updated Compose behavior and complete 222-test suite must pass on the new GitHub Actions revision before merge. PR #4 records the latest CI evidence.
- The next CI run [48234132587](https://github.com/Mahad-afk/OfferShield/actions/runs/48234132587) passed all 222 tests, the browser and the container/Trivy gates. Its Compose gate caught missing loopback bindings after making monitoring internal. Added a separate admin bridge for Prometheus/Grafana while retaining their explicit loopback bindings and the private monitoring network; their outbound-connectivity boundary is documented. The port assertion now names the affected service. The corrected revision must pass the complete gate before merge.

### Verified staging and historical image drill

- PR #4 merged at `18e0464e1d10dba56b583ef5760e2875a94026cb`. All four PR gates passed at `78fb8afd656dc6b847d0c6d08da9e4f9044505be`; [main CI 48234854323](https://github.com/Mahad-afk/OfferShield/actions/runs/48234854323) independently reports all five jobs successful, including Compose and publishing. The PR records 222 backend tests and the published digest `sha256:ec724d45b2f524d95e2d3f52c9dad313456e2917cd79254c10cc45f32f680315`.
- Added a source-built historical image rollback/restore extension to the Compose drill. It uses a pinned known ancestor, verifies actual running image IDs for API and receiver, checks the review flow and receiver health, and rejects replacement of supporting services. Seven focused helper regressions passed in a local Python 3.13 editing environment; the committed suite and full Docker drill require CI validation. GitHub DNS and Docker are unavailable locally.
- Registry digest pull access, full configuration rollback, live deployment, optional AI and real user evaluation remain separate unverified gates.

### Opt-in structured second pass (draft PR #6)

- Added a separately gated API adapter for explicit, consented AI review; defaults off, with no provider URL supplied by users, at most three server-validated exact listing quotes, request budgets and timeouts. Existing listing analysis and domain checks never invoke the adapter.
- Local, no-network evidence: 12 HTTPX MockTransport adapter tests passed. The new API consent/rate-limit regression suite, full backend tests, browser, Docker and Compose checks must pass on PR CI before merge. No real paid provider inference, public consent UI, or identity verification is claimed.
- Next: inspect the draft PR's full CI result, fix any failures, and keep the endpoint disabled for public use pending authenticated quotas and a real-provider contract test.

## 2026-12-10 — Separate optional AI consent UI (PR pending)

- Added a distinct, operator-gated AI questions panel: no listing is sent for
  an ordinary scan, and every optional AI call requires affirmative per-request
  consent. Only the listing text is transmitted; recruiter email and company
  URL are excluded. Editing aborts and clears the request, status and advice.
- The browser suite now simulates both unavailable and enabled AI, verifies
  consent, bounded payload, safe text rendering, local export, and rate failures.
  This is browser/mock validation, not proof of live paid provider inference.
- Keep the default provider-disabled mode and separate external-hosting and
  live-provider gates. Require Ruff, backend/Redis, Chromium, container/Trivy,
  Compose, and post-merge publishing checks before considering this work released.

### Release evidence and reproducible digest check

- Independently inspected main run [48560956699](https://github.com/Mahad-afk/OfferShield/actions/runs/48560956699) at `f709ad6d9f9a7c5bc11a70d06b5926588410b615`: all five jobs passed; backend log reports 244 tests, one warning. Verified the publishing log's digest and Compose firing/resolved and historical rollback messages.
- Added a revision-specific [release evidence record](docs/RELEASE_2026-12-10.md) and offline consistency-check CLI, which rejects wrong SHA, stale attempt, missing or failed gates and ambiguous publication digests. Local targeted suite: 19 passed after correcting a regex boundary that initially skipped adjacent conflicting lines. Full PR CI remains required.
- No GitHub Releases tag, live hosting, anonymous registry pull, paid inference or real user pilot is claimed. No Docker or GitHub DNS in the editing environment. Next: verify this PR and then proceed to the researched RestoreDrill candidate if repository creation is supported; otherwise preserve a tested standalone prototype.
