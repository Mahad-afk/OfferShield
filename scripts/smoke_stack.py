"""Exercise an isolated Compose stack. Requires Docker and free loopback ports."""
import argparse
import json
import math
import os
import secrets
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

from rollback_drill import assert_service_image, build_previous_image


def run(*args, timeout=120):
    result = subprocess.run(args, text=True, capture_output=True, timeout=timeout, check=False)
    if result.returncode:
        raise RuntimeError(f"{args[:3]} failed: {result.stderr[-2000:]}")
    return result.stdout


def request(url, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=12) as response:
            return response.status, response.read()
    except HTTPError as error:
        return error.code, error.read()


def get_json(url, payload=None):
    status, body = request(url, payload)
    assert status == 200, f"Expected 200 from {url}, got {status}"
    return json.loads(body)


def wait_for(label, predicate, timeout=90):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            if predicate():
                print(f"PASS: {label}", flush=True)
                return
        except (URLError, OSError, ValueError, AssertionError, RuntimeError) as error:
            last = error
        time.sleep(2)
    raise AssertionError(f"Timed out waiting for {label}: {last}")


def main(rollback_ref=None):
    project = "offershield-drill-" + uuid4().hex[:10]
    image = project + ":local"
    previous_image = project + ":previous"
    os.environ["OFFERSHIELD_IMAGE"] = image
    os.environ["GRAFANA_ADMIN_PASSWORD"] = secrets.token_urlsafe(32)
    api = "http://127.0.0.1:" + os.getenv("OFFERSHIELD_PORT", "8080")
    prom = "http://127.0.0.1:" + os.getenv("PROMETHEUS_PORT", "9090")
    grafana = "http://127.0.0.1:" + os.getenv("GRAFANA_PORT", "3000")

    def compose(*args, timeout=120):
        return run("docker", "compose", "-p", project, *args, timeout=timeout)

    def metric(query):
        data = get_json(prom + "/api/v1/query?" + urlencode({"query": query}))
        assert data["status"] == "success"
        values = data["data"]["result"]
        return float(values[0]["value"][1]) if len(values) == 1 else None

    def alert_count(state):
        return compose("logs", "--no-color", "alert-receiver").count(f"OfferShieldDown {state}")

    def verify(domain):
        result = get_json(api + "/api/v1/verify-domain", {"value": domain})
        assert result["domain"] == domain
        for field in ("rdap", "mx"):
            assert result[field]["status"] in {"available", "not_found", "unavailable"}
        return result

    try:
        compose("config", "--quiet")
        run("docker", "build", "-t", image, "./backend", timeout=480)
        if rollback_ref:
            build_previous_image(run, rollback_ref, previous_image)
        compose("up", "-d", timeout=480)
        wait_for("proxy health", lambda: get_json(api + "/health") == {"status": "ok"})
        wait_for("Redis ready", lambda: compose("exec", "-T", "redis", "redis-cli", "ping").strip() == "PONG")
        uid = int(compose("exec", "-T", "api", "id", "-u").strip())
        assert uid != 0
        containers = {}
        for service in (
            "api", "redis", "alertmanager", "alert-receiver", "proxy", "grafana",
            "prometheus", "node-exporter",
        ):
            ident = compose("ps", "-q", service).strip()
            assert ident, f"{service} is missing"
            containers[service] = ident
            ports = json.loads(run("docker", "inspect", "--format", "{{json .NetworkSettings.Ports}}", ident))
            bindings = [item for group in (ports or {}).values() for item in (group or [])]
            if service in {"proxy", "grafana", "prometheus"}:
                assert bindings and all(item["HostIp"] == "127.0.0.1" for item in bindings), (
                    f"Incorrect port bindings for {service}: {bindings}"
                )
            else:
                assert not bindings, f"{service} publishes a port"
        for network in ("cache", "monitoring"):
            assert run(
                "docker", "network", "inspect", "--format", "{{.Internal}}",
                f"{project}_{network}",
            ).strip() == "true", f"{network} has external connectivity"
        assert run(
            "docker", "inspect", "--format", "{{.Config.User}}", containers["node-exporter"]
        ).strip() == "65534:65534"
        wait_for("alert receiver healthy", lambda: run(
            "docker", "inspect", "--format", "{{.State.Health.Status}}",
            containers["alert-receiver"],
        ).strip() == "healthy")
        for path in ("/metrics", "/%6detrics", "/metrics/", "/api/v1/unknown"):
            assert request(api + path)[0] == 404
        assert request(api + "/api/v1/analyze", {"listing_text": "x" * 530000})[0] == 413
        assert b"OfferShield" in request(api + "/")[1]
        analyzed = get_json(api + "/api/v1/analyze", {"listing_text": "A registration fee is required to apply."})
        assert any(flag["code"] == "upfront_payment" for flag in analyzed["flags"])
        print(f"PASS: UID {uid}, private ports, edge body limit and analysis")

        # Seed only this disposable cache with a synthetic observation through the real adapter.
        seed = (
            "import asyncio, os; from datetime import datetime, UTC; "
            "from offershield.verification import DomainVerification, RegistrationCheck, MailCheck; "
            "from offershield.verification_cache import RedisCache; "
            "cache=RedisCache.from_url(os.environ['REDIS_URL']); "
            "domain='compose-drill.example.com'; "
            "value=DomainVerification(domain,'example.com',datetime.now(UTC).isoformat(),"
            "RegistrationCheck('unavailable',reason='synthetic_drill'),"
            "MailCheck('unavailable',reason='synthetic_drill')); "
            "asyncio.run(cache.set(domain,value,300))"
        )
        compose("exec", "-T", "api", "python", "-c", seed)
        cached = verify("compose-drill.example.com")
        assert cached["cache_hit"] and cached["rdap"]["reason"] == "synthetic_drill"
        compose("stop", "redis")
        assert verify("compose-drill.example.com")["cache_hit"]
        assert not verify("example.net")["cache_hit"]
        compose("start", "redis")
        wait_for("Redis recovered", lambda: compose("exec", "-T", "redis", "redis-cli", "ping").strip() == "PONG")
        assert not verify("example.org")["cache_hit"]
        assert compose("exec", "-T", "redis", "redis-cli", "exists",
                       "offershield:domain:v1:example.org").strip() == "1"
        print("PASS: Redis-backed read, local fallback and recovered write")

        wait_for("Prometheus scrape", lambda: metric('up{job="offershield"}') == 1)
        wait_for("Node Exporter scrape", lambda: metric('up{job="node-exporter"}') == 1)
        for collector in ("cpu", "meminfo"):
            assert metric(
                'node_scrape_collector_success{job="node-exporter",collector="' + collector + '"}'
            ) == 1, f"{collector} collector failed"
        assert (metric('count(node_cpu_seconds_total{job="node-exporter",mode="idle"})') or 0) >= 1
        total = metric('node_memory_MemTotal_bytes{job="node-exporter"}')
        available = metric('node_memory_MemAvailable_bytes{job="node-exporter"}')
        assert total is not None and available is not None and 0 <= available <= total and total > 0
        wait_for("analysis counter", lambda: (
            metric('sum(offershield_http_requests_total{path="/api/v1/analyze",status="200"})') or 0
        ) >= 1)
        wait_for("Grafana dashboard", lambda: get_json(
            grafana + "/api/dashboards/uid/offershield-overview"
        )["dashboard"]["uid"] == "offershield-overview")

        def dashboard_has_measurements():
            # Generate known traffic across scrapes so rate/latency panels have samples.
            get_json(api + "/api/v1/analyze", {
                "listing_text": "A registration fee is required to apply."
            })
            dashboard = get_json(
                grafana + "/api/dashboards/uid/offershield-overview"
            )["dashboard"]
            assert len(dashboard["panels"]) == 6
            for panel in dashboard["panels"]:
                value = metric(panel["targets"][0]["expr"])
                if value is None or not math.isfinite(value):
                    return False
                if panel["id"] in {5, 6}:
                    assert 0 <= value <= 100, f"Invalid host percentage: {panel['title']}"
            return True

        wait_for("all six dashboard panels have measurements", dashboard_has_measurements)
        wait_for("no active alert before drill", lambda: not get_json(prom + "/api/v1/alerts")["data"]["alerts"])
        firing_before = alert_count("firing")
        resolved_before = alert_count("resolved")
        compose("stop", "api")
        wait_for("API scrape fails", lambda: metric('up{job="offershield"}') == 0)
        assert request(api + "/health")[0] in {502, 504}
        wait_for("firing webhook received", lambda: alert_count("firing") > firing_before)
        compose("start", "api")
        wait_for("proxy health recovered", lambda: get_json(api + "/health") == {"status": "ok"})
        wait_for("API scrape recovered", lambda: metric('up{job="offershield"}') == 1)
        wait_for("resolved webhook received", lambda: alert_count("resolved") > resolved_before)
        print("PASS: real alert and recovery drill")

        if rollback_ref:
            current_id = run("docker", "image", "inspect", "--format", "{{.Id}}", image).strip()
            previous_id = run("docker", "image", "inspect", "--format", "{{.Id}}", previous_image).strip()
            assert current_id and previous_id and current_id != previous_id
            preserved = {
                service: compose("ps", "-q", service).strip()
                for service in containers if service not in {"api", "alert-receiver"}
            }
            assert all(preserved.values())
            for service in ("api", "alert-receiver"):
                assert_service_image(run, compose, service, current_id)

            def switch(target, expected, label):
                os.environ["OFFERSHIELD_IMAGE"] = target
                compose("up", "-d", "--no-deps", "api", "alert-receiver", timeout=180)
                assert_service_image(run, compose, "api", expected)
                receiver = assert_service_image(run, compose, "alert-receiver", expected)
                wait_for(label + " proxy health", lambda: get_json(api + "/health") == {"status": "ok"})
                wait_for(label + " receiver health", lambda: run(
                    "docker", "inspect", "--format", "{{.State.Health.Status}}", receiver,
                ).strip() == "healthy")
                result = get_json(api + "/api/v1/analyze", {
                    "listing_text": "A registration fee is required to apply."
                })
                assert any(flag["code"] == "upfront_payment" for flag in result["flags"])
                wait_for(label + " monitoring", lambda: metric('up{job="offershield"}') == 1)
                for service, container in preserved.items():
                    assert compose("ps", "-q", service).strip() == container, (
                        f"{service} was unexpectedly replaced"
                    )
                print(f"PASS: {label}: {expected}", flush=True)

            switch(previous_image, previous_id, "historical image rollback")
            switch(image, current_id, "candidate image restored")
    except Exception:
        # Only synthetic inputs were used; do not print environment/config.
        try:
            print(compose("logs", "--no-color", "--tail", "25"), flush=True)
        except (RuntimeError, subprocess.SubprocessError):
            pass
        raise
    finally:
        os.environ["OFFERSHIELD_IMAGE"] = image
        compose("down", "-v", "--remove-orphans")
        for tag in (image, previous_image):
            try:
                run("docker", "image", "rm", tag)
            except RuntimeError:
                pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rollback-ref", help="Full ancestor SHA for a two-image source-build drill")
    main(parser.parse_args().rollback_ref)
