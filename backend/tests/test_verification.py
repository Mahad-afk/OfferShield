"""Synthetic protocol responses; the normal suite makes no live network calls."""
import asyncio
from datetime import UTC, datetime

import dns.exception
import dns.resolver
import dns.rrset
import httpx
import pytest

from offershield.verification import (
    MAX_RESPONSE_BYTES,
    CacheUnavailable,
    DomainVerifier,
    InvalidDomain,
    MemoryCache,
    normalize_domain,
)

NOW = datetime(2026, 12, 8, 12, tzinfo=UTC)


def registration(domain="company.com", events=None):
    return {
        "objectClassName": "domain",
        "ldhName": domain.upper(),
        "events": events if events is not None else [
            {"eventAction": "registration", "eventDate": "2026-12-04T10:00:00Z"},
            {"eventAction": "last changed", "eventDate": "2026-12-07T10:00:00Z"},
        ],
    }


class Resolver:
    def __init__(self, records=("20 secondary.company.com.", "10 mail.company.com."), error=None):
        self.records = records
        self.error = error
        self.calls = []

    async def resolve(self, name, record_type, **kwargs):
        self.calls.append((name, record_type, kwargs))
        if self.error:
            raise self.error
        return dns.rrset.from_text(name, 300, "IN", record_type, *self.records)


async def public_addresses(_host):
    return ["8.8.8.8", "2001:4860:4860::8888"]


def check(response=None, *, value="company.com", resolver=None, **kwargs):
    async def scenario():
        def transport(request):
            assert request.url.host == "rdap.verisign.com"
            return response if response is not None else httpx.Response(200, json=registration())

        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
            verifier = DomainVerifier(
                client=client, resolver=resolver or Resolver(), now=lambda: NOW,
                resolve_addresses=public_addresses, **kwargs,
            )
            return await verifier.verify(value)
    return asyncio.run(scenario())


@pytest.mark.parametrize(("value", "kind", "expected"), [
    ("HTTPS://Careers.Company.COM/jobs?ref=student", "company", "careers.company.com"),
    ("company.com.", "company", "company.com"),
    ("https://bücher.de/jobs", "company", "xn--bcher-kva.de"),
    (" Person+jobs@Company.COM ", "email", "company.com"),
])
def test_normalizes_public_domain_inputs(value, kind, expected):
    assert normalize_domain(value, kind=kind) == expected


@pytest.mark.parametrize("value", [
    "", "localhost", "service.local", "service.internal", "name.test", "name.invalid",
    "http://127.0.0.1", "http://[::1]", "169.254.169.254/latest/meta-data",
    "2130706433", "0177.0.0.1", "http://user:password@company.com",
    "http://company.com@127.0.0.1", "file:///etc/passwd", "ftp://company.com",
    "https://company.com\n.evil.com", "bad_name.com", "company.com:99999",
    "company..com", "-company.com", "company.com%2f.internal", "company.arpa",
    "com", "a" * 64 + ".com",
])
def test_rejects_unsafe_or_nonpublic_inputs_before_lookups(value):
    async def scenario():
        async def unexpected(_host):
            pytest.fail("Unsafe input triggered a registry lookup")
        resolver = Resolver()
        verifier = DomainVerifier(resolver=resolver, resolve_addresses=unexpected)
        with pytest.raises(InvalidDomain):
            await verifier.verify(value)
        assert not resolver.calls
    asyncio.run(scenario())


@pytest.mark.parametrize("value", ["person", "@company.com", "a@@company.com", "person@localhost", "person@company.com/path"])
def test_rejects_invalid_email_domain(value):
    with pytest.raises(InvalidDomain):
        normalize_domain(value, kind="email")


def test_returns_observed_age_and_sorted_mx_without_a_fraud_verdict():
    resolver = Resolver()
    result = check(resolver=resolver)
    assert result.rdap.status == "available"
    assert result.rdap.registered_at == "2026-12-04T10:00:00Z"
    assert result.rdap.age_days == 4
    assert [record.priority for record in result.mx.records] == [10, 20]
    assert result.mx.null_mx is False
    assert result.checked_at == "2026-12-08T12:00:00Z"
    assert "risk" not in result.as_dict()
    assert resolver.calls == [("company.com.", "MX", {"lifetime": 4.0, "search": False})]


