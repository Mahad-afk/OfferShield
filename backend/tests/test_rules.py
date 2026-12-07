import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from offershield.main import app
from offershield.rules import scan_listing

FIXTURE_DATA = json.loads(
    (Path(__file__).parent / "fixtures" / "listings.json").read_text(encoding="utf-8")
)
SYNTHETIC_LISTINGS = FIXTURE_DATA["listings"]


@pytest.mark.parametrize("listing", SYNTHETIC_LISTINGS, ids=lambda listing: listing["id"])
def test_synthetic_listing_observations(listing):
    """Expected flags describe narrow observations, never a fraud ground truth."""
    flags = scan_listing(
        listing["listing_text"],
        recruiter_email=listing.get("recruiter_email"),
        company_url=listing.get("company_url"),
    )
    assert sorted(flag["code"] for flag in flags) == sorted(listing["expected_codes"])
    for flag in flags:
        if flag.get("source") == "listing_text":
            assert 0 <= flag["start"] < flag["end"] <= len(listing["listing_text"])
            assert listing["listing_text"][flag["start"]:flag["end"]] == flag["evidence"]
        else:
            # A domain comparison is synthesized from two inputs, not a text span.
            assert "start" not in flag
            assert "end" not in flag


def test_detects_messaging_app_contact():
    flags = scan_listing("Send your CV to our recruiter on WhatsApp.")
    assert [flag["code"] for flag in flags] == ["messaging_app_contact"]


def test_detects_upfront_registration_fee():
    flags = scan_listing("A registration fee is required before starting.")
    assert "upfront_payment" in [flag["code"] for flag in flags]


@pytest.mark.parametrize(
    ("text", "evidence"),
    [
        ("Pay a registration fee before hiring.", "Pay a registration fee"),
        ("Please pay an equipment deposit before starting.", "pay an equipment deposit"),
        ("Applicants must pay training fees before the interview.", "pay training fees"),
    ],
)
def test_payment_evidence_keeps_the_complete_fee_or_deposit_phrase(text, evidence):
    flag, = scan_listing(text)
    assert flag["code"] == "upfront_payment"
    assert flag["evidence"] == evidence
    assert flag["end"] - flag["start"] == len(evidence)
    assert text[flag["start"]:flag["end"]] == evidence


def test_detects_free_recruiter_email():
    flags = scan_listing(
        "Junior developer internship",
        recruiter_email="recruiter@gmail.com",
    )
    assert "free_email_domain" in [flag["code"] for flag in flags]


def test_detects_email_and_company_domain_mismatch():
    flags = scan_listing(
        "Apply for our software internship.",
        recruiter_email="jobs@unrelated-example.org",
        company_url="https://example.com/careers",
    )
    assert "email_url_domain_mismatch" in [flag["code"] for flag in flags]


def test_does_not_flag_matching_company_domain():
    flags = scan_listing(
        "Apply for our software internship.",
        recruiter_email="jobs@example.com",
        company_url="https://www.example.com/careers",
    )
    assert flags == []


def test_does_not_flag_ordinary_listing():
    flags = scan_listing(
        "We are looking for a junior developer. "
        "The internship includes mentoring and a monthly stipend.",
        recruiter_email="careers@example.com",
        company_url="https://example.com",
    )
    assert flags == []


def test_invalid_email_is_ignored():
    flags = scan_listing(
        "An exciting opportunity.",
        recruiter_email="not-an-email",
        company_url="https://example.com",
    )
    assert flags == []


def test_free_email_is_not_also_reported_as_domain_mismatch():
    flags = scan_listing(
        "Apply today.",
        recruiter_email="person@yahoo.com",
        company_url="https://example.com",
    )
    assert [flag["code"] for flag in flags] == ["free_email_domain"]


@pytest.mark.parametrize(
    "text",
    [
        "A registration fee is not required for this internship.",
        "Upfront fees are never required for this paid position.",
        "A training fee isn't required; the employer supplies all materials.",
        "We do not require applicants to pay for equipment.",
        "We will never ask candidates to pay upfront.",
        "The employer will cover all training fees for successful applicants.",
        "Do not message us on WhatsApp. Use the company application form.",
        "Contact our lab about research using signal processing to analyze audio.",
        "Contact the museum about an exhibition on telegram history this summer.",
    ],
)
def test_common_denials_are_not_requests(text):
    assert scan_listing(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "No experience is needed, pay a registration fee to reserve an interview.",
        "No upfront fee is required. Pay for training before starting.",
        "Never pay for equipment; however, pay a registration fee here.",
        "We never ask you to pay upfront, but pay for training before starting.",
        "We will not interview applicants until they pay a registration fee.",
    ],
)
def test_unrelated_or_earlier_negation_does_not_hide_payment_request(text):
    flags = scan_listing(text)
    assert [flag["code"] for flag in flags] == ["upfront_payment"]
    assert text[flags[0]["start"]:flags[0]["end"]] == flags[0]["evidence"]


