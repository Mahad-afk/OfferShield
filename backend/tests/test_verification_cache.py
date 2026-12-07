"""Cache protocol tests plus an opt-in round trip against a real Redis service."""
import asyncio
import json
import os
from dataclasses import replace
from uuid import uuid4

import pytest
import redis.asyncio as redis
from redis.exceptions import ConnectionError as RedisConnectionError

from offershield.verification import (
    DomainVerification,
    MailCheck,
    MailExchange,
    MemoryCache,
    RegistrationCheck,
)
from offershield.verification_cache import MAX_CACHE_BYTES, PREFIX, RedisCache


def result(domain="example.com"):
    return DomainVerification(
        domain=domain, registration_domain="example.com", checked_at="2026-12-08T12:00:00Z",
        rdap=RegistrationCheck(
            "available", source="https://rdap.verisign.com/com/v1/domain/example.com",
            registered_at="1995-08-14T04:00:00Z", age_days=11439,
        ),
        mx=MailCheck("available", (MailExchange(0, "."),), True, "null_mx"),
    )


class MemoryRedis:
    """A byte store for adapter tests; real server expiry is checked separately."""

    def __init__(self):
        self.values = {}
        self.writes = []
        self.error = None
        self.closed = False

    async def get(self, key):
        if self.error:
            raise self.error
        return self.values.get(key)

    async def set(self, key, value, *, px):
        if self.error:
            raise self.error
        self.values[key] = value.encode("utf-8")
        self.writes.append((key, px))

    async def aclose(self):
        self.closed = True


def test_json_round_trip_preserves_typed_facts_timestamp_and_ttl():
    async def scenario():
        server = MemoryRedis()
        expected = result()
        writer = RedisCache(server, clock=lambda: 1000)
        await writer.set("example.com", replace(expected, cache_hit=True), 30)
        raw = json.loads(server.values[PREFIX + "example.com"])
        assert raw["version"] == 1
        assert raw["expires_at"] == 1030
        assert raw["value"]["cache_hit"] is False
        assert server.writes == [(PREFIX + "example.com", 30000)]
        # This reader has an empty local fallback, so it must decode Redis bytes.
        reader = RedisCache(server, clock=lambda: 1001)
        actual = await reader.get("example.com")
        assert actual == expected
        assert isinstance(actual.mx.records, tuple)
        assert isinstance(actual.mx.records[0], MailExchange)
        assert actual.checked_at == expected.checked_at
        await reader.aclose()
        assert server.closed
    asyncio.run(scenario())


def test_redis_read_uses_remaining_ttl_without_extending_observation_lifetime():
    async def scenario():
        current = [1000.0]
        server = MemoryRedis()
        await RedisCache(server, clock=lambda: current[0]).set("example.com", result(), 30)
        current[0] = 1029
        cache = RedisCache(
            server, clock=lambda: current[0], fallback=MemoryCache(clock=lambda: current[0]),
        )
        assert await cache.get("example.com") is not None
        current[0] = 1030
        # Even a server mistakenly retaining the key cannot serve the stale fact.
        assert await cache.get("example.com") is None
    asyncio.run(scenario())


@pytest.mark.parametrize("corruption", [
    "bad_json", "oversize", "version", "expired", "future", "nan", "wrong_domain",
    "wrong_parent", "private_source", "invalid_status", "invalid_record", "extra_field",
])
def test_corrupt_or_misattributed_cache_entries_are_misses(corruption):
    async def scenario():
        server = MemoryRedis()
        payload = {"version": 1, "expires_at": 1030, "value": result().as_dict()}
        if corruption == "bad_json":
            raw = b"not-json"
        elif corruption == "oversize":
            raw = b"x" * (MAX_CACHE_BYTES + 1)
        else:
            if corruption == "version":
                payload["version"] = 2
            elif corruption == "expired":
                payload["expires_at"] = 999
            elif corruption == "future":
                payload["expires_at"] = 1301
            elif corruption == "nan":
                payload["expires_at"] = float("nan")
            elif corruption == "wrong_domain":
                payload["value"]["domain"] = "other.com"
            elif corruption == "wrong_parent":
                payload["value"]["registration_domain"] = "other.com"
            elif corruption == "private_source":
                payload["value"]["rdap"]["source"] = "http://127.0.0.1/private"
            elif corruption == "invalid_status":
                payload["value"]["rdap"]["status"] = "safe"
            elif corruption == "invalid_record":
                payload["value"]["mx"]["records"][0]["priority"] = "zero"
            elif corruption == "extra_field":
                payload["secret"] = "unexpected"
            raw = json.dumps(payload).encode("utf-8")
        server.values[PREFIX + "example.com"] = raw
        cache = RedisCache(server, clock=lambda: 1000)
        assert await cache.get("example.com") is None
        assert await cache.fallback.get("example.com") is None
    asyncio.run(scenario())