def test_company_path_and_query_are_never_used_as_an_http_destination():
    result = check(value="https://company.com/redirect?url=http://169.254.169.254")
    assert result.rdap.source == "https://rdap.verisign.com/com/v1/domain/company.com"


def test_registration_query_uses_parent_but_mx_uses_exact_subdomain():
    resolver = Resolver()
    result = check(value="https://careers.company.com/jobs", resolver=resolver)
    assert result.domain == "careers.company.com"
    assert result.registration_domain == "company.com"
    assert result.rdap.status == "available"
    assert resolver.calls[0][0] == "careers.company.com."


@pytest.mark.parametrize(("value", "parent"), [
    ("careers.company.co.uk", "company.co.uk"),
    ("student-project.github.io", "github.io"),
])
def test_public_suffixes_are_not_guessed_from_last_two_labels(value, parent):
    result = check(value=value)
    assert result.registration_domain == parent
    assert result.rdap.status == "unavailable"
    assert result.rdap.reason == "unsupported_suffix"
    assert result.mx.status == "available"


@pytest.mark.parametrize(("status", "expected_status", "reason"), [
    (404, "not_found", "rdap_record_not_found"),
    (429, "unavailable", "upstream_error"),
    (500, "unavailable", "upstream_error"),
    (302, "unavailable", "redirect_not_followed"),
])
def test_http_errors_and_redirects_do_not_become_domain_facts(status, expected_status, reason):
    result = check(httpx.Response(status, headers={"Location": "http://127.0.0.1/private"}))
    assert result.rdap.status == expected_status
    assert result.rdap.reason == reason
    assert result.rdap.age_days is None
    assert result.mx.status == "available"


@pytest.mark.parametrize(("events", "reason"), [
    ([], "registration_date_missing"),
    ([{"eventAction": "last changed", "eventDate": "2026-12-04T10:00:00Z"}], "registration_date_missing"),
    ([{"eventAction": "registration", "eventDate": "2030-01-01T00:00:00Z"}], "future_registration_date"),
    ([{"eventAction": "registration", "eventDate": "2026-12-04"}], "invalid_registration_date"),
    ([{"eventAction": "registration", "eventDate": None}], "invalid_registration_date"),
    ([{"eventAction": "registration"}], "invalid_registration_date"),
    ([{"eventAction": "registration", "eventDate": "bad"}], "invalid_registration_date"),
    ([{"eventAction": "registration", "eventDate": "0001-01-01T00:00:00+14:00"}], "invalid_registration_date"),
    ([{"eventAction": "registration", "eventDate": "9999-12-31T23:59:59-12:00"}], "invalid_registration_date"),
    ([{"eventAction": "registration", "eventDate": "2026-12-04T00:00:00Z"},
      {"eventAction": "registration", "eventDate": "2026-12-05T00:00:00Z"}], "ambiguous_registration_date"),
])
def test_unusable_registration_dates_remain_explicitly_unavailable(events, reason):
    result = check(httpx.Response(200, json=registration(events=events)))
    assert result.rdap.status == "unavailable"
    assert result.rdap.reason == reason
    assert result.rdap.registered_at is None
    assert result.rdap.age_days is None
    assert result.mx.status == "available"


@pytest.mark.parametrize("data", [[], {"objectClassName": "entity"}, {"objectClassName": "domain", "ldhName": "other.com"}])
def test_wrong_rdap_object_is_not_attributed_to_the_requested_domain(data):
    result = check(httpx.Response(200, json=data))
    assert result.rdap.status == "unavailable"


def test_rejects_malformed_and_oversized_json():
    assert check(httpx.Response(200, content=b"not json")).rdap.reason == "invalid_response"
    assert check(httpx.Response(200, content=b" " * (MAX_RESPONSE_BYTES + 1))).rdap.reason == "response_too_large"


@pytest.mark.parametrize("addresses", [["127.0.0.1"], ["169.254.169.254"], ["::1"], ["8.8.8.8", "10.0.0.1"], []])
def test_registry_destination_must_resolve_only_to_public_addresses(addresses):
    async def scenario():
        async def resolve(_host):
            return addresses
        def forbidden(_request):
            pytest.fail("HTTP was attempted against an unsafe registry destination")
        async with httpx.AsyncClient(transport=httpx.MockTransport(forbidden)) as client:
            result = await DomainVerifier(client=client, resolver=Resolver(), resolve_addresses=resolve).verify("company.com")
        assert result.rdap.reason == "unsafe_destination"
        assert result.mx.status == "available"
    asyncio.run(scenario())


