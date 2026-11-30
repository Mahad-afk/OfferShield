"""HTTP API for the OfferShield listing scanner."""
from __future__ import annotations

import time
from typing import Annotated

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import Response

from offershield.rules import scan_listing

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

app = FastAPI(
    title="OfferShield API",
    version="0.1.0",
    description="A hybrid job and internship listing risk analysis service.",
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


class AnalyzeResponse(BaseModel):
    flags: list[RuleFlag]
    flag_count: int
    disclaimer: str


@app.middleware("http")
async def record_request_metrics(request: Request, call_next):
    start = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        path = request.url.path
        REQUEST_COUNT.labels(request.method, path, str(status_code)).inc()
        REQUEST_LATENCY.labels(request.method, path).observe(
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
