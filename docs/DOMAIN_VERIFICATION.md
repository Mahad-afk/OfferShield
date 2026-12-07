# Domain verification

The verification service reports public registration and mail-routing facts.
It does not decide whether a recruiter or offer is legitimate. Listing text and
the email's local part are never sent to the lookup providers.

## API and service interface

The frontend calls this endpoint only after the person explicitly requests a
lookup. Analyzing a listing never calls it automatically.

```http
POST /api/v1/verify-domain
Content-Type: application/json

{"value":"https://careers.example.com/jobs","kind":"company"}
```

`kind` is `company` (the default) or `email`. `value` is a nonempty string of at
most 2,048 characters; email inputs are further limited to 254 characters.
Unknown fields and invalid inputs return HTTP 422. Provider failures return
HTTP 200 with independent `rdap` and `mx` statuses so a timeout is not mistaken
for a negative result. Rate or concurrency limits return HTTP 429 with a plain
`detail` string and an integer `Retry-After` header. If application startup did
not initialize the service, the endpoint returns HTTP 503.

The API lifespan owns the shared HTTP client and cache connections and closes
them during shutdown. It strips URL paths, queries and email local parts before
passing a normalized hostname to the verification service. The service is also
usable independently from asynchronous code:

```python
from offershield.verification import DomainVerifier, InvalidDomain

verifier = DomainVerifier()  # Keep one instance to reuse its bounded cache.

try:
    result = await verifier.verify("https://careers.example.com/jobs")
except InvalidDomain:
    # Return a validation response; do not turn malformed input into a flag.
    ...
else:
    payload = result.as_dict()
```

For a recruiter email use `await verifier.verify(address, kind="email")`.
`normalize_domain(value, kind=...)` is also available independently. This lower
level interface does not impose HTTP rate limits; other callers must supply
their own limits. The public endpoint accepts only one domain per request.

Runtime requirements are `httpx>=0.27,<1.0`, `dnspython>=2.8,<3`,
`idna>=3.10,<4`, `tldextract>=5.3,<6` and `redis>=6.2,<9`.
The suffix extractor uses its bundled Public Suffix List snapshot:
there is no startup download or writable suffix-cache directory. Update the
dependency deliberately when refreshing suffix data.

## Result contract

Each result includes the normalized `domain`, `registration_domain`,
`checked_at`, `cache_hit`, and independent `rdap` and `mx` checks.

| Check | Available result | Other outcomes |
| --- | --- | --- |
| RDAP | Registry source URL, UTC registration timestamp and whole elapsed days | Missing or conflicting date, unsupported suffix, timeout, redirect, bad response, or a registry 404 |
| DNS MX | Sorted priority/host records and whether a valid null MX is present | No MX records, DNS name not found, timeout, or resolver error |

Statuses are `available`, `not_found` and `unavailable`; `reason` provides a
stable machine-readable explanation. Unavailable checks have no invented age
or empty-result success. A failed RDAP request does not hide a successful DNS
lookup, or the reverse.

Registration is queried for the registrable parent domain. For example,
`careers.company.co.uk` identifies `company.co.uk`. DNS MX is queried for the
exact supplied hostname. Private hosting suffixes are excluded from registration
extraction: a site under `github.io` reports the registration of `github.io`,
not the age of a particular user's site. Display both names so that a provider's
registration age is not mistaken for a recruiter's operating history.

Only a top-level RDAP `registration` event is used. A `last changed` event is
not a creation date. Missing time zones, future dates, mismatched domain objects
and conflicting registration dates return unavailable. A registry 404 means
that this query did not find a record; it is not proof that an employer does
not exist.

An empty MX answer does not prove a domain cannot receive email: SMTP can fall
back to address records. A valid null MX (`0 .`) is a separate explicit signal
that the domain declares no mail service. An MX record does not verify a
particular mailbox or the sender's identity.

## Network boundary

Input URLs are parsed only to extract a hostname. The service does not visit
their paths, query strings, redirects or websites. It rejects IP literals,
single-label/internal/special-use names, credential-bearing URLs, unsupported
schemes, malformed labels and unknown public suffixes. Internationalized names
are normalized with IDNA.

The initial RDAP routing table supports `.com`, `.net`, `.org`, `.app` and
`.dev`. Its HTTPS registry endpoints were checked against IANA's bootstrap
registry on 2026-12-08. Other suffixes return `unsupported_suffix`; DNS MX can
still run. Extending coverage requires a reviewed registry entry, rather than
following a URL supplied by a listing or a response body.

Before contacting one of those fixed registry hosts, the service rejects empty
DNS results and any non-public resolved address. HTTP redirects are disabled,
certificate verification remains enabled, and the default HTTP client ignores
environment proxy configuration. This check does not pin a DNS result to the
subsequent TLS connection; the fixed reviewed host allowlist and certificate
validation remain part of the trust boundary. A production deployment should
also restrict outbound traffic to its intended providers.

RDAP and MX run concurrently. Each has a four-second total budget, including
registry-host resolution and response streaming. HTTP also has per-operation
timeouts. RDAP response bodies are limited to 256 KiB. DNS requests are absolute
and explicitly disable local search-suffix expansion.

The API permits six accepted requests per connection client in a rolling
60-second window and 60 accepted requests across the process in the same
window. Cache hits count toward these limits. At most four lookups can be in
flight; excess requests receive immediate backpressure instead of entering an
unbounded queue. Client history is bounded and expired entries are removed.
Rejected attempts do not expand the history or extend its window.

