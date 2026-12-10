"""Run real browser checks against a local or already-running OfferShield app."""

from __future__ import annotations

import argparse
import http.client
import json
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit


@contextmanager
def local_server():
    """Keep the test server and its cleanup within this process's lifetime."""
    backend = Path(__file__).resolve().parents[1] / "backend"
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]

    with tempfile.TemporaryFile(mode="w+") as logs:
        process = subprocess.Popen(
            [
                sys.executable, "-m", "uvicorn", "offershield.main:app",
                "--host", "127.0.0.1", "--port", str(port),
            ],
            cwd=backend,
            stdout=logs,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 20
            while True:
                if process.poll() is not None:
                    raise RuntimeError("The local API exited before it became ready")
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                try:
                    connection.request("GET", "/health")
                    response = connection.getresponse()
                    if response.status == 200 and json.loads(response.read()) == {"status": "ok"}:
                        break
                except (OSError, ValueError, http.client.HTTPException):
                    pass
                finally:
                    connection.close()
                if time.monotonic() >= deadline:
                    raise RuntimeError("The local API did not become ready within 20 seconds")
                time.sleep(0.1)

            yield f"http://127.0.0.1:{port}"
        except Exception:
            logs.seek(0)
            print(logs.read(), file=sys.stderr)
            raise
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def browser_checks(base_url: str, artifacts: Path | None) -> None:
    # Browser tooling is a development dependency, never an API runtime dependency.
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import expect, sync_playwright

    expected_origin = urlsplit(base_url)[:2]
    page_errors = []
    external_requests = []
    if artifacts:
        artifacts.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(
            viewport={"width": 1440, "height": 1000}, accept_downloads=True
        )
        page = context.new_page()
        page.set_default_timeout(10_000)
        page.on("pageerror", lambda error: page_errors.append(str(error)))

        def record_request(request):
            parsed = urlsplit(request.url)
            if parsed.scheme in {"http", "https"} and parsed[:2] != expected_origin:
                external_requests.append(request.url)

        page.on("request", record_request)

        # Public providers are deliberately mocked. CI tests presentation and
        # explicit consent without depending on DNS or a registry's uptime.
        domain_requests = []
        domain_mode = "facts"

        def mock_domain_lookup(route):
            payload = route.request.post_data_json
            domain_requests.append(payload)
            if domain_mode == "invalid":
                route.fulfill(status=422, content_type="application/json", body=json.dumps({
                    "detail": "Use a public domain with a recognized suffix.",
                }))
                return
            if domain_mode == "invalid_model":
                route.fulfill(status=422, content_type="application/json", body=json.dumps({
                    "detail": [{"loc": ["body", "value"], "msg": "Invalid value"}],
                }))
                return
            if domain_mode == "rate_limit":
                route.fulfill(status=429, headers={"Retry-After": "17"},
                              content_type="application/json", body=json.dumps({
                                  "detail": "Please wait before another lookup.",
                              }))
                return
            company = payload["kind"] == "company"
            facts = {
                "domain": "careers.example.com" if company else "mail.example.com",
                "registration_domain": "example.com",
                "checked_at": "2026-12-08T12:00:00Z",
                "cache_hit": company,
                "rdap": {
                    "status": "available" if company else "unavailable",
                    "source": "https://rdap.verisign.com/com/v1/domain/example.com",
                    "registered_at": "2026-12-04T12:00:00Z" if company else None,
                    "age_days": 4 if company else None,
                    "reason": None if company else "timeout",
                },
                "mx": {
                    "status": "available" if company else "not_found",
                    "records": [{"priority": 10, "host": "mx.example.com."}] if company else [],
                    "null_mx": False if company else None,
                    "reason": None if company else "dns_name_not_found",
                },
            }
            if domain_mode == "null_mx":
                facts["mx"] = {
                    "status": "available", "records": [{"priority": 0, "host": "."}],
                    "null_mx": True, "reason": "null_mx",
                }
            if domain_mode == "no_mx":
                facts["mx"] = {
                    "status": "available", "records": [],
                    "null_mx": False, "reason": "no_mx_record",
                }
            route.fulfill(status=200, content_type="application/json", body=json.dumps(facts))

        page.route("**/api/v1/verify-domain", mock_domain_lookup)

        def check_example(name: str, expected_codes: set[str]):
            page.get_by_role("button", name=name, exact=True).click()
            with page.expect_response(
                lambda response: response.url.endswith("/api/v1/analyze")
                and response.request.method == "POST"
            ) as received:
                page.locator("#submit-button").click()
            response = received.value
            assert response.status == 200, f"{name}: API returned HTTP {response.status}"
            result = response.json()
            assert {flag["code"] for flag in result["flags"]} == expected_codes
            assert result["flag_count"] == len(expected_codes)
            expect(page.locator("#results")).to_be_visible()
            expect(page.locator(".flag")).to_have_count(len(expected_codes))

        try:
            page.goto(base_url + "/")
            expect(page.locator("#listing-fields")).to_be_enabled()
            if artifacts:
                page.screenshot(path=str(artifacts / "desktop.png"), full_page=True)

            check_example(
                "Payment request",
                {"upfront_payment", "messaging_app_contact", "free_email_domain"},
            )
            expect(page.locator("#flag-list")).to_contain_text("registration fee")
            expect(page.locator("#flag-list")).to_contain_text("Telegram")
            page.locator("#verification-checklist input").first.check()
            with page.expect_download() as downloaded:
                page.locator("#download-button").click()
            notes = Path(downloaded.value.path()).read_text(encoding="utf-8")
            assert "RULE FINDINGS: 3" in notes
            assert "[x] Find the role" in notes
            assert "recruitment.team@gmail.com" in notes
            assert "Not checked: employer identity" in notes
            assert "EXTERNAL DOMAIN CHECKS" in notes
            assert not domain_requests, "The rule scan must not trigger external lookups"

            # Notes must not silently refer to an older version of the form.
            page.locator("#recruiter-email").fill("changed@company.example")
            expect(page.locator("#results")).to_be_hidden()
            expect(page.locator("#download-button")).to_be_disabled()
            expect(page.locator("#verification-checklist input:checked")).to_have_count(0)

            check_example("Ordinary internship", set())
            expect(page.locator("#results-title")).to_have_text("No rules matched")
            check_example("Different domains", {"email_url_domain_mismatch"})
            expect(page.locator(".flag-evidence")).to_have_text(
                "example.org != example.com"
            )

            # Exercise input and submission using the keyboard, including focus order.
            page.get_by_role("button", name="Clear", exact=True).click()
            expect(page.locator("#listing-text")).to_be_focused()
            page.keyboard.type("A paid internship with clear duties and weekly mentoring.")
            page.keyboard.press("Tab")
            expect(page.locator("#recruiter-email")).to_be_focused()
            page.keyboard.type("careers@northpine.example")
            page.keyboard.press("Tab")
            expect(page.locator("#company-url")).to_be_focused()
            page.keyboard.type("https://northpine.example")
            page.keyboard.press("Tab")
            expect(page.locator("#submit-button")).to_be_focused()
            page.keyboard.press("Enter")
            expect(page.locator("#results-title")).to_have_text("No rules matched")
            expect(page.locator("#results-title")).to_be_focused()

            page.locator("#recruiter-email").fill("person@mail.example.com")
            page.locator("#company-url").fill("https://careers.example.com/jobs")
            page.locator("#submit-button").click()
            expect(page.locator("#results")).to_be_visible()
            assert not domain_requests, "Adding contact details must not start a lookup"
            page.locator("#verify-company").click()
            company_card = page.locator("#domain-result-company")
            expect(company_card).to_contain_text("careers.example.com")
            expect(company_card).to_contain_text("Registration · registrable parent domain")
            expect(company_card).to_contain_text("Age at check: 4 days")
            expect(company_card).to_contain_text("From cache")
            expect(company_card).to_contain_text("2026-12-08 12:00:00 UTC")
            expect(company_card).to_contain_text("https://rdap.verisign.com/com/v1/domain/example.com")
            expect(company_card).to_contain_text("Priority 10 · mx.example.com.")
            assert domain_requests[-1] == {
                "value": "https://careers.example.com/jobs", "kind": "company",
            }

            page.locator("#verify-email").click()
            email_card = page.locator("#domain-result-email")
            expect(email_card).to_contain_text("mail.example.com")
            expect(email_card).to_contain_text("Registration date unavailable")
            expect(email_card).to_contain_text("Reason: timeout")
            expect(email_card).to_contain_text("DNS name not found")
            expect(email_card).to_contain_text("Reason: dns_name_not_found")
            expect(email_card).to_contain_text("Not from cache")
            assert "Age at check" not in email_card.inner_text()
            assert domain_requests[-1] == {"value": "person@mail.example.com", "kind": "email"}
            with page.expect_download() as domain_download:
                page.locator("#download-button").click()
            domain_notes = Path(domain_download.value.path()).read_text(encoding="utf-8")
            assert "Registrable parent domain: example.com" in domain_notes
            assert "Parent domain age at check: 4 days" in domain_notes
            assert "Registration reason: timeout" in domain_notes
            assert "MX reason: dns_name_not_found" in domain_notes
            assert "Exact hostname: mail.example.com" in domain_notes

            domain_mode = "null_mx"
            page.locator("#verify-company").click()
            expect(company_card).to_contain_text("Domain declares no mail service (null MX)")
            domain_mode = "no_mx"
            page.locator("#verify-company").click()
            expect(company_card).to_contain_text("No MX records returned")
            expect(company_card).to_contain_text("fall back to address records")
            domain_mode = "invalid"
            page.locator("#verify-company").click()
            expect(page.locator("#domain-error")).to_contain_text("Use a public domain")
            expect(company_card).to_have_count(0)
            expect(page.locator("#verify-company")).to_be_enabled()
            domain_mode = "invalid_model"
            page.locator("#verify-company").click()
            expect(page.locator("#domain-error")).to_contain_text("Reserved .example domains")
            domain_mode = "rate_limit"
            page.locator("#verify-email").click()
            expect(page.locator("#domain-error")).to_contain_text("17 seconds")
            expect(page.locator("#verify-email")).to_be_enabled()
            expect(page.locator("#download-button")).to_be_enabled()

            page.locator("#recruiter-email").fill("changed@example.com")
            expect(page.locator(".domain-card")).to_have_count(0)
            expect(page.locator("#domain-error")).to_be_hidden()
            expect(page.locator("#download-button")).to_be_disabled()
            domain_mode = "facts"

            page.route(
                "**/api/v1/analyze",
                lambda route: route.fulfill(status=503, body="Temporarily unavailable"),
            )
            page.locator("#submit-button").click()
            expect(page.locator("#form-error")).to_contain_text("server could not finish")
            expect(page.locator("#listing-fields")).to_be_enabled()
            expect(page.locator("#download-button")).to_be_disabled()
            page.unroute("**/api/v1/analyze")

            # Mock only the dangerous response text; the normal scenarios above use
            # the real API. This proves API content cannot create DOM elements.
            evidence = '<img id="injected-evidence" src="/unexpected-image" onerror="window.injected=true">'
            page.route(
                "**/api/v1/analyze",
                lambda route: route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({
                        "flag_count": 1,
                        "flags": [{
                            "code": "upfront_payment",
                            "severity": "high",
                            "evidence": evidence,
                            "explanation": "<script>window.injected=true</script>",
                        }],
                        "disclaimer": "<b>This should remain plain text.</b>",
                    }),
                ),
            )
            page.locator("#submit-button").click()
            expect(page.locator(".flag-evidence")).to_have_text(evidence)
            expect(page.locator("#injected-evidence")).to_have_count(0)
            expect(page.locator("#flag-list script")).to_have_count(0)
            assert page.evaluate("window.injected === undefined")
            page.unroute("**/api/v1/analyze")

            check_example(
                "Payment request",
                {"upfront_payment", "messaging_app_contact", "free_email_domain"},
            )
            for width in (375, 320):
                page.set_viewport_size({"width": width, "height": 812})
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= document.documentElement.clientWidth"
                ), f"Horizontal overflow at {width}px"
            if artifacts:
                page.set_viewport_size({"width": 375, "height": 812})
                page.screenshot(path=str(artifacts / "mobile.png"), full_page=True)

            page.locator("#verification-checklist input").first.check()
            page.reload()
            expect(page.locator("#results")).to_be_hidden()
            expect(page.locator("#verification-checklist input:checked")).to_have_count(0)
            assert page.evaluate("localStorage.length + sessionStorage.length") == 0
            assert not page_errors, page_errors
            assert not external_requests, external_requests

            examples_payment = "Remote assistant internship — synthetic example.\n\nHelp with scheduling and basic admin. Pay a registration fee before starting, then message our coordinator on Telegram to receive your first tasks."

            # No listing text leaves through the optional AI route automatically.
            ai_requests = []
            page.route(
                "**/api/v1/reasoning",
                lambda route: (
                    ai_requests.append(route.request.post_data_json),
                    route.fulfill(status=503, body="AI is not configured"),
                ),
            )
            check_example("Ordinary internship", set())
            expect(page.locator("#ai-controls")).to_be_hidden()
            expect(page.locator("#ai-availability")).to_contain_text("disabled")
            assert not ai_requests
            page.unroute("**/api/v1/reasoning")

            # This is a synthetic browser-only simulation: it does not enable
            # paid inference or make any real provider calls.
            page.route(
                "**/api/v1/ai-status",
                lambda route: route.fulfill(
                    status=200, content_type="application/json",
                    body='{"available":true}',
                ),
            )
            consented_requests = []
            ai_mode = "ok"
            ai_text = "registration fee"

            def mock_ai(route):
                consented_requests.append(route.request.post_data_json)
                if ai_mode == "rate":
                    route.fulfill(status=429, headers={"Retry-After": "19"},
                                  body="Rate limit")
                    return
                route.fulfill(status=200, content_type="application/json", body=json.dumps({
                    "findings": [{
                        "quote": ai_text,
                        "reason": "<img id='unsafe-ai'>This fee needs independent checking.",
                        "question": "Is the fee listed on the official careers website?",
                        "start": route.request.post_data_json["listing_text"].index(ai_text),
                        "end": route.request.post_data_json["listing_text"].index(ai_text) + len(ai_text),
                    }],
                    "disclaimer": "AI questions are not proof of fraud.",
                }))

            page.route("**/api/v1/reasoning", mock_ai)
            page.reload()
            check_example(
                "Payment request",
                {"upfront_payment", "messaging_app_contact", "free_email_domain"},
            )
            expect(page.locator("#ai-controls")).to_be_visible()
            expect(page.locator("#request-ai")).to_be_disabled()
            assert not consented_requests, "Normal rule scan must never trigger AI"
            page.locator("#ai-consent").check()
            expect(page.locator("#request-ai")).to_be_enabled()
            page.locator("#request-ai").click()
            expect(page.locator("#ai-findings")).to_contain_text("registration fee")
            expect(page.locator("#ai-findings")).to_contain_text("independent checking")
            expect(page.locator("#unsafe-ai")).to_have_count(0)
            expect(page.locator("#ai-consent")).not_to_be_checked()
            assert consented_requests == [{
                "listing_text": examples_payment,
                "consent_to_external_processing": True,
            }], "AI should receive only the consented listing text"
            with page.expect_download() as ai_download:
                page.locator("#download-button").click()
            ai_notes = Path(ai_download.value.path()).read_text(encoding="utf-8")
            assert "OPTIONAL AI QUESTIONS" in ai_notes
            assert "AI suggestion (unverified)" in ai_notes

            ai_mode = "rate"
            page.locator("#ai-consent").check()
            page.locator("#request-ai").click()
            expect(page.locator("#ai-error")).to_contain_text("19 seconds")
            assert not page.locator("#ai-findings").inner_text().strip()
            page.locator("#listing-text").fill(
                "Edited internship listing with ordinary conditions and duties."
            )
            expect(page.locator("#results")).to_be_hidden()
            expect(page.locator("#ai-consent")).not_to_be_checked()
            expect(page.locator("#ai-findings")).to_be_empty()
            page.unroute("**/api/v1/reasoning")
            page.unroute("**/api/v1/ai-status")
            no_js_context = browser.new_context(java_script_enabled=False)
            try:
                no_js_page = no_js_context.new_page()
                no_js_page.goto(base_url + "/")
                # Check the native fieldset attribute and its controls separately.
                expect(no_js_page.locator("#listing-fields")).to_have_attribute("disabled", "")
                controls = no_js_page.locator("#listing-form").locator("input, textarea, select, button")
                assert controls.count() > 0, "The no-JavaScript form must contain controls"
                for index in range(controls.count()):
                    expect(controls.nth(index)).to_be_disabled()
                api_docs_link = no_js_page.locator("noscript a[href='/docs']")
                expect(api_docs_link).to_be_visible()
                expect(api_docs_link).to_have_text("API documentation")
                expect(api_docs_link).to_have_attribute("href", "/docs")
            finally:
                no_js_context.close()
        except Exception:
            if artifacts:
                try:
                    page.screenshot(path=str(artifacts / "failure.png"), full_page=True)
                except (PlaywrightError, OSError) as error:
                    print(f"Could not capture failure screenshot: {error}", file=sys.stderr)
            raise
        finally:
            context.close()
            browser.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", help="Test an existing HTTP(S) app instead of starting Uvicorn")
    parser.add_argument("--artifacts-dir", type=Path, help="Save synthetic desktop/mobile screenshots here")
    args = parser.parse_args()
    if args.base_url:
        parsed = urlsplit(args.base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.query or parsed.fragment:
            parser.error("--base-url must be an HTTP(S) URL without a query or fragment")
        browser_checks(args.base_url.rstrip("/"), args.artifacts_dir)
    else:
        with local_server() as base_url:
            browser_checks(base_url, args.artifacts_dir)
    print("Frontend smoke test passed: real analysis, opt-in domain fixtures, export, keyboard, mobile and safe text rendering")
    return 0


if __name__ == "__main__":
    sys.exit(main())
