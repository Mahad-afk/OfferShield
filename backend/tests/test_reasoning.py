"""No real network calls: grounded-provider response and fail-closed tests."""
import asyncio
import json

import httpx
import pytest

from offershield.reasoning import AIReviewer, ReasoningUnavailable

LISTING = "This internship asks you to pay a registration fee before your first interview."
QUOTE = "pay a registration fee"


def output(findings):
    return httpx.Response(200, json={
        "status": "completed",
        "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps({"findings": findings})}
        ]}],
    })


def attempt(response, enabled=True, key="dummy", model="test-model"):
    requests = []

    def handler(request):
        requests.append(request)
        return response

    async def go():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler), trust_env=False,
        ) as client:
            reviewer = AIReviewer(
                client=client, enabled=enabled, key=key, model=model,
            )
            try:
                return await reviewer.review(LISTING)
            except ReasoningUnavailable:
                return None

    return asyncio.run(go()), requests


def test_disabled_or_missing_config_never_calls_provider():
    for opts in ({"enabled": False}, {"key": ""}, {"model": "../invalid path"}):
        result, calls = attempt(output([]), **opts)
        assert result is None and not calls


def test_strict_grounded_response_and_no_storage():
    result, calls = attempt(output([{
        "quote": QUOTE,
        "reason": "The fee request warrants independent verification.",
        "question": "Is any fee mentioned on the official company career page?",
    }]))
    assert len(result.findings) == 1
    finding = result.findings[0]
    assert LISTING[finding.start:finding.end] == QUOTE
    assert "not a fraud" in result.disclaimer
    assert len(calls) == 1
    assert str(calls[0].url) == "https://api.openai.com/v1/responses"
    sent = json.loads(calls[0].content)
    assert sent["store"] is False
    assert sent["text"]["format"]["strict"] is True
    assert sent["input"][0]["content"][0]["text"] == LISTING
    assert calls[0].headers["authorization"] == "Bearer dummy"
    assert "dummy" not in json.dumps(sent)


@pytest.mark.parametrize("bad", [
    [{"quote": "A fabricated phrase absent from the listing", "reason": "A plausible but unsupported statement", "question": "Can you verify this with the employer?"}],
    [{"quote": QUOTE, "reason": "short", "question": "Can you verify this with the employer?"}],
    [{"quote": QUOTE, "reason": "A sufficiently long reason for checking", "question": "Can you verify this with the employer?", "risk": "high"}],
    [{"quote": QUOTE, "reason": "A sufficiently long reason for checking", "question": "Can you verify this with the employer?"}] * 4,
])
def test_reject_unattributed_or_unbounded_findings(bad):
    result, calls = attempt(output(bad))
    assert result is None and len(calls) == 1


@pytest.mark.parametrize("upstream", [
    httpx.Response(429, json={"error": {"message": "secret"}}),
    httpx.Response(200, json={"status": "incomplete", "output": []}),
    httpx.Response(200, json={"status": "completed", "output": []}),
    httpx.Response(200, content=b"A" * 66000),
    httpx.Response(200, json={"status": "completed", "output": [
        {"type": "message", "content": [{"type": "refusal", "refusal": "no"}]}
    ]}),
])
def test_bad_provider_response_fails_closed(upstream):
    result, calls = attempt(upstream)
    assert result is None and len(calls) == 1


def test_no_findings_is_not_claimed_safe():
    result, _ = attempt(output([]))
    assert result.findings == []
    assert "not verify the employer" in result.disclaimer
