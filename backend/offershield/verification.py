"""Optional public domain facts, kept separate from the listing heuristics."""
from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import socket
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from typing import Literal, Protocol
from urllib.parse import urlsplit

import dns.asyncresolver
import dns.exception
import dns.resolver
import httpx
import idna
import tldextract

# Reviewed against https://data.iana.org/rdap/dns.json on 2026-12-08.
# A missing entry means unsupported, never that the domain is unregistered.
RDAP_SERVERS = {
    "com": "https://rdap.verisign.com/com/v1/",
    "net": "https://rdap.verisign.com/net/v1/",
    "org": "https://rdap.publicinterestregistry.org/rdap/",
    "app": "https://pubapi.registry.google/rdap/",
    "dev": "https://pubapi.registry.google/rdap/",
}
MAX_RESPONSE_BYTES = 256 * 1024
_SPECIAL_SUFFIXES = {"localhost", "local", "internal", "test", "invalid", "example", "onion", "arpa"}
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
_SUFFIXES = tldextract.TLDExtract(
    cache_dir=None, suffix_list_urls=(), include_psl_private_domains=False
)
Status = Literal["available", "not_found", "unavailable"]


class InvalidDomain(ValueError):
    """The submitted value is not an eligible public DNS hostname."""


def normalize_domain(value: str, *, kind: Literal["company", "email"] = "company") -> str:
    """Extract a hostname; never return a caller-controlled request URL."""
    value = value.strip()
    if not value or len(value) > 2048 or any(c.isspace() or ord(c) < 32 for c in value):
        raise InvalidDomain("Enter a public domain, company URL, or recruiter email.")
    if kind == "email":
        local, separator, host = value.rpartition("@")
        if len(value) > 254 or not separator or not local or "@" in local or any(c in host for c in "/:#?\\"):
            raise InvalidDomain("Enter a valid recruiter email domain.")
    elif kind == "company":
        try:
            parsed = urlsplit(value if "://" in value else f"https://{value}")
            if parsed.scheme.lower() not in {"http", "https"} or parsed.username is not None:
                raise InvalidDomain("Use an HTTP or HTTPS company URL without credentials.")
            if parsed.port is not None and not 1 <= parsed.port <= 65535:
                raise InvalidDomain("The URL port is invalid.")
            host = parsed.hostname or ""
        except ValueError as error:
            raise InvalidDomain("The company URL is invalid.") from error
    else:
        raise ValueError("Unknown domain input kind")
    try:
        host = idna.encode(host.rstrip("."), uts46=True, std3_rules=True).decode("ascii").lower()
    except (idna.IDNAError, UnicodeError) as error:
        raise InvalidDomain("The domain name is invalid.") from error
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise InvalidDomain("IP addresses are not supported.")
    labels = host.split(".")
    if (
        len(host) > 253 or len(labels) < 2 or labels[-1] in _SPECIAL_SUFFIXES
        or not all(_LABEL.fullmatch(label) for label in labels)
        or not _SUFFIXES(host).top_domain_under_public_suffix
    ):
        raise InvalidDomain("Use a public domain with a recognized suffix.")
    return host


@dataclass(frozen=True)
class RegistrationCheck:
    status: Status
    source: str | None = None
    registered_at: str | None = None
    age_days: int | None = None
    reason: str | None = None


@dataclass(frozen=True)
class MailExchange:
    priority: int
    host: str


@dataclass(frozen=True)
class MailCheck:
    status: Status
    records: tuple[MailExchange, ...] = ()
    null_mx: bool | None = None
    reason: str | None = None


@dataclass(frozen=True)
class DomainVerification:
    domain: str
    registration_domain: str
    checked_at: str
    rdap: RegistrationCheck
    mx: MailCheck
    cache_hit: bool = False

    def as_dict(self) -> dict:
        return asdict(self)


class CacheUnavailable(Exception):
    """An optional cache adapter could not read or write a value."""


class VerificationCache(Protocol):
    async def get(self, key: str) -> DomainVerification | None: ...

    async def set(self, key: str, value: DomainVerification, ttl: float) -> None: ...


class MemoryCache:
    """Bounded per-process cache for use from one asyncio event loop."""

    def __init__(self, max_entries: int = 256, clock: Callable[[], float] = time.monotonic):
        if max_entries < 1:
            raise ValueError("max_entries must be positive")
        self.max_entries = max_entries
        self.clock = clock
        self._values: OrderedDict[str, tuple[float, DomainVerification]] = OrderedDict()

    async def get(self, key: str) -> DomainVerification | None:
        entry = self._values.get(key)
        if entry is None:
            return None
        expires, value = entry
        if expires <= self.clock():
            del self._values[key]
            return None
        self._values.move_to_end(key)
        return value

    async def set(self, key: str, value: DomainVerification, ttl: float) -> None:
        self._values[key] = (self.clock() + ttl, value)
        self._values.move_to_end(key)
        while len(self._values) > self.max_entries:
            self._values.popitem(last=False)


async def _resolve_addresses(host: str) -> Sequence[str]:
    answers = await asyncio.get_running_loop().getaddrinfo(
        host, 443, type=socket.SOCK_STREAM
    )
    return tuple({answer[4][0] for answer in answers})