def test_rdap_timeout_does_not_hide_successful_mx_lookup():
    async def scenario():
        def timeout(request):
            raise httpx.ReadTimeout("synthetic timeout", request=request)
        async with httpx.AsyncClient(transport=httpx.MockTransport(timeout)) as client:
            result = await DomainVerifier(client=client, resolver=Resolver(), resolve_addresses=public_addresses).verify("company.com")
        assert result.rdap.reason == "timeout"
        assert result.mx.status == "available"
    asyncio.run(scenario())


@pytest.mark.parametrize(("error", "status", "reason"), [
    (dns.resolver.NXDOMAIN(), "not_found", "dns_name_not_found"),
    (dns.resolver.NoAnswer(), "available", "no_mx_record"),
    (dns.exception.Timeout(), "unavailable", "timeout"),
    (dns.resolver.NoNameservers(), "unavailable", "lookup_failed"),
])
def test_dns_outcomes_remain_distinct(error, status, reason):
    result = check(resolver=Resolver(error=error))
    assert result.mx.status == status
    assert result.mx.reason == reason
    assert result.mx.records == ()
    assert result.rdap.status == "available"


def test_null_mx_is_distinct_from_a_domain_with_no_mx_record():
    result = check(resolver=Resolver(records=("0 .",)))
    assert result.mx.status == "available"
    assert result.mx.null_mx is True
    assert result.mx.reason == "null_mx"
    inconsistent = check(resolver=Resolver(records=("0 .", "10 mail.company.com.")))
    assert inconsistent.mx.status == "unavailable"
    assert inconsistent.mx.reason == "invalid_null_mx"


def test_total_lookup_timeout_covers_slow_resolver_dependencies():
    async def scenario():
        async def slow(_host):
            await asyncio.sleep(1)
            return ["8.8.8.8"]
        result = await DomainVerifier(resolver=Resolver(), resolve_addresses=slow, timeout=0.01).verify("company.com")
        assert result.rdap.reason == "timeout"
        assert result.mx.status == "available"
    asyncio.run(scenario())


def test_cache_hits_expire_and_do_not_leak_mutable_response_objects():
    async def scenario():
        current = [0.0]
        calls = []
        def transport(request):
            calls.append(request)
            return httpx.Response(200, json=registration())
        cache = MemoryCache(clock=lambda: current[0])
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
            verifier = DomainVerifier(client=client, resolver=Resolver(), cache=cache, now=lambda: NOW, resolve_addresses=public_addresses)
            first = await verifier.verify("company.com")
            first.as_dict()["mx"]["records"][0]["host"] = "changed"
            current[0] = 299
            second = await verifier.verify("company.com")
            assert second.cache_hit
            assert second.mx.records[0].host == "mail.company.com."
            current[0] = 300
            third = await verifier.verify("company.com")
            assert not third.cache_hit
        assert len(calls) == 2
    asyncio.run(scenario())


def test_transient_failures_have_short_cache_lifetime():
    async def scenario():
        current = [0.0]
        calls = []
        def transport(request):
            calls.append(request)
            return httpx.Response(503)
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
            verifier = DomainVerifier(client=client, resolver=Resolver(), cache=MemoryCache(clock=lambda: current[0]), resolve_addresses=public_addresses)
            await verifier.verify("company.com")
            current[0] = 29
            assert (await verifier.verify("company.com")).cache_hit
            current[0] = 30
            assert not (await verifier.verify("company.com")).cache_hit
        assert len(calls) == 2
    asyncio.run(scenario())


def test_cache_evicts_least_recently_used_domain():
    async def scenario():
        result = check_result
        cache = MemoryCache(max_entries=2)
        await cache.set("first", result, 300)
        await cache.set("second", result, 300)
        assert await cache.get("first") is not None
        await cache.set("third", result, 300)
        assert await cache.get("second") is None
        assert await cache.get("first") is not None
        assert await cache.get("third") is not None
    check_result = check()
    asyncio.run(scenario())


def test_optional_cache_failure_does_not_block_public_lookups():
    class BrokenCache:
        async def get(self, _key):
            raise CacheUnavailable()
        async def set(self, _key, _value, _ttl):
            raise CacheUnavailable()
    result = check(cache=BrokenCache())
    assert not result.cache_hit
    assert result.rdap.status == "available"
    assert result.mx.status == "available"
