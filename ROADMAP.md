# Release plan

## Three-day v1 sprint: 8–10 December 2026

The release target is a useful verification workflow with a reproducible
delivery path. This is a target, not a statement that the release is complete.
The latest PR, CI results and progress log determine what has actually shipped.

### Day 1: complete the user flow and delivery gates

- Same-origin interface with synthetic examples, readable evidence and a
  checklist export.
- Conservative rule fixes and a labeled synthetic regression corpus.
- Explicit domain checks, bounded timeouts, truthful failure states, cache and
  rate limiting.
- Backend, Redis, browser and container checks; critical-vulnerability gate;
  SHA-tagged image publishing with no package-write token on PR jobs.

### Day 2: make the deployment reproducible

- Compose stack with a reverse proxy and an actual Redis cache path. Keep cache
  and metrics services off public ports.
- Prometheus/Grafana configuration, bounded metrics and one tested local alert.
- Optional structured AI adapter with a strict schema, bounded calls, an
  explicit disabled state and no invented external facts. Real provider
  validation requires a configured, authorized provider.
- Exercise startup, dependency outages and recovery; record the commands and
  observed results.

### Day 3: release and demonstrate

- Run the documented setup from a clean checkout and verify the full user flow.
- Inspect false positives, keyboard/mobile behavior, security configuration,
  image scan and rollback.
- Publish a versioned release and an honest demo/case study once the applicable
  gates pass.
- Deploy to a public target only when hosting, hostname, credentials and costs
  are authorized. Verify the public URL separately from local and CI checks.

## Release checklist

- [ ] Useful workflow passes browser tests on the release revision.
- [ ] Rule and domain-check regressions pass; uncertainty is visible.
- [ ] Real Redis integration and outage fallback are verified.
- [ ] Container runs non-root with the documented runtime restrictions.
- [ ] Critical vulnerability scan passes.
- [ ] Published image is identified by Git SHA and registry digest.
- [ ] Compose, monitoring, alert and recovery checks have recorded evidence.
- [ ] Setup, data handling, limitations and rollback instructions are current.
- [ ] Hosted deployment is verified, or clearly identified as blocked/not deployed.
- [ ] Optional AI provider is verified, or explicitly disabled and not advertised as live.

## Keep these claims separate

**Implemented**, **tested**, **released**, **publicly deployed**, and **tried by
real users** describe different states. A synthetic example or CI run cannot
stand in for adoption, uptime history, accuracy on real scams, or a user pilot.

After the core release is usable and its remaining external prerequisites are
explicit, continue to the next researched project. Terraform/Ansible and a
Kubernetes/GitOps recovery exercise remain later operating projects; they are
not hidden requirements for this initial three-day release.