def test_connection_failure_is_a_miss_and_failed_write_keeps_local_fallback():
    async def scenario():
        server = MemoryRedis()
        server.error = RedisConnectionError("synthetic outage")
        cache = RedisCache(server)
        assert await cache.get("example.com") is None
        await cache.set("example.com", result(), 30)
        assert await cache.get("example.com") == result()
        assert server.values == {}
    asyncio.run(scenario())


def test_slow_redis_operations_are_cancelled_within_a_total_budget():
    class SlowRedis:
        def __init__(self):
            self.cancelled = 0

        async def wait(self, *args, **kwargs):
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                self.cancelled += 1
                raise

        get = set = aclose = wait

    async def scenario():
        server = SlowRedis()
        cache = RedisCache(server, timeout=0.01)
        async with asyncio.timeout(1):
            assert await cache.get("example.com") is None
            await cache.set("example.com", result(), 30)
            assert await cache.get("example.com") == result()
            await cache.aclose()
        assert server.cancelled == 3
    asyncio.run(scenario())


@pytest.mark.parametrize("ttl", [0, -1, 301, float("nan"), float("inf")])
def test_invalid_ttl_never_writes_an_unbounded_entry(ttl):
    async def scenario():
        server = MemoryRedis()
        cache = RedisCache(server)
        with pytest.raises(ValueError, match="TTL"):
            await cache.set("example.com", result(), ttl)
        assert not server.writes
        assert await cache.fallback.get("example.com") is None
    asyncio.run(scenario())


@pytest.mark.parametrize("url", [
    "http://redis.example.com", "redis://", "redis://localhost/0?socket_timeout=999",
    "redis://localhost/0#fragment", "unix:///tmp/redis.sock",
])
def test_invalid_redis_configuration_has_a_sanitized_error(url):
    with pytest.raises(ValueError, match="REDIS_URL must be") as error:
        RedisCache.from_url(url)
    assert str(error.value) == "REDIS_URL must be a redis:// or rediss:// URL without query options."


def test_redis_configuration_bounds_connections_timeouts_and_retries():
    async def scenario():
        cache = RedisCache.from_url("redis://localhost:6379/15")
        options = cache.client.connection_pool.connection_kwargs
        assert options["socket_timeout"] == 0.2
        assert options["socket_connect_timeout"] == 0.2
        assert options["decode_responses"] is False
        assert cache.client.connection_pool.max_connections == 8
        await cache.aclose()
    asyncio.run(scenario())


@pytest.mark.skipif(not os.getenv("REDIS_TEST_URL"), reason="REDIS_TEST_URL is not configured")
def test_real_redis_shared_round_trip_and_server_expiry():
    async def scenario():
        # Isolate this test without flushing an operator's database.
        domain = f"cache-test-{uuid4().hex}.example.com"
        key = PREFIX + domain
        connection = redis.Redis.from_url(
            os.environ["REDIS_TEST_URL"], socket_timeout=1, socket_connect_timeout=1,
        )
        try:
            async with asyncio.timeout(6):
                writer = RedisCache(connection)
                expected = result(domain)
                await writer.set(domain, expected, 1)
                assert 0 < await connection.pttl(key) <= 1000
                reader = RedisCache(connection)
                assert await reader.get(domain) == expected
                await asyncio.sleep(1.05)
                assert await connection.exists(key) == 0
                assert await RedisCache(connection).get(domain) is None
        finally:
            await connection.delete(key)
            await connection.aclose()
    asyncio.run(scenario())
