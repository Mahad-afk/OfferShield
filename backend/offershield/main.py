"""HTTP API for the OfferShield listing scanner."""
from __future__ import annotations

import math
import os
import time
from collections import OrderedDict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import FileResponse, Response

from offershield.reasoning import AIAdvice, AIReviewer, ReasoningUnavailable
from offershield.rules import scan_listing
from offershield.verification import (
    DomainVerification,
    DomainVerifier,
    InvalidDomain,
    MemoryCache,
    normalize_domain,
)
from offershield.verification_cache import RedisCache

REQUEST_COUNT = Counter(
    "offershield_http_requests_total",
    "Total HTTP requests handled by OfferShield",
    ["method", "path", "status"],
)
REQUEST_LATENCY = Histogram(
    "offershield_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "path"],
)


class LookupLimitExceeded(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after


class LookupGate:
    """Bounded sliding windows and immediate backpressure for one API process."""

    def __init__(
        self, *, client_limit=6, global_limit=60, window=60,
        concurrency=4, max_clients=1024, clock=time.monotonic,
    ):
        if min(client_limit, global_limit, window, concurrency, max_clients) <= 0:
            raise ValueError("Lookup limits must be positive")
        self.client_limit = client_limit
        self.global_limit = global_limit
        self.window = window
        self.concurrency = concurrency
        self.max_clients = max_clients
        self.clock = clock
        self.clients = OrderedDict()
        self.requests = deque()
        self.inflight = 0

    def enter(self, client: str) -> None:
        now = self.clock()
        cutoff = now - self.window
        while self.requests and self.requests[0] <= cutoff:
            self.requests.popleft()
        for key, stamps in list(self.clients.items()):
            while stamps and stamps[0] <= cutoff:
                stamps.popleft()
            if not stamps:
                del self.clients[key]
        stamps = self.clients.get(client)
        waits = []
        if len(self.requests) >= self.global_limit:
            waits.append(self.requests[0] + self.window - now)
        if stamps is not None and len(stamps) >= self.client_limit:
            waits.append(stamps[0] + self.window - now)
        if stamps is None and len(self.clients) >= self.max_clients:
            waits.append(min(queue[-1] for queue in self.clients.values()) + self.window - now)
        if self.inflight >= self.concurrency:
            waits.append(1)
        if waits:
            raise LookupLimitExceeded(max(1, math.ceil(max(waits))))
        if stamps is None:
            stamps = self.clients[client] = deque()
        stamps.append(now)
        self.requests.append(now)
        self.inflight += 1

    def leave(self) -> None:
        self.inflight -= 1


@asynccontextmanager
async def lifespan(application: FastAPI):
    redis_url = os.getenv("REDIS_URL")
    cache = RedisCache.from_url(redis_url) if redis_url else MemoryCache()
    try:
        async with httpx.AsyncClient(
            timeout=4, follow_redirects=False, trust_env=False,
            limits=httpx.Limits(max_connections=4, max_keepalive_connections=4),
        ) as client:
            application.state.domain_verifier = DomainVerifier(client=client, cache=cache)
            application.state.lookup_gate = LookupGate()
            application.state.ai_reviewer = AIReviewer.from_env(client)
            application.state.ai_gate = LookupGate(
                client_limit=2, global_limit=6, concurrency=1, max_clients=256,
            )
            yield
    finally:
        application.state.domain_verifier = None
        application.state.lookup_gate = None
        application.state.ai_reviewer = None
        application.state.ai_gate = None
        if isinstance(cache, RedisCache):
            await cache.aclose()


app = FastAPI(
    title="OfferShield API",
    version="0.1.0",
    description="Rule-based screening and opt-in domain facts for job and internship listings.",
    lifespan=lifespan,
)

# Restrict this list before exposing the API to a public frontend.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    listing_text: Annotated[str, Field(min_length=20, max_length=20_000)]
    recruiter_email: Annotated[str | None, Field(max_length=254)] = None
    company_url: Annotated[str | None, Field(max_length=2_048)] = None


class RuleFlag(BaseModel):
    code: str
    severity: str
    evidence: str
    explanation: str
    start: Annotated[int | None, Field(ge=0)] = None
    end: Annotated[int | None, Field(ge=0)] = None
    source: Literal["listing_text", "recruiter_email", "company_url"] | None = None


class AnalyzeResponse(BaseModel):
    flags: list[RuleFlag]
    flag_count: int
    disclaimer: str


class ReasoningRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    listing_text: Annotated[str, Field(min_length=20, max_length=5_000)]
    consent_to_external_processing: Literal[True]


class VerifyDomainRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    value: Annotated[str, Field(min_length=1, max_length=2048)]
    kind: Literal["company", "email"] = "company"


@app.middleware("http")
async def record_request_metrics(request: Request, call_next):
    start = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        route = request.scope.get("route")
        path = getattr(route, "path", "__unmatched__")
        method = request.method if request.method in {
            "GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "TRACE", "CONNECT"
        } else "__other__"
        REQUEST_COUNT.labels(method, path, str(status_code)).inc()
        REQUEST_LATENCY.labels(method, path).observe(
            time.perf_counter() - start
        )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/api/v1/analyze", response_model=AnalyzeResponse)
def analyze_listing(payload: AnalyzeRequest) -> AnalyzeResponse:
    flags = scan_listing(
        payload.listing_text,
        recruiter_email=payload.recruiter_email,
        company_url=payload.company_url,
    )
    return AnalyzeResponse(
        flags=flags,
        flag_count=len(flags),
        disclaimer=(
            "These signals are not proof of fraud. Verify the employer and "
            "opportunity independently before sharing information or money."
        ),
    )


@app.get("/api/v1/ai-status")
def ai_status(request: Request) -> dict[str, bool]:
    reviewer = getattr(request.app.state, "ai_reviewer", None)
    return {"available": bool(reviewer is not None and reviewer.available)}


@app.post("/api/v1/reasoning", response_model=AIAdvice)
async def review_with_ai(payload: ReasoningRequest, request: Request) -> AIAdvice:
    """The only listing-to-AI route, never invoked by ordinary analysis."""
    reviewer = getattr(request.app.state, "ai_reviewer", None)
    gate = getattr(request.app.state, "ai_gate", None)
    if reviewer is None or not reviewer.available or gate is None:
        raise HTTPException(status_code=503, detail="Optional AI review is not enabled.")
    client = request.client.host if request.client else "unknown"
    try:
        gate.enter(client)
    except LookupLimitExceeded as error:
        raise HTTPException(
            status_code=429, detail="AI request limit reached.",
            headers={"Retry-After": str(error.retry_after)},
        ) from error
    try:
        try:
            return await reviewer.review(payload.listing_text)
        except ReasoningUnavailable as error:
            raise HTTPException(
                status_code=503, detail="AI review was unavailable; use the rule findings."
            ) from error
    finally:
        gate.leave()


@app.post("/api/v1/verify-domain", response_model=DomainVerification)
async def verify_domain(payload: VerifyDomainRequest, request: Request) -> DomainVerification:
    try:
        domain = normalize_domain(payload.value, kind=payload.kind)
    except InvalidDomain as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    verifier = getattr(request.app.state, "domain_verifier", None)
    gate = getattr(request.app.state, "lookup_gate", None)
    if verifier is None or gate is None:
        raise HTTPException(status_code=503, detail="External verification is not initialized.")
    client = request.client.host if request.client else "unknown"
    try:
        gate.enter(client)
    except LookupLimitExceeded as error:
        raise HTTPException(
            status_code=429, detail="Domain lookup limit reached. Please try again shortly.",
            headers={"Retry-After": str(error.retry_after)},
        ) from error
    try:
        return await verifier.verify(domain)
    finally:
        gate.leave()


STATIC_DIRECTORY = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIRECTORY), name="static")


@app.get("/", include_in_schema=False)
def frontend() -> FileResponse:
    return FileResponse(
        STATIC_DIRECTORY / "index.html",
        headers={"Cache-Control": "no-store"},
    )
