"""Exercise the HTTP contract, resource limits, lifecycle, and metrics labels."""
import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient
from prometheus_client.parser import text_string_to_metric_families

from offershield.main import LookupGate, LookupLimitExceeded, app
from offershield.verification import DomainVerification, MailCheck, RegistrationCheck
from offershield.verification_cache import RedisCache


class StubVerifier:
    def __init__(self):
        self.calls = []
        self.error = None

    async def verify(self, domain):
        self.calls.append(domain)
        if self.error:
            raise self.error
        return DomainVerification(
            domain, "example.com", "2026-12-08T12:00:00Z",
            RegistrationCheck(
                "unavailable", source="https://rdap.verisign.com/com/v1/domain/example.com",
                reason="timeout",
            ),
            MailCheck("available", null_mx=False, reason="no_mx_record"),
        )


@pytest.fixture
def api(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    with TestClient(app, raise_server_exceptions=False) as client:
        verifier = StubVerifier()
        app.state.domain_verifier = verifier
        yield client, verifier


@pytest.mark.parametrize(("payload", "expected"), [
    ({"value": "https://Careers.Example.com/jobs?token=private"}, "careers.example.com"),
    ({"value": "person+private@Example.COM", "kind": "email"}, "example.com"),
])
def test_endpoint_normalizes_input_before_service_and_preserves_independent_outcomes(api, payload, expected):
    client, verifier = api
    response = client.post("/api/v1/verify-domain", json=payload)
    assert response.status_code == 200
    assert verifier.calls == [expected]
    body = response.json()
    assert body == {
        "domain": expected,
        "registration_domain": "example.com",
        "checked_at": "2026-12-08T12:00:00Z",
        "cache_hit": False,
        "rdap": {
            "status": "unavailable", "source": "https://rdap.verisign.com/com/v1/domain/example.com",
            "registered_at": None, "age_days": None, "reason": "timeout",
        },
        "mx": {"status": "available", "records": [], "null_mx": False, "reason": "no_mx_record"},
    }
    assert "private" not in response.text


@pytest.mark.parametrize("payload", [
    {}, {"value": ""}, {"value": " "}, {"value": "x" * 2049},
    {"value": "example.com", "kind": "website"},
    {"value": "example.com", "listing_text": "This must never reach a provider."},
    {"value": "http://127.0.0.1/private"}, {"value": "http://user:pass@example.com"},
    {"value": "localname"}, {"value": "recruiter@internal", "kind": "email"},
    {"value": "a" * 243 + "@example.com", "kind": "email"},
    {"value": ["example.com"]},
])
def test_validation_rejects_bad_values_without_a_lookup_or_rate_slot(api, payload):
    client, verifier = api
    response = client.post("/api/v1/verify-domain", json=payload)
    assert response.status_code == 422
    assert verifier.calls == []
    assert app.state.lookup_gate.inflight == 0
    assert len(app.state.lookup_gate.requests) == 0


def test_listing_analysis_does_not_invoke_external_verification(api):
    client, verifier = api
    response = client.post("/api/v1/analyze", json={
        "listing_text": "Work with our team on a paid summer internship.",
        "company_url": "https://example.com", "recruiter_email": "person@example.com",
    })
    assert response.status_code == 200
    assert verifier.calls == []


def test_rate_limit_uses_connection_identity_and_a_rounded_retry_after(api):
    client, verifier = api
    current = [0.0]
    app.state.lookup_gate = LookupGate(client_limit=2, clock=lambda: current[0])
    for claimed_ip in ["198.51.100.1", "198.51.100.2"]:
        response = client.post(
            "/api/v1/verify-domain", json={"value": "example.com"},
            headers={"X-Forwarded-For": claimed_ip},
        )
        assert response.status_code == 200
    current[0] = 59.1
    limited = client.post(
        "/api/v1/verify-domain", json={"value": "example.com"},
        headers={"X-Forwarded-For": "198.51.100.3"},
    )
    assert limited.status_code == 429
    assert limited.headers["retry-after"] == "1"
    assert isinstance(limited.json()["detail"], str)
    assert len(verifier.calls) == 2
    current[0] = 60
    assert client.post("/api/v1/verify-domain", json={"value": "example.com"}).status_code == 200


def test_service_error_releases_concurrency_slot(api):
    client, verifier = api
    app.state.lookup_gate = LookupGate(concurrency=1)
    verifier.error = RuntimeError("synthetic provider adapter failure")
    assert client.post("/api/v1/verify-domain", json={"value": "example.com"}).status_code == 500
    assert app.state.lookup_gate.inflight == 0
    verifier.error = None
    assert client.post("/api/v1/verify-domain", json={"value": "example.com"}).status_code == 200


def test_concurrent_requests_receive_immediate_backpressure(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)

    async def scenario():
        started, release = asyncio.Event(), asyncio.Event()

        class BlockingVerifier(StubVerifier):
            async def verify(self, domain):
                started.set()
                await release.wait()
                return await super().verify(domain)

        async with app.router.lifespan_context(app):
            verifier = BlockingVerifier()
            app.state.domain_verifier = verifier
            app.state.lookup_gate = LookupGate(concurrency=1)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                first = asyncio.create_task(client.post("/api/v1/verify-domain", json={"value": "example.com"}))
                try:
                    async with asyncio.timeout(1):
                        await started.wait()
                        second = await client.post("/api/v1/verify-domain", json={"value": "example.com"})
                    assert second.status_code == 429
                    assert second.headers["retry-after"] == "1"
                    assert app.state.lookup_gate.inflight == 1
                finally:
                    release.set()
                    completed = await first
                assert completed.status_code == 200
                assert app.state.lookup_gate.inflight == 0
                assert len(verifier.calls) == 1
    asyncio.run(scenario())


def test_global_limit_applies_across_clients_and_does_not_grow_on_rejection():
    current = [0.0]
    gate = LookupGate(global_limit=2, clock=lambda: current[0])
    for client in ["first", "second"]:
        gate.enter(client)
        gate.leave()
    current[0] = 0.5
    for client in ["third", "fourth", "fifth"]:
        with pytest.raises(LookupLimitExceeded) as error:
            gate.enter(client)
        assert error.value.retry_after == 60
    assert len(gate.requests) == 2
    assert len(gate.clients) == 2
    assert gate.inflight == 0
    current[0] = 60
    gate.enter("third")
    gate.leave()
    assert list(gate.clients) == ["third"]


def test_client_history_capacity_waits_until_a_complete_client_expires():
    current = [0.0]
    gate = LookupGate(max_clients=1, clock=lambda: current[0])
    gate.enter("first")
    gate.leave()
    current[0] = 30
    gate.enter("first")
    gate.leave()
    with pytest.raises(LookupLimitExceeded) as error:
        gate.enter("second")
    assert error.value.retry_after == 60
    current[0] = 90
    gate.enter("second")
    gate.leave()
    assert list(gate.clients) == ["second"]


def test_lifespan_owns_http_and_optional_redis_cleanup(monkeypatch):
    class CacheConnection:
        closed = False

        async def aclose(self):
            self.closed = True

    connection = CacheConnection()
    cache = RedisCache(connection)
    monkeypatch.setenv("REDIS_URL", "redis://cache:6379/0")
    monkeypatch.setattr(RedisCache, "from_url", lambda _url: cache)
    with TestClient(app):
        http_client = app.state.domain_verifier.client
        assert app.state.domain_verifier.cache is cache
        assert not http_client.is_closed
    assert http_client.is_closed
    assert connection.closed
    assert app.state.domain_verifier is None
    assert app.state.lookup_gate is None


def test_uninitialized_verification_returns_explicit_unavailable_service(monkeypatch):
    monkeypatch.setattr(app.state, "domain_verifier", None, raising=False)
    monkeypatch.setattr(app.state, "lookup_gate", None, raising=False)
    with TestClient(app, raise_server_exceptions=False) as client:
        app.state.domain_verifier = None
        response = client.post("/api/v1/verify-domain", json={"value": "example.com"})
    assert response.status_code == 503


def test_metrics_use_route_templates_fixed_unmatched_and_bounded_methods(api):
    client, _ = api
    routes_before = app.router.routes[:]

    @app.get("/metric-test/{identifier}")
    def metric_test(identifier: str):
        return {"identifier": identifier}

    try:
        for index in range(12):
            assert client.get(f"/metric-test/private-{index}").status_code == 200
            assert client.get(f"/missing-private-{index}").status_code == 404
        assert client.request("UNUSUAL-METHOD", "/also-private").status_code == 404
        metrics = client.get("/metrics").text
        relevant = [
            sample for family in text_string_to_metric_families(metrics)
            for sample in family.samples
            if sample.name == "offershield_http_requests_total"
        ]
        assert any(sample.labels["path"] == "/metric-test/{identifier}" for sample in relevant)
        assert any(
            sample.labels["path"] == "__unmatched__" and sample.labels["method"] == "__other__"
            for sample in relevant
        )
        assert all("private" not in sample.labels["path"] for sample in relevant)
        assert all(sample.labels["method"] != "UNUSUAL-METHOD" for sample in relevant)
    finally:
        app.router.routes[:] = routes_before
