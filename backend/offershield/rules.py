"""Deterministic checks for common job-listing warning signs.

These rules identify signals for further review; they do not determine whether
an opportunity is fraudulent.
"""
from __future__ import annotations

import re

import tldextract

from offershield.verification import InvalidDomain, normalize_domain

FREE_EMAIL_DOMAINS = {
    "gmail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "icloud.com",
    "proton.me",
}

# Use the bundled suffix list, including hosted-site boundaries such as
# github.io. Scanning a listing must not download a suffix list or resolve DNS.
_SUFFIXES = tldextract.TLDExtract(
    cache_dir=None, suffix_list_urls=(), include_psl_private_domains=True
)

RULES: tuple[tuple[str, str, re.Pattern[str], str], ...] = (
    (
        "messaging_app_contact",
        "medium",
        re.compile(
            r"\b(?:contact|message|reach|chat|connect|apply|reply|respond|"
            r"interviews?|send|submit|join)\b"
            r"(?:(?!\b(?:but|however|instead|yet)\b)[^.!?;\n]){0,65}?"
            r"\b(?:on|via|through|using|over)\s+(?:the\s+)?"
            r"(?:whatsapp|telegram(?!\s+history\b)|signal(?!\s+processing\b))\b"
            r"|\b(?:whatsapp|telegram|signal)\b[ \t]*(?::|at|[-–—])?"
            r"[ \t]*(?:@[A-Za-z0-9_]{3,}\b|\+[0-9][0-9 ()-]{6,20}[0-9])"
            r"|https?://(?:www\.)?(?:wa\.me|t\.me|telegram\.me)/"
            r"[A-Za-z0-9_+][A-Za-z0-9_+/-]*",
            re.IGNORECASE,
        ),
        (
            "The listing includes a messaging-app contact request or handle. "
            "Verify who is behind it through an independent company contact."
        ),
    ),
    (
        "upfront_payment",
        "high",
        re.compile(
            r"\b(?:pay|payment|fees?|deposit|purchase)\b"
            r"(?:(?!\b(?:but|however|instead|yet)\b)[^.!?;\n]){0,60}?"
            r"\b(?:upfront|in advance|before (?:your |the |an )?"
            r"(?:starting|interview|hiring)|"
            r"training|registration|equipment)\b"
            r"(?:[ \t]+(?:fees?|deposits?|payments?)\b)?"
            r"|\b(?:upfront|registration|training|application|equipment)"
            r"\s+(?:fees?|deposits?|payments?)\b",
            re.IGNORECASE,
        ),
        "The listing appears to ask the applicant to pay money.",
    ),
)

# These deliberately bounded patterns handle common denials, not general
# natural-language negation. A contrast or a new sentence starts a new context.
# The rule windows above use the same boundaries: a rejected earlier candidate
# must not consume a request from a later clause.
_CLAUSE_BOUNDARY = re.compile(
    r"[.!?;\n]|\b(?:but|however|instead|yet)\b", re.IGNORECASE
)
_NEGATION_BEFORE = re.compile(
    r"\b(?:no|without)\s+(?:(?:any|a|an|mandatory)\s+){0,2}$"
    r"|\b(?:never|not|do\s+not|don['’]t|does\s+not|doesn['’]t|"
    r"will\s+not|won['’]t)\s+"
    r"(?:(?:ever|be|required|expected|asked|ask|require|need|have|"
    r"to|pay|charge|request|make|you|applicants|candidates|a|an|any)\s+){0,8}$",
    re.IGNORECASE,
)
_DENIED_REQUIREMENT = (
    r"\s+(?:(?:is|are|will|would|must)\s+(?:not|never)\s+(?:be\s+)?"
    r"|(?:isn['’]t|aren['’]t)\s+)"
    r"(?:required|charged|needed|requested|expected|payable)\b"
)
_NEGATION_AFTER = re.compile(r"^" + _DENIED_REQUIREMENT, re.IGNORECASE)
_NEGATION_WITHIN = re.compile(
    r"^(?:(?:upfront|registration|training|application|equipment)\s+)?"
    r"(?:payments?|fees?|deposits?|purchases?)" + _DENIED_REQUIREMENT,
    re.IGNORECASE,
)
_EMPLOYER_SUBJECT = re.compile(
    r"\b(?:we|the\s+(?:company|employer))\s+(?:will\s+)?$",
    re.IGNORECASE,
)
_EMPLOYER_COVERS = re.compile(
    r"\b(?:we|the\s+(?:company|employer))\s+(?:will\s+)?"
    r"(?:pay|cover|reimburse)\s+(?:for\s+)?"
    r"(?:(?:your|all|the|any|a|an)\s+){0,2}$",
    re.IGNORECASE,
)


