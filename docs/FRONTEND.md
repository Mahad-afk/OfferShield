# Using the listing checker

The API and frontend run in the same process. There is no frontend build step,
external font, analytics script or browser-side API key.

From the repository root:

```bash
python -m pip install -r backend/requirements-dev.txt
(cd backend && python -m uvicorn offershield.main:app --host 127.0.0.1 --port 8000)
```

Open **http://127.0.0.1:8000/**. The existing Docker image also serves this page;
the container commands are in [OPERATIONS.md](OPERATIONS.md).

## What to try

1. Load **Payment request**, then choose **Check this listing**. The synthetic
   example should show payment language, a messaging-app mention and a free
   email provider, each with the text that triggered the rule.
2. Load **Ordinary internship** and check it. The result says no rules matched;
   it does not describe the offer as safe or verified.
3. Load **Different domains** to see an email / website mismatch. These domain
   strings are compared locally by the API; there is no external lookup.
4. Mark personal verification steps, then download the review notes. The text
   file includes the submitted listing, contact details, findings, limitations
   and checklist marks. It stays on the user's device unless they share it.
5. Edit the listing or a contact field. Results and checklist marks reset, so
   the notes cannot accidentally describe an older version of the inputs.
6. For an optional public lookup, supply a real company URL or recruiter email,
   run the rule scan, and explicitly choose **Look up company domain** or
   **Look up email domain**. Reserved `.example` names used in placeholders are
   rejected by this endpoint. Typing a URL or running the rule scan alone never
   starts a public lookup.

All examples are made up. They are demonstrations of the current rules, not
known scams or independently verified opportunities.
The synthetic company addresses use IANA documentation domains, `example.com`
and `example.org`. Optional lookups describe those domains; they cannot verify
the fictional employer named in a sample.

## Scope and privacy

The rule scan covers payment language, messaging-app mentions, a small
free-email-provider list, and comparisons of supplied email and company
domains. A separate optional action requests public registration and DNS MX
facts. Optional AI reasoning uses a separate consent-only endpoint and is **disabled by default**; no live provider test has been completed. Employer identity checks are **not connected**. A rule
match needs context; the absence of a match does not establish that an offer
is safe.

The browser posts the listing to the same server at `/api/v1/analyze`. This
app does not save listings; only the separate, explicitly consented optional
AI action can send a listing to an AI provider when enabled by the operator. An explicit lookup
posts one selected field to `/api/v1/verify-domain`; the server extracts domain
names before contacting external DNS and RDAP providers. The listing, email
local part and URL path are not sent to those providers. The server can cache
domain facts; it does not cache the pasted listing or full email address.

The checklist and current review are kept in page memory, without cookies or
local storage; they reset on reload or when inputs change. Editing also aborts
an outstanding browser lookup and ignores any late response. Export is an
explicit local download and includes the submitted text plus returned domain
facts or failed-request notes. Export is disabled while a lookup is pending.

## Optional AI consented review

The page checks `GET /api/v1/ai-status` without sending any listing or contact
details. When disabled or unavailable, it hides the consent controls and the
ordinary rule scan continues to work. If an operator explicitly enables a
compatible provider, the page displays a separate checkbox explaining that
the **listing text** (not the recruiter email or company website) will be sent
to OpenAI. The request button stays disabled until the person checks the box
for the current review. Each request consumes consent; editing or loading a
new listing clears it and aborts the prior request.

The frontend validates returned quotes and offsets before displaying
model-generated questions as plain text. Failure, refusal, timeouts and
rate limits are reported without turning them into risk judgments. AI
suggestions and their disclaimer may be included in a *local* review-notes
download only when requested. A no-findings response is never described
as safe. The browser test simulates enabled provider responses; no real
paid provider path or public deployment has been validated. See
[AI_REVIEW.md](AI_REVIEW.md) for limits.

## Reading public domain facts

Registration applies to the **registrable parent domain**, while DNS MX applies
to the **exact supplied hostname**. Both names are displayed. The age of a
hosting provider's parent domain does not establish the age of a user's site
or business. Results include the original observation time, cache status,
registry source URL, and individual lookup statuses and reasons. MX provenance
is labelled as a DNS lookup through the server's resolver; the response does
not identify that resolver's address.

An unavailable registration lookup does not hide a completed MX lookup. A
registry 404 or DNS name not found remains a statement about that query, not
a fraud verdict. A valid null MX explicitly declares no mail service. An empty
MX answer is shown separately because mail can fall back to address records.
Neither registration age nor MX records verify a sender or a particular mailbox.
See [DOMAIN_VERIFICATION.md](DOMAIN_VERIFICATION.md) for provider coverage and
server-side limits.

Validation failures and rate limits appear as recoverable request errors. A
`Retry-After` interval is shown when the API supplies it. Provider failures
returned as `unavailable` remain visible facts with their reason; they do not
become invented zero-day ages or fraud scores.

Results use text nodes for all API-supplied content, including evidence, so
listing text is never rendered as HTML. User-entered URLs are not opened.
The UI includes native labels, keyboard focus states, a loading state, request
timeouts, announced results and errors, and a single-column mobile layout.
JavaScript is required for the form; API documentation remains at `/docs`.

## Files and checks

- `backend/offershield/static/` contains the HTML, CSS and plain JavaScript.
- `backend/offershield/main.py` serves `/` and `/static/` alongside the existing API.
- `backend/pyproject.toml` includes the static assets in Python packages.
- `backend/tests/test_frontend.py` checks page/asset delivery from a different
  working directory and rejects attempts to retrieve backend source via the
  static route. The existing API tests cover the analysis contract.

Run the Python checks from the repository root:

```bash
(cd backend && python -m ruff check offershield tests ../scripts && python -m pytest -q)
```

## Browser smoke check

The browser check uses Playwright as development tooling. It does not add a
browser or Playwright to the API image. Install its official Chromium build:

```bash
python -m pip install playwright
python -m playwright install --with-deps chromium
python scripts/smoke_frontend.py --artifacts-dir artifacts/frontend
```

The script starts a local Uvicorn process, waits for `/health`, exercises the
page with Chromium, then stops the process. To test an already-running app:

```bash
python scripts/smoke_frontend.py --base-url http://127.0.0.1:8000
```

It submits all three examples to the real analysis API, checks evidence and
downloaded notes, verifies keyboard submission and narrow layouts, and checks
recovery after an API error. Public lookup requests are intercepted with
fixtures: available, unavailable, not found, null MX, empty MX, validation
errors and rate limits. The script verifies that ordinary analysis never
triggers a lookup, and that returned source/time/cache details reach the page
and export. These fixtures do not establish live provider availability.

A mocked analysis response contains HTML-like evidence to verify that API
content stays plain text. The script also checks that edits or reloads clear
the review and that the browser makes no direct third-party requests. Optional
screenshots contain synthetic examples only.

A green Python test suite does not establish that the browser smoke check has
passed. Run this command in an environment where Chromium can actually start;
a missing browser or failed download must remain a failed or blocked check.
