"""Deterministic checks for common job-listing warning signs.

These rules identify signals for further review; they do not determine whether
an opportunity is fraudulent.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

FREE_EMAIL_DOMAINS = {
    "gmail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "icloud.com",
    "proton.me",
}

_FEE = r"(?:upfront|registration|training)\s+fees?\b"
_FEE_DENIAL = re.compile(
    rf"\b(?:(?:never|do\s+not|does\s+not|don['’]t|doesn['’]t)\s+"
    rf"(?:charge|require|pay)\s+(?:(?:a|an|any)\s+)?{_FEE}"
    rf"|no\s+{_FEE}\s+(?:is|are)\s+required\b)",
    re.IGNORECASE,
)

RULES: tuple[tuple[str, str, re.Pattern[str], str], ...] = (
    (
        "messaging_app_contact",
        "medium",
        re.compile(r"\b(?:whatsapp|telegram|signal)\b", re.IGNORECASE),
        "The listing asks applicants to communicate through a messaging app.",
    ),
    (
        "upfront_payment",
        "high",
        re.compile(
            r"\b(?:pay|payment|fee|deposit|purchase)\b.{0,45}"
            r"\b(?:upfront|in advance|before (?:starting|interview|hiring)|"
            r"training|registration|equipment)\b"
            r"|\b(?:upfront|registration|training)\s+fee\b",
            re.IGNORECASE,
        ),
        "The listing appears to ask the applicant to pay money.",
    ),
)


def _hostname(value: str) -> str | None:
    """Return a normalized hostname from a URL-like value."""
    candidate = value.strip()
    if not candidate:
        return None
    if "://" not in candidate:
        candidate = f"https://{candidate}"
    try:
        hostname = urlparse(candidate).hostname
    except ValueError:
        return None
    return hostname.lower().removeprefix("www.") if hostname else None


def scan_listing(
    text: str,
    recruiter_email: str | None = None,
    company_url: str | None = None,
) -> list[dict[str, str]]:
    """Return structured warning flags found in a job or internship listing."""
    flags: list[dict[str, str]] = []

    for code, severity, pattern, explanation in RULES:
        # A newline keeps the payment pattern from matching across a fee denial.
        searchable = _FEE_DENIAL.sub("\n", text) if code == "upfront_payment" else text
        match = pattern.search(searchable)
        if match:
            flags.append(
                {
                    "code": code,
                    "severity": severity,
                    "evidence": match.group(0),
                    "explanation": explanation,
                }
            )

    if recruiter_email:
        email_match = re.fullmatch(
            r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})",
            recruiter_email.strip(),
        )
        if email_match:
            email_domain = email_match.group(1).lower()
            if email_domain in FREE_EMAIL_DOMAINS:
                flags.append(
                    {
                        "code": "free_email_domain",
                        "severity": "medium",
                        "evidence": recruiter_email.strip(),
                        "explanation": (
                            "The recruiter uses a free email provider rather "
                            "than a company-branded domain."
                        ),
                    }
                )

            company_domain = _hostname(company_url or "")
            if (
                company_domain
                and email_domain not in FREE_EMAIL_DOMAINS
                and email_domain != company_domain
            ):
                flags.append(
                    {
                        "code": "email_url_domain_mismatch",
                        "severity": "medium",
                        "evidence": f"{email_domain} != {company_domain}",
                        "explanation": (
                            "The recruiter email domain differs from the "
                            "company website domain. This can have legitimate "
                            "causes, so verify the relationship independently."
                        ),
                    }
                )

    return flags
