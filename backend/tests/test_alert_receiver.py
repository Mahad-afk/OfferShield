"""Exercise the private drill receiver over HTTP, including rejected inputs."""
from __future__ import annotations

import importlib.util
import threading
from http.server import HTTPServer
from pathlib import Path

import httpx
import pytest

SPEC = importlib.util.spec_from_file_location(
    "alert_receiver", Path(__file__).resolve().parents[2] / "scripts" / "alert_receiver.py"
)
assert SPEC is not None and SPEC.loader is not None
RECEIVER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RECEIVER)


@pytest.fixture
def receiver():
    server = HTTPServer(("127.0.0.1", 0), RECEIVER.Receiver)
    worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    worker.start()
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{server.server_port}", trust_env=False, timeout=3
        ) as client:
            yield client
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)
        assert not worker.is_alive()


def test_health_is_readable_without_creating_an_alert(receiver, capsys):
    response = receiver.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert capsys.readouterr().out == ""


def test_firing_and_resolution_log_only_the_expected_event(receiver, capsys):
    for state in ("firing", "resolved"):
        response = receiver.post("/alerts", json={"alerts": [{
            "status": state,
            "labels": {"alertname": "OfferShieldDown", "private_label": "do-not-log"},
            "annotations": {"description": "do-not-log"},
        }]})
        assert response.status_code == 200
    output = capsys.readouterr().out
    assert "OfferShieldDown firing" in output
    assert "OfferShieldDown resolved" in output
    assert "do-not-log" not in output


@pytest.mark.parametrize("payload", [
    {},
    {"alerts": []},
    {"alerts": "wrong-type"},
    {"alerts": [{"labels": {"alertname": "Unexpected"}, "status": "firing"}]},
    {"alerts": [{"labels": {"alertname": "OfferShieldDown"}, "status": "unknown"}]},
    {"alerts": [{"labels": {"alertname": "OfferShieldDown"}, "status": {}}]},
    {"alerts": [
        {"labels": {"alertname": "OfferShieldDown"}, "status": "firing"},
        {"labels": {"alertname": "Unexpected"}, "status": "resolved"},
    ]},
])
def test_invalid_batch_emits_no_partial_event(receiver, payload, capsys):
    assert receiver.post("/alerts", json=payload).status_code == 400
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("body", [b"not-json", b"", b"x" * 65_537])
def test_malformed_or_oversized_body_is_rejected(receiver, body, capsys):
    assert receiver.post("/alerts", content=body).status_code == 400
    assert capsys.readouterr().out == ""


def test_unknown_routes_do_not_accept_events(receiver, capsys):
    assert receiver.get("/alerts").status_code == 404
    assert receiver.post("/health", json={}).status_code == 404
    assert capsys.readouterr().out == ""
