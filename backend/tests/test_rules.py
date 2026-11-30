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
