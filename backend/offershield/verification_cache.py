"""An optional Redis cache with bounded operations and a local fallback."""
from __future__ import annotations

import asyncio
import json
import math
import time
from dataclasses import replace
from urllib.parse import urlsplit

import redis.asyncio as redis
from pydantic import BaseModel, ConfigDict, ValidationError
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from offershield.verification import (
    RDAP_SERVERS,
    DomainVerification,
    MemoryCache,
    normalize_domain,
)

PREFIX = "offershield:domain:v1:"
MAX_CACHE_BYTES = 64 * 1024


class _CacheEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
    expires_at: float
    value: DomainVerification


class RedisCache:
    """Cache public domain facts only; Redis failure never stops verification."""

    def __init__(self, client, *, fallback=None, timeout: float = 0.25, clock=time.time):
        self.client = client
        self.fallback = fallback if fallback is not None else MemoryCache()
        self.timeout = timeout
        self.clock = clock

    @classmethod
    def from_url(cls, url: str) -> RedisCache:
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in {"redis", "rediss"} or not parsed.hostname or parsed.query or parsed.fragment:
                raise ValueError
            client = redis.Redis.from_url(
                url, decode_responses=False, socket_timeout=0.2,
                socket_connect_timeout=0.2, max_connections=8,
                retry=Retry(NoBackoff(), 0), retry_on_timeout=False,
            )
        except ValueError:
            raise ValueError("REDIS_URL must be a redis:// or rediss:// URL without query options.") from None
        return cls(client)

    async def get(self, key: str) -> DomainVerification | None:
        local = await self.fallback.get(key)
        if local is not None:
            return local
        try:
            async with asyncio.timeout(self.timeout):
                raw = await self.client.get(PREFIX + key)
        except (RedisError, OSError, TimeoutError):
            return None
        if raw is None or len(raw) > MAX_CACHE_BYTES:
            return None
        try:
            entry = _CacheEntry.model_validate_json(raw, strict=True)
            remaining = entry.expires_at - self.clock()
            result = entry.value
            if (
                entry.version != 1 or not math.isfinite(remaining)
                or not 0 < remaining <= 300
                or result.domain != key or normalize_domain(result.domain) != key
                or normalize_domain(result.registration_domain) != result.registration_domain
                or not (key == result.registration_domain or key.endswith("." + result.registration_domain))
            ):
                return None
            base = RDAP_SERVERS.get(result.registration_domain.rsplit(".", 1)[-1])
            expected_source = base + "domain/" + result.registration_domain if base else None
            if result.rdap.source is not None and result.rdap.source != expected_source:
                return None
        except (ValidationError, ValueError, TypeError):
            return None
        await self.fallback.set(key, result, remaining)
        return result

    async def set(self, key: str, value: DomainVerification, ttl: float) -> None:
        if not math.isfinite(ttl) or not 0 < ttl <= 300:
            raise ValueError("Cache TTL must be between zero and 300 seconds.")
        value = replace(value, cache_hit=False)
        await self.fallback.set(key, value, ttl)
        raw = json.dumps({"version": 1, "expires_at": self.clock() + ttl, "value": value.as_dict()})
        if len(raw.encode("utf-8")) > MAX_CACHE_BYTES:
            return
        try:
            async with asyncio.timeout(self.timeout):
                await self.client.set(PREFIX + key, raw, px=max(1, math.ceil(ttl * 1000)))
        except (RedisError, OSError, TimeoutError):
            pass

    async def aclose(self) -> None:
        try:
            async with asyncio.timeout(self.timeout):
                await self.client.aclose()
        except (RedisError, OSError, TimeoutError):
            pass