def _registration(data: object, domain: str, source: str, now: datetime) -> RegistrationCheck:
    def unavailable(reason: str) -> RegistrationCheck:
        return RegistrationCheck("unavailable", source=source, reason=reason)
    if not isinstance(data, dict) or data.get("objectClassName") != "domain":
        return unavailable("invalid_response")
    name = data.get("ldhName")
    if not isinstance(name, str) or name.lower().rstrip(".") != domain:
        return unavailable("domain_mismatch")
    events = data.get("events", [])
    if not isinstance(events, list):
        return unavailable("invalid_response")
    dates = []
    for event in events:
        if not isinstance(event, dict) or event.get("eventAction") != "registration":
            continue
        try:
            stamp = datetime.fromisoformat(event["eventDate"])
            if stamp.tzinfo is None:
                raise ValueError("Missing time zone")
            stamp = stamp.astimezone(UTC)
        except (KeyError, TypeError, AttributeError, ValueError, OverflowError):
            return unavailable("invalid_registration_date")
        if stamp > now:
            return unavailable("future_registration_date")
        dates.append(stamp)
    if not dates:
        return unavailable("registration_date_missing")
    if len(set(dates)) != 1:
        return unavailable("ambiguous_registration_date")
    registered = dates[0]
    return RegistrationCheck(
        "available", source=source,
        registered_at=registered.isoformat().replace("+00:00", "Z"),
        age_days=(now - registered).days,
    )


class DomainVerifier:
    def __init__(
        self, *, client: httpx.AsyncClient | None = None, resolver=None,
        cache: VerificationCache | None = None, timeout: float = 4.0,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        resolve_addresses: Callable[[str], Awaitable[Sequence[str]]] = _resolve_addresses,
    ):
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self.client = client
        self.resolver = resolver or dns.asyncresolver.Resolver()
        self.cache = cache if cache is not None else MemoryCache()
        self.timeout = timeout
        self.now = now
        self.resolve_addresses = resolve_addresses

    async def verify(self, value: str, *, kind: Literal["company", "email"] = "company") -> DomainVerification:
        domain = normalize_domain(value, kind=kind)
        try:
            cached = await self.cache.get(domain)
        except CacheUnavailable:
            cached = None
        if cached is not None:
            return replace(cached, cache_hit=True)
        registered_domain = _SUFFIXES(domain).top_domain_under_public_suffix
        now = self.now().astimezone(UTC)
        rdap, mx = await asyncio.gather(self._rdap(registered_domain, now), self._mx(domain))
        result = DomainVerification(
            domain, registered_domain, now.isoformat().replace("+00:00", "Z"), rdap, mx
        )
        ttl = 30 if "unavailable" in {rdap.status, mx.status} else 300
        try:
            await self.cache.set(domain, result, ttl)
        except CacheUnavailable:
            pass
        return result

    async def _rdap(self, domain: str, now: datetime) -> RegistrationCheck:
        base = RDAP_SERVERS.get(domain.rsplit(".", 1)[-1])
        if base is None:
            return RegistrationCheck("unavailable", reason="unsupported_suffix")
        url = base + "domain/" + domain
        parsed = urlsplit(base)
        if parsed.scheme != "https" or parsed.username is not None or parsed.port not in {None, 443}:
            return RegistrationCheck("unavailable", reason="unsafe_destination")
        try:
            async with asyncio.timeout(self.timeout):
                addresses = await self.resolve_addresses(parsed.hostname)
                if not addresses or not all(ipaddress.ip_address(ip).is_global for ip in addresses):
                    return RegistrationCheck("unavailable", source=url, reason="unsafe_destination")
                if self.client is not None:
                    return await self._read_rdap(self.client, url, domain, now)
                async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
                    return await self._read_rdap(client, url, domain, now)
        except (TimeoutError, httpx.TimeoutException):
            return RegistrationCheck("unavailable", source=url, reason="timeout")
        except (OSError, httpx.HTTPError, ValueError):
            return RegistrationCheck("unavailable", source=url, reason="lookup_failed")

    async def _read_rdap(self, client: httpx.AsyncClient, url: str, domain: str, now: datetime) -> RegistrationCheck:
        async with client.stream(
            "GET", url, follow_redirects=False, timeout=self.timeout,
            headers={"Accept": "application/rdap+json", "Accept-Encoding": "identity"},
        ) as response:
            if response.status_code == 404:
                return RegistrationCheck("not_found", source=url, reason="rdap_record_not_found")
            if response.is_redirect:
                return RegistrationCheck("unavailable", source=url, reason="redirect_not_followed")
            if response.status_code != 200:
                return RegistrationCheck("unavailable", source=url, reason="upstream_error")
            content = bytearray()
            async for chunk in response.aiter_bytes(chunk_size=8192):
                content.extend(chunk)
                if len(content) > MAX_RESPONSE_BYTES:
                    return RegistrationCheck("unavailable", source=url, reason="response_too_large")
            try:
                data = json.loads(content)
            except (ValueError, UnicodeError):
                return RegistrationCheck("unavailable", source=url, reason="invalid_response")
            return _registration(data, domain, url, now)

    async def _mx(self, domain: str) -> MailCheck:
        try:
            async with asyncio.timeout(self.timeout):
                answer = await self.resolver.resolve(domain + ".", "MX", lifetime=self.timeout, search=False)
            records = tuple(sorted(
                (MailExchange(int(record.preference), str(record.exchange).lower()) for record in answer),
                key=lambda record: (record.priority, record.host),
            ))
            null = any(record.host == "." for record in records)
            if null and (len(records) != 1 or records[0].priority != 0):
                return MailCheck("unavailable", reason="invalid_null_mx")
            return MailCheck("available", records, null, "null_mx" if null else None)
        except dns.resolver.NXDOMAIN:
            return MailCheck("not_found", reason="dns_name_not_found")
        except dns.resolver.NoAnswer:
            return MailCheck("available", null_mx=False, reason="no_mx_record")
        except (TimeoutError, dns.exception.Timeout):
            return MailCheck("unavailable", reason="timeout")
        except (dns.exception.DNSException, OSError):
            return MailCheck("unavailable", reason="lookup_failed")
