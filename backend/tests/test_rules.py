from offershield.rules import scan_listing


def test_detects_messaging_app_contact():
    flags = scan_listing("Send your CV to our recruiter on WhatsApp.")
    assert [flag["code"] for flag in flags] == ["messaging_app_contact"]


def test_detects_upfront_registration_fee():
    flags = scan_listing("A registration fee is required before starting.")
    assert "upfront_payment" in [flag["code"] for flag in flags]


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