These request limits are **per API process**, including when Redis is enabled.
The default single-worker deployment fits this scope. Multiple workers or
replicas need a shared gateway or rate limiter before increasing capacity.
Client identity comes from ASGI's connection address; the endpoint does not
trust a caller's `X-Forwarded-For` header. A deployment behind a reverse proxy
must configure the server to trust only that proxy. Otherwise all visitors can
share the proxy's limit; trusting arbitrary proxies would permit spoofing.

## Caching and failure handling

The default cache is an in-memory LRU with at most 256 domains per process.
Successful/not-found results expire after five minutes; results containing an
unavailable check expire after 30 seconds so temporary failures can recover.
The original observation timestamp is preserved on a cache hit. The cache
stores domain facts, not pasted messages or full email addresses.

Set `REDIS_URL` to an operator-controlled `redis://` or `rediss://` URL to enable
the Redis adapter. With no value configured, the app uses the memory cache.
Redis keys use the `offershield:domain:v1:` prefix and the normalized public
hostname. Values are versioned JSON containing the observation and its expiry;
Redis receives a matching millisecond TTL. No pickle or executable
deserialization is used. Query options in the connection URL are rejected so
they cannot override the configured timeouts.

Each Redis operation has a 250-millisecond total budget, with 200-millisecond
socket/connect timeouts, no automatic retries, and at most eight connections.
The adapter stores observations in a bounded local fallback before attempting a
write. During a Redis outage, known local observations can still be reused and
cache misses proceed to the normal provider lookups. A cache error cannot
convert an unavailable provider into a successful verification.

Redis reads validate the version, typed result, hostname attribution, reviewed
RDAP source URL, maximum 64 KiB value size and a remaining lifetime of at most
five minutes. Expired data is rejected even if a Redis key was accidentally
retained without a TTL. Loading a shared entry into memory preserves its
remaining lifetime instead of starting a new five-minute period.

`VerificationCache` remains an async `get`/`set` protocol for other adapters.
Operational failures reported as `CacheUnavailable` are ignored by the service.
Neither the memory cache nor the Redis cache is a shared request limiter.

## Validation

From `backend/` after installing the runtime and development dependencies:

```bash
python -m pytest tests/test_verification.py tests/test_verification_api.py tests/test_verification_cache.py -q
python -m ruff check offershield tests
```

The suite uses synthetic RDAP responses through HTTPX's mock transport and real
dnspython MX record parsing. It covers unsafe inputs, suffix handling, redirects,
private destination addresses, missing/future/ambiguous dates, timeouts, distinct
DNS outcomes, null MX, cache expiry/eviction and cache failure. It makes no live
network requests and does not establish current provider availability.

API tests additionally exercise explicit opt-in behavior, rate-window expiry,
spoofed forwarding headers, global capacity, concurrent requests, slot release
after an exception, lifecycle cleanup and bounded Prometheus route/method
labels. Redis adapter tests cover JSON round trips, corrupt and stale entries,
connection failures and cancellation of slow operations.

One integration test uses a real Redis server when `REDIS_TEST_URL` is set:

```bash
REDIS_TEST_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_verification_cache.py -q
```

It checks shared-cache reads and actual server-side TTL expiry, creates only a
unique test key and deletes that key afterward. It never flushes the database.
CI supplies a Redis service; a local run without that environment variable
skips this one test. Normal tests make no public RDAP or DNS requests.

The separate `scripts/observe_domain.py` command makes one live lookup of the
hard-coded public domain `example.com`, with a fresh cache and a six-second
asynchronous budget. Run it from the repository root with an outer process
deadline to cover runtime or resolver shutdown as well:

```bash
timeout 15s python scripts/observe_domain.py
```

It prints JSON with independent provider statuses, reasons, observation time
and elapsed time. It appends the same observation to `GITHUB_STEP_SUMMARY` when
that output path is set. It accepts no target domain, email or Redis URL from
the environment. Provider unavailability is a neutral observation; unexpected
program errors exit nonzero. CI runs this only on main pushes as an optional
observation, separately from the deterministic gate. A provider outage does
not turn a synthetic test into a live-provider success claim.

A bounded live lookup for the public example domain `example.com` was attempted
on 2026-12-08. Both external checks returned `lookup_failed` in the editing
environment. A successful live provider check remains a release validation
step; no live domain-age result was claimed from that attempt.

## Protocol references

- [IANA RDAP bootstrap registry](https://data.iana.org/rdap/dns.json)
- [RFC 9224: finding authoritative RDAP services](https://www.rfc-editor.org/rfc/rfc9224.html)
- [RFC 9083: RDAP objects and events](https://www.rfc-editor.org/rfc/rfc9083.html)
- [RFC 7505: null MX and address-record fallback](https://www.rfc-editor.org/rfc/rfc7505.html)
- [dnspython asynchronous resolver](https://dnspython.readthedocs.io/en/stable/async-resolver-class.html)
- [HTTPX redirects and timeouts](https://www.python-httpx.org/quickstart/)
- [Redis SET expiry options](https://redis.io/docs/latest/commands/set/)
- [redis-py asynchronous client lifecycle](https://redis.readthedocs.io/en/stable/examples/asyncio_examples.html)