def _is_negated(text: str, match: re.Match[str]) -> bool:
    prefix = _CLAUSE_BOUNDARY.split(text[max(0, match.start() - 100):match.start()])[-1]
    suffix = text[match.end():match.end() + 60]
    return bool(
        _NEGATION_BEFORE.search(prefix)
        or _NEGATION_AFTER.match(suffix)
        or _NEGATION_WITHIN.match(match.group(0) + suffix)
    )


def _employer_pays(text: str, match: re.Match[str]) -> bool:
    prefix = _CLAUSE_BOUNDARY.split(text[max(0, match.start() - 100):match.start()])[-1]
    return bool(
        (re.match(r"pay\b", match.group(0), re.IGNORECASE) and _EMPLOYER_SUBJECT.search(prefix))
        or _EMPLOYER_COVERS.search(prefix)
    )


def _hostname(value: str) -> str | None:
    """Normalize a company hostname without performing a network lookup."""
    try:
        return normalize_domain(value)
    except InvalidDomain:
        return None


def _email_domain(value: str) -> str | None:
    # Preserve the scanner's simple unquoted-address contract; domain
    # normalization also supports internationalized hostnames.
    if not re.fullmatch(r"[A-Za-z0-9._%+-]+@[^@]+", value.strip()):
        return None
    try:
        return normalize_domain(value, kind="email")
    except InvalidDomain:
        return None


def _registered_domain(hostname: str) -> str:
    return _SUFFIXES(hostname).top_domain_under_public_suffix or hostname


def scan_listing(
    text: str,
    recruiter_email: str | None = None,
    company_url: str | None = None,
) -> list[dict[str, str | int]]:
    """Return observations, not a fraud verdict.

    Text offsets use Python Unicode code points in the submitted listing.
    Shared registrable domains avoid one mismatch flag; they do not establish
    that a recruiter is authorized or that an opportunity is legitimate.
    """
    flags: list[dict[str, str | int]] = []

    for code, severity, pattern, explanation in RULES:
        match = next(
            (
                candidate for candidate in pattern.finditer(text)
                if not _is_negated(text, candidate)
                and not (code == "upfront_payment" and _employer_pays(text, candidate))
            ),
            None,
        )
        if match:
            flags.append(
                {
                    "code": code,
                    "severity": severity,
                    "evidence": match.group(0),
                    "explanation": explanation,
                    "source": "listing_text",
                    "start": match.start(),
                    "end": match.end(),
                }
            )

    if recruiter_email:
        email_domain = _email_domain(recruiter_email)
        if email_domain:
            if email_domain in FREE_EMAIL_DOMAINS:
                flags.append(
                    {
                        "code": "free_email_domain",
                        "severity": "medium",
                        "evidence": recruiter_email.strip(),
                        "explanation": (
                            "The recruiter uses a free email provider rather "
                            "than a company-branded domain. Legitimate small "
                            "businesses can do this too; verify independently."
                        ),
                    }
                )

            company_domain = _hostname(company_url or "")
            if (
                company_domain
                and email_domain not in FREE_EMAIL_DOMAINS
                and _registered_domain(email_domain) != _registered_domain(company_domain)
            ):
                flags.append(
                    {
                        "code": "email_url_domain_mismatch",
                        "severity": "medium",
                        "evidence": f"{email_domain} != {company_domain}",
                        "explanation": (
                            "The recruiter email and company website have "
                            "different registrable domains. This can have legitimate "
                            "causes, so verify the relationship independently."
                        ),
                    }
                )

    return flags
