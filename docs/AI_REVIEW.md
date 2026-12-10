# Optional AI review: an explicit consent boundary

This is a provider adapter with synthetic/mock tests only. There is no real
provider credential, live inference validation, or public AI deployment.
The public frontend polls only the availability status on page load. If the
operator enabled the adapter, the UI exposes a separate consent checkbox and
manual request button, with no automatic provider invocation.
The ordinary listing scan and domain lookup routes never send listing text to AI.

## Activation and privacy

An operator must deliberately configure all three environment values on the
API process: OFFERSHIELD_AI_ENABLED=true, OFFERSHIELD_AI_MODEL (a Responses
API-compatible model), and OFFERSHIELD_AI_API_KEY. The default is disabled,
even when a key exists. Never commit, print, or embed this key in a frontend,
Compose file, image, workflow or test fixture.

GET /api/v1/ai-status reports an availability Boolean only.
POST /api/v1/reasoning requires both listing_text (20-5000 characters) and
consent_to_external_processing=true. Unknown fields and absent or false consent
return 422. Disabled configurations return 503 and make no provider call.

When explicitly enabled, the listing text is sent to the fixed OpenAI HTTPS
Responses API endpoint. Redact private names/IDs before submitting and review
the provider's data-handling policies. store=false is set on the request; it
does not override upstream policy. The server never persists the listing or
the returned advice. An enabled call can incur provider charges.

## Safety and operational scope

The provider request uses strict Structured Outputs, at most 650 output tokens,
a 7-second budget, a 64 KiB response limit, no retries and a fixed destination.
Pydantic validates the returned schema and length limits. Every cited quote
must appear verbatim in the submitted listing, and the server derives exact
offsets. Refusals, invented quotations, schema errors and provider outages
return generic unavailable errors. Advice consists of contextual questions,
not a risk probability or proof of fraud. Empty findings do not mean safe.

The per-process limiter allows two requests per ASGI peer, six total per minute
and one concurrent request. This is NOT a durable spend quota or user identity.
Do not enable the AI endpoint on a public deployment without authenticated
users, cost caps and an explicit security review. Reverse-proxy peers can share
the same ASGI connection address; forwarded client headers are not trusted.

## Validation

Run the backend test suite and Ruff. The AI tests use HTTPX MockTransport
and fake API reviewers; they never contact a real provider or spend money.
A live, explicitly authorized provider test and the consented frontend's real
provider path must pass
before advertising AI as a working public feature.

Official contract: https://developers.openai.com/api/reference/resources/responses/methods/create
