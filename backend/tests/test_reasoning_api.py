"""API consent, no implicit provider calls, rate limits and generic errors."""
from fastapi.testclient import TestClient

from offershield.main import app
from offershield.reasoning import AIAdvice, ReasoningUnavailable

LISTING = "An internship listing that asks us to confirm the employer interview process."


def test_disabled_and_no_implicit_calls(monkeypatch):
    for name in ("OFFERSHIELD_AI_ENABLED", "OFFERSHIELD_AI_API_KEY", "OFFERSHIELD_AI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    with TestClient(app) as client:
        assert client.get("/api/v1/ai-status").json()["available"] is False
        assert client.post("/api/v1/analyze", json={"listing_text": LISTING}).status_code == 200
        response = client.post("/api/v1/reasoning", json={
            "listing_text": LISTING, "consent_to_external_processing": True,
        })
        assert response.status_code == 503
        assert "key" not in response.text.lower()


def test_explicit_consent_and_rate_gate():
    class Fake:
        available = True
        calls = 0

        async def review(self, text):
            self.calls += 1
            return AIAdvice(findings=[])

    with TestClient(app) as client:
        stub = Fake()
        app.state.ai_reviewer = stub
        assert client.get("/api/v1/ai-status").json()["available"] is True
        for payload in (
            {"listing_text": LISTING},
            {"listing_text": LISTING, "consent_to_external_processing": False},
        ):
            assert client.post("/api/v1/reasoning", json=payload).status_code == 422
        assert stub.calls == 0
        for _ in range(2):
            response = client.post("/api/v1/reasoning", json={
                "listing_text": LISTING, "consent_to_external_processing": True,
            })
            assert response.status_code == 200
        assert stub.calls == 2
        response = client.post("/api/v1/reasoning", json={
            "listing_text": LISTING, "consent_to_external_processing": True,
        })
        assert response.status_code == 429
        assert response.headers["retry-after"].isdigit()


def test_errors_hide_provider_details():
    class Fake:
        available = True

        async def review(self, text):
            raise ReasoningUnavailable("SECRET_PROVIDER_DIAGNOSTIC")

    with TestClient(app) as client:
        app.state.ai_reviewer = Fake()
        response = client.post("/api/v1/reasoning", json={
            "listing_text": LISTING, "consent_to_external_processing": True,
        })
        assert response.status_code == 503
        assert "SECRET_PROVIDER_DIAGNOSTIC" not in response.text
        assert LISTING not in response.text
