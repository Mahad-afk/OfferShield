from fastapi.testclient import TestClient

from offershield.main import app

client = TestClient(app)


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_metrics_endpoint_exposes_request_metrics():
    client.get("/health")
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "offershield_http_requests_total" in response.text


def test_analyze_endpoint_returns_rule_flags():
    response = client.post(
        "/api/v1/analyze",
        json={
            "listing_text": "Send your CV and pay a registration fee before starting.",
            "recruiter_email": "recruiter@gmail.com",
        },
    )
    assert response.status_code == 200
    body = response.json()
    codes = {flag["code"] for flag in body["flags"]}
    assert "free_email_domain" in codes
    assert "upfront_payment" in codes
    assert body["flag_count"] == len(body["flags"])


def test_analyze_endpoint_rejects_extra_fields():
    response = client.post(
        "/api/v1/analyze",
        json={"listing_text": "A sufficiently long listing description.", "admin": True},
    )
    assert response.status_code == 422


def test_analyze_endpoint_rejects_too_short_listing():
    response = client.post(
        "/api/v1/analyze",
        json={"listing_text": "Too short."},
    )
    assert response.status_code == 422


def test_analyze_endpoint_rejects_oversized_listing():
    response = client.post(
        "/api/v1/analyze",
        json={"listing_text": "x" * 20_001},
    )
    assert response.status_code == 422