def test_negated_contact_does_not_hide_a_later_contact_request():
    text = "We do not contact you on WhatsApp, but contact us on Telegram."
    flag, = scan_listing(text)
    assert flag["code"] == "messaging_app_contact"
    assert flag["evidence"] == "contact us on Telegram"


@pytest.mark.parametrize("contrast", ["but", "however", "instead", "yet"])
@pytest.mark.parametrize(
    ("denial", "positive_clause", "code", "evidence"),
    [
        (
            "No payment is required",
            "pay for training before starting.",
            "upfront_payment",
            "pay for training",
        ),
        (
            "You do not pay for the interview",
            "a registration fee is required.",
            "upfront_payment",
            "registration fee",
        ),
        (
            "We will never contact applicants by email",
            "contact us on Telegram.",
            "messaging_app_contact",
            "contact us on Telegram",
        ),
    ],
)
def test_denial_candidate_cannot_consume_a_request_after_a_contrast(
    contrast, denial, positive_clause, code, evidence
):
    text = f"{denial}, {contrast} {positive_clause}"
    flag, = scan_listing(text)
    assert flag["code"] == code
    assert flag["evidence"] == evidence
    assert flag["start"] == text.index(evidence, len(denial))
    assert text[flag["start"]:flag["end"]] == evidence


@pytest.mark.parametrize(
    ("email", "company_url"),
    [
        ("jobs@careers.example.com", "https://example.com"),
        ("jobs@EXAMPLE.COM", "https://WWW.EXAMPLE.COM./careers"),
        ("jobs@team.example-project.github.io", "https://example-project.github.io"),
    ],
)
def test_same_registrable_domain_avoids_mismatch(email, company_url):
    assert scan_listing("A paid internship with a named supervisor.", email, company_url) == []


@pytest.mark.parametrize(
    ("email", "company_url"),
    [
        ("jobs@notexample.com", "https://example.com"),
        ("jobs@example.co.uk", "https://unrelated.co.uk"),
        ("jobs@example.com", "https://example.com.unrelated.org"),
    ],
)
def test_domain_comparison_respects_boundaries(email, company_url):
    flags = scan_listing("A paid internship with a named supervisor.", email, company_url)
    assert [flag["code"] for flag in flags] == ["email_url_domain_mismatch"]


def test_evidence_offsets_use_unicode_code_points():
    text = "🎓 Paid internship. Contact us on WhatsApp to arrange an interview."
    flag, = scan_listing(text)
    assert flag["source"] == "listing_text"
    assert flag["start"] == text.index("Contact")
    assert text[flag["start"]:flag["end"]] == flag["evidence"]


@pytest.mark.parametrize(
    "listing",
    [
        listing for listing in SYNTHETIC_LISTINGS
        if listing["id"] in {
            "signal_processing_research",
            "denial_does_not_hide_later_request",
            "sibling_company_subdomains",
            "small_business_free_email_observation",
        }
    ],
    ids=lambda listing: listing["id"],
)
def test_api_preserves_synthetic_observations(listing):
    payload = {
        key: listing[key]
        for key in ("listing_text", "recruiter_email", "company_url")
        if key in listing
    }
    with TestClient(app) as client:
        response = client.post("/api/v1/analyze", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert sorted(flag["code"] for flag in body["flags"]) == sorted(listing["expected_codes"])
    assert body["flag_count"] == len(body["flags"])
    assert "not proof of fraud" in body["disclaimer"]
    for flag in body["flags"]:
        if flag["code"] in {"messaging_app_contact", "upfront_payment"}:
            assert flag["source"] == "listing_text"
            assert listing["listing_text"][flag["start"]:flag["end"]] == flag["evidence"]


def test_registration_fee_request_is_flagged():
    flags = scan_listing("Applicants must pay a registration fee.")
    assert [flag["code"] for flag in flags] == ["upfront_payment"]


def test_explicit_fee_denials_do_not_trigger_payment_flag():
    for text in (
        "We never charge a registration fee.",
        "We don't require a training fee.",
        "No registration fee is required to apply.",
        "Applicants do not pay an upfront fee.",
    ):
        assert scan_listing(text) == [], text


def test_fee_denial_preserves_separate_payment_request_and_its_evidence():
    for separator in (". ", ", but ", " and "):
        text = "We never charge a registration fee" + separator + "a training fee is required."
        flags = scan_listing(text)
        assert len(flags) == 1
        assert flags[0]["code"] == "upfront_payment"
        assert flags[0]["evidence"] == "training fee"


def test_fee_denial_preserves_other_rules():
    flags = scan_listing("Contact us on Telegram. We never charge a registration fee.")
    assert [flag["code"] for flag in flags] == ["messaging_app_contact"]
