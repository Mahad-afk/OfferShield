(() => {
  "use strict";

  const form = document.querySelector("#listing-form");
  const fields = document.querySelector("#listing-fields");
  const listing = document.querySelector("#listing-text");
  const email = document.querySelector("#recruiter-email");
  const website = document.querySelector("#company-url");
  const submitButton = document.querySelector("#submit-button");
  const status = document.querySelector("#form-status");
  const errorMessage = document.querySelector("#form-error");
  const results = document.querySelector("#results");
  const resultTitle = document.querySelector("#results-title");
  const flagList = document.querySelector("#flag-list");
  const downloadButton = document.querySelector("#download-button");
  const domainPanel = document.querySelector("#domain-panel");
  const domainCards = document.querySelector("#domain-results");
  const domainStatus = document.querySelector("#domain-status");
  const domainError = document.querySelector("#domain-error");
  const domainButtons = {
    company: document.querySelector("#verify-company"),
    email: document.querySelector("#verify-email"),
  };
  const aiAvailability = document.querySelector("#ai-availability");
  const aiControls = document.querySelector("#ai-controls");
  const aiConsent = document.querySelector("#ai-consent");
  const aiButton = document.querySelector("#request-ai");
  const aiStatus = document.querySelector("#ai-status");
  const aiError = document.querySelector("#ai-error");
  const aiFindings = document.querySelector("#ai-findings");
  const aiSizeNote = document.querySelector("#ai-size-note");
  let aiAvailable = false;
  let aiRequest = null;
  const checkboxes = [...document.querySelectorAll("#verification-checklist input")];
  let review = null;
  let domainRequest = null;

  const examples = {
    payment: {
      listing_text: "Remote assistant internship — synthetic example.\n\nHelp with scheduling and basic admin. Pay a registration fee before starting, then message our coordinator on Telegram to receive your first tasks.",
      recruiter_email: "recruitment.team@gmail.com",
      company_url: "https://example.com",
    },
    ordinary: {
      listing_text: "Software engineering internship at Northpine — synthetic example.\n\nWork with a mentor on small bug fixes and automated tests. The paid placement lasts 12 weeks. Apply through the company’s careers page; interviews take place with the engineering team.",
      recruiter_email: "careers@example.com",
      company_url: "https://example.com",
    },
    mismatch: {
      listing_text: "Junior operations assistant at Northpine — synthetic example.\n\nHelp the team update order records and answer customer questions. The role is paid, with a clear schedule and weekly mentoring. Contact the recruiter below to discuss the role.",
      recruiter_email: "hiring@example.org",
      company_url: "https://example.com",
    },
  };

  const flagTitles = {
    upfront_payment: "A payment request",
    messaging_app_contact: "A messaging-app mention",
    free_email_domain: "A free email provider",
    email_url_domain_mismatch: "Different email and website domains",
  };

  const domainReasons = {
    unsupported_suffix: "Registration lookups do not support this domain suffix yet.",
    timeout: "The provider did not respond in time.",
    lookup_failed: "The lookup could not be completed.",
    unsafe_destination: "The lookup destination did not meet the service’s network restrictions.",
    redirect_not_followed: "The registry redirected this request; redirects are not followed.",
    upstream_error: "The registry returned an error.",
    response_too_large: "The registry response exceeded the service’s size limit.",
    invalid_response: "The provider returned data that could not be read.",
    domain_mismatch: "The registry returned a record for a different domain.",
    invalid_registration_date: "The registration date could not be interpreted.",
    future_registration_date: "The returned registration date is in the future.",
    registration_date_missing: "The registry did not supply a registration date.",
    ambiguous_registration_date: "The registry supplied conflicting registration dates.",
    rdap_record_not_found: "This registry query returned no record. That does not establish whether an employer exists.",
    dns_name_not_found: "DNS did not find this exact hostname.",
    no_mx_record: "No MX record was returned. Email delivery can sometimes fall back to address records.",
    null_mx: "This domain explicitly declares that it does not accept email.",
    invalid_null_mx: "DNS returned conflicting mail-service records.",
  };

  function updateCount() {
    document.querySelector("#character-count").textContent =
      listing.value.length.toLocaleString("en") + " / 20,000";
  }

  function updateChecklist() {
    const checked = checkboxes.filter((checkbox) => checkbox.checked).length;
    document.querySelector("#checklist-progress").textContent =
      checked + " of " + checkboxes.length + " personal checks marked";
  }

  function resetReview(message = "", resetChecklist = true) {
    if (domainRequest) domainRequest.controller.abort();
    domainRequest = null;
    if (aiRequest) aiRequest.controller.abort();
    aiRequest = null;
    aiConsent.checked = false;
    aiFindings.replaceChildren();
    aiStatus.textContent = "No AI request made.";
    aiError.hidden = true;
    aiError.textContent = "";
    review = null;
    results.hidden = true;
    flagList.replaceChildren();
    downloadButton.disabled = true;
    errorMessage.hidden = true;
    errorMessage.textContent = "";
    status.textContent = message;
    domainCards.replaceChildren();
    domainError.hidden = true;
    domainError.textContent = "";
    domainStatus.textContent = "No external lookups requested.";
    updateDomainButtons();
    updateAIButton();
    if (resetChecklist) {
      checkboxes.forEach((checkbox) => { checkbox.checked = false; });
      updateChecklist();
    }
  }

  function setBusy(busy) {
    // Lock the submitted fields so a response cannot describe newer input.
    fields.disabled = busy;
    form.setAttribute("aria-busy", String(busy));
    submitButton.firstChild.textContent = busy ? "Checking… " : "Check this listing ";
  }

  function textElement(tag, className, text) {
    const element = document.createElement(tag);
    element.className = className;
    element.textContent = text;
    return element;
  }

  function isAnalysis(value) {
    return value && Array.isArray(value.flags) &&
      Number.isInteger(value.flag_count) && value.flag_count === value.flags.length &&
      typeof value.disclaimer === "string" &&
      value.flags.every((flag) => flag &&
        ["code", "severity", "evidence", "explanation"].every(
          (key) => typeof flag[key] === "string"
        ));
  }

  function updateAIButton() {
    const tooLong = Boolean(review && review.payload.listing_text.length > 5000);
    aiSizeNote.hidden = !tooLong;
    aiButton.disabled = !aiAvailable || !review || !aiConsent.checked ||
      Boolean(aiRequest) || tooLong;
    aiButton.textContent = aiRequest ? "Requesting additional questions…" :
      "Request optional AI questions";
    aiControls.setAttribute("aria-busy", String(Boolean(aiRequest)));
  }

  async function loadAIAvailability() {
    // This request contains no listing or contact fields. Fail closed on any
    // networking error or unexpected response.
    try {
      const response = await fetch("/api/v1/ai-status", { cache: "no-store" });
      const info = await response.json();
      aiAvailable = response.ok && info && info.available === true;
    } catch (_error) {
      aiAvailable = false;
    }
    aiControls.hidden = !aiAvailable;
    aiAvailability.textContent = aiAvailable ?
      "Optional AI is configured. Use it only after removing personal information and confirming consent below. Your listing text will be sent to OpenAI." :
      "Optional AI is disabled or unavailable. The normal rule scanner still works and never sends listings to AI.";
    updateAIButton();
  }

  function isAIAdvice(data, sourceText) {
    return data && typeof data.disclaimer === "string" &&
      Array.isArray(data.findings) && data.findings.length <= 3 &&
      data.findings.every((finding) => finding &&
        ["quote", "reason", "question"].every((key) =>
          typeof finding[key] === "string" && finding[key].length > 0
        ) && Number.isInteger(finding.start) && finding.start >= 0 &&
        Number.isInteger(finding.end) && finding.end > finding.start &&
        finding.end <= sourceText.length &&
        sourceText.slice(finding.start, finding.end) === finding.quote);
  }

  function renderAIAdvice(advice) {
    aiFindings.replaceChildren();
    if (!advice.findings.length) {
      aiFindings.append(textElement("p", "ai-caution",
        "AI returned no additional questions. That does not mean the offer is safe."));
    }
    for (const item of advice.findings) {
      const card = document.createElement("article");
      card.className = "ai-finding";
      card.append(
        textElement("h4", "", "One point to verify"),
        textElement("p", "evidence-label", "Exact listing text"),
        textElement("code", "flag-evidence", item.quote),
        textElement("p", "ai-reason", item.reason),
        textElement("p", "ai-question", "Ask independently: " + item.question),
      );
      aiFindings.append(card);
    }
    aiFindings.append(textElement("p", "ai-caution", advice.disclaimer));
  }

  async function requestAI() {
    if (!aiAvailable || !review || !aiConsent.checked || aiRequest ||
        review.payload.listing_text.length > 5000) return;
    const targetReview = review;
    const controller = new AbortController();
    aiRequest = { controller };
    aiConsent.checked = false; // Every request requires a fresh affirmative choice.
    aiFindings.replaceChildren();
    aiError.hidden = true;
    aiError.textContent = "";
    aiStatus.textContent = "Requesting optional AI questions…";
    updateAIButton();
    const timeout = window.setTimeout(() => controller.abort(), 10000);
    let failure = "AI review could not be completed. Your rule findings are still available.";
    try {
      const response = await fetch("/api/v1/reasoning", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        // Do not include recruiter email or company website in AI requests.
        body: JSON.stringify({
          listing_text: targetReview.payload.listing_text,
          consent_to_external_processing: true,
        }),
        cache: "no-store",
        signal: controller.signal,
      });
      if (!response.ok) {
        if (response.status === 429) {
          const after = response.headers.get("Retry-After");
          failure = after && /^\d{1,6}$/.test(after) ?
            "AI request limit reached. Try again after " + Number(after) + " seconds." :
            "AI request limit reached. Try again later.";
        }
        throw new Error("AI returned HTTP " + response.status);
      }
      const advice = await response.json();
      if (!isAIAdvice(advice, targetReview.payload.listing_text)) {
        throw new Error("Unusable AI response");
      }
      if (review !== targetReview) return;
      targetReview.aiAdvice = advice;
      renderAIAdvice(advice);
      aiStatus.textContent = "Optional AI response received. Treat every suggestion as unverified.";
    } catch (error) {
      if (review !== targetReview) return;
      aiStatus.textContent = "";
      aiError.textContent = error.name === "AbortError" ?
        "Optional AI timed out. No new findings were recorded." : failure;
      aiError.hidden = false;
      aiError.focus();
    } finally {
      window.clearTimeout(timeout);
      if (aiRequest && aiRequest.controller === controller) {
        aiRequest = null;
        updateAIButton();
      }
    }
  }

  function updateDomainButtons() {
    for (const [kind, button] of Object.entries(domainButtons)) {
      const field = kind === "company" ? "company_url" : "recruiter_email";
      button.disabled = !review || !review.payload[field] || Boolean(domainRequest);
      button.textContent = domainRequest && domainRequest.kind === kind ?
        "Looking up domain…" : "Look up " + kind + " domain";
    }
    domainPanel.setAttribute("aria-busy", String(Boolean(domainRequest)));
    downloadButton.disabled = !review || Boolean(domainRequest);
    document.querySelector("#domain-input-note").textContent = review &&
      (review.payload.company_url || review.payload.recruiter_email) ?
        "Use a public domain. The made-up examples use documentation domains; a lookup describes those domains, not a fictional employer." :
        "Add a recruiter email or company website above, then run the listing check again.";
  }

  function isDomainVerification(value) {
    const statuses = ["available", "not_found", "unavailable"];
    const optionalText = (text) => text === null || typeof text === "string";
    const date = (text) => typeof text === "string" && Number.isFinite(Date.parse(text));
    return value && typeof value.domain === "string" && value.domain.length > 0 &&
      typeof value.registration_domain === "string" && value.registration_domain.length > 0 &&
      date(value.checked_at) && typeof value.cache_hit === "boolean" &&
      value.rdap && statuses.includes(value.rdap.status) &&
      optionalText(value.rdap.source) && optionalText(value.rdap.reason) &&
      (value.rdap.registered_at === null || date(value.rdap.registered_at)) &&
      (value.rdap.age_days === null ||
        (Number.isSafeInteger(value.rdap.age_days) && value.rdap.age_days >= 0)) &&
      (value.rdap.status !== "available" ||
        (date(value.rdap.registered_at) && Number.isSafeInteger(value.rdap.age_days))) &&
      value.mx && statuses.includes(value.mx.status) && optionalText(value.mx.reason) &&
      (value.mx.null_mx === null || typeof value.mx.null_mx === "boolean") &&
      Array.isArray(value.mx.records) && value.mx.records.every((record) =>
        record && Number.isInteger(record.priority) && record.priority >= 0 &&
        record.priority <= 65535 && typeof record.host === "string");
  }

  function utcTime(value) {
    return new Date(value).toISOString().replace("T", " ").replace(".000Z", "Z").replace("Z", " UTC");
  }

  function reasonText(reason) {
    return domainReasons[reason] || "This lookup did not return a usable answer.";
  }

  function appendReason(container, reason) {
    if (!reason) return;
    container.append(
      textElement("p", "fact-detail", reasonText(reason)),
      textElement("p", "fact-reason", "Reason: " + reason),
    );
  }

  function renderDomainFacts() {
    domainCards.replaceChildren();
    for (const kind of ["company", "email"]) {
      const facts = review.domainChecks[kind];
      if (!facts) continue;
      const card = document.createElement("article");
      card.className = "domain-card";
      card.id = "domain-result-" + kind;
      card.tabIndex = -1;
      card.append(
        textElement("h4", "", kind === "company" ? "Company website domain" : "Recruiter email domain"),
        textElement("p", "domain-host", facts.domain),
        textElement("p", "domain-meta", "Checked: " + utcTime(facts.checked_at)),
        textElement("p", "domain-meta", facts.cache_hit ?
          "From cache — the original check time is shown." : "Not from cache."),
      );

      const registration = document.createElement("section");
      registration.className = "domain-fact";
      registration.append(
        textElement("h5", "", "Registration · registrable parent domain"),
        textElement("p", "domain-host", facts.registration_domain),
      );
      if (facts.rdap.status === "available") {
        registration.append(
          textElement("p", "fact-status", "Registered: " + utcTime(facts.rdap.registered_at)),
          textElement("p", "fact-detail", "Age at check: " + facts.rdap.age_days.toLocaleString("en") + " days."),
          textElement("p", "fact-detail", "This is the parent domain’s age, not the age of this business, subdomain or job offer."),
        );
      } else {
        registration.append(textElement("p", "fact-status", facts.rdap.status === "not_found" ?
          "No registry record returned" : "Registration date unavailable"));
      }
      appendReason(registration, facts.rdap.reason);
      registration.append(textElement("p", "fact-source", "Registry source: " +
        (facts.rdap.source || "Not supplied for this lookup.")));

      const mail = document.createElement("section");
      mail.className = "domain-fact";
      mail.append(
        textElement("h5", "", "Mail routing · exact hostname"),
        textElement("p", "domain-host", facts.domain),
      );
      if (facts.mx.status === "available") {
        const label = facts.mx.null_mx ? "Domain declares no mail service (null MX)" :
          facts.mx.records.length ? "MX records returned" : "No MX records returned";
        mail.append(textElement("p", "fact-status", label));
        if (facts.mx.records.length) {
          const records = document.createElement("ul");
          records.className = "mx-records";
          facts.mx.records.forEach((record) => {
            records.append(textElement("li", "", "Priority " + record.priority + " · " + record.host));
          });
          mail.append(records);
        }
      } else {
        mail.append(textElement("p", "fact-status", facts.mx.status === "not_found" ?
          "DNS name not found" : "Mail records unavailable"));
      }
      appendReason(mail, facts.mx.reason);
      mail.append(textElement("p", "fact-source", "Source: DNS MX lookup through the server’s resolver."));
      card.append(registration, mail,
        textElement("p", "domain-caution", "These facts do not verify an employer, sender or particular mailbox."));
      domainCards.append(card);
    }
  }

  async function lookupDomain(kind) {
    if (!review || domainRequest) return;
    const field = kind === "company" ? "company_url" : "recruiter_email";
    const value = review.payload[field];
    if (!value) return;
    const targetReview = review;
    const controller = new AbortController();
    domainRequest = { kind, controller };
    delete review.domainChecks[kind];
    delete review.domainErrors[kind];
    renderDomainFacts();
    updateDomainButtons();
    domainError.hidden = true;
    domainError.textContent = "";
    domainStatus.textContent = "Looking up the " + kind + " domain…";
    const timeout = window.setTimeout(() => controller.abort(), 12000);
    let failureMessage = "Could not reach the lookup service. Please try again.";
    try {
      const response = await fetch("/api/v1/verify-domain", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ value, kind }),
        cache: "no-store",
        signal: controller.signal,
      });
      if (!response.ok) {
        if (response.status === 422) {
          const problem = await response.json().catch(() => null);
          failureMessage = problem && typeof problem.detail === "string" ? problem.detail :
            "Use a valid public domain, company URL or recruiter email. Reserved .example domains cannot be looked up.";
        } else if (response.status === 429) {
          const retry = response.headers.get("Retry-After");
          failureMessage = retry && /^\d{1,6}$/.test(retry) ?
            "Too many lookup requests. Please wait " + Number(retry) + " seconds before trying again." :
            "Too many lookup requests. Please wait a moment before trying again.";
        } else {
          failureMessage = "The lookup could not start. Please try again in a moment.";
        }
        throw new Error("Domain lookup returned HTTP " + response.status);
      }
      failureMessage = "The lookup returned an unreadable result. No domain facts were recorded.";
      const facts = await response.json();
      if (!isDomainVerification(facts)) throw new Error("Unexpected domain response");
      if (review !== targetReview) return;
      review.domainChecks[kind] = facts;
      renderDomainFacts();
      domainStatus.textContent = "Lookup response received. Read the status of each check below.";
      document.querySelector("#domain-result-" + kind).focus();
    } catch (error) {
      if (review !== targetReview) return;
      const message = error.name === "AbortError" ?
        "This lookup took too long. No domain result was recorded; please try again." : failureMessage;
      review.domainErrors[kind] = message;
      domainStatus.textContent = "";
      domainError.textContent = message;
      domainError.hidden = false;
      domainError.focus();
    } finally {
      window.clearTimeout(timeout);
      if (domainRequest && domainRequest.controller === controller) {
        domainRequest = null;
        updateDomainButtons();
      }
    }
  }

  function renderAnalysis(analysis) {
    const count = analysis.flag_count;
    resultTitle.textContent = count === 0 ? "No rules matched" :
      count + (count === 1 ? " thing to check" : " things to check");
    document.querySelector("#result-summary").textContent = count === 0 ?
      "This scanner covers only a few patterns. Continue with your own checks before sharing money or documents." :
      "Read each snippet in context, then use the checklist to decide what to ask next.";

    for (const flag of analysis.flags) {
      const article = document.createElement("article");
      article.className = "flag";
      if (flag.severity === "high") article.classList.add("high-priority");
      const heading = document.createElement("div");
      heading.className = "flag-heading";
      heading.append(
        textElement("h3", "", flagTitles[flag.code] || "A detail to review"),
        textElement("span", "flag-priority",
          flag.severity === "high" ? "Check first" : "Check the context"),
      );
      const evidenceLabel = flag.code === "email_url_domain_mismatch" ?
        "Compared domains" : flag.code === "free_email_domain" ?
          "Recruiter email" : "Matched text";
      article.append(
        heading,
        textElement("p", "flag-explanation", flag.explanation),
        textElement("p", "evidence-label", evidenceLabel),
        textElement("code", "flag-evidence", flag.evidence),
      );
      flagList.append(article);
    }

    document.querySelector("#result-disclaimer").textContent = analysis.disclaimer;
    results.hidden = false;
    updateDomainButtons();
    updateAIButton();
    status.textContent = "Check complete. " + resultTitle.textContent + ".";
    resultTitle.focus();
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (fields.disabled) return;
    const payload = { listing_text: listing.value.trim() };
    if (payload.listing_text.length < 20) {
      listing.setCustomValidity("Add at least 20 characters, excluding space at the edges.");
      listing.reportValidity();
      return;
    }
    if (!form.reportValidity()) return;
    if (email.value.trim()) payload.recruiter_email = email.value.trim();
    if (website.value.trim()) payload.company_url = website.value.trim();

    resetReview("Checking the listing…", false);
    setBusy(true);
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 12000);
    let failureMessage = "Could not reach OfferShield. Check your connection and try again.";

    try {
      const response = await fetch("/api/v1/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        cache: "no-store",
        signal: controller.signal,
      });
      if (!response.ok) {
        failureMessage = response.status === 422 ?
          "Please check the listing length and contact fields, then try again." :
          "The server could not finish this check. Please try again in a moment.";
        throw new Error("Analysis returned HTTP " + response.status);
      }
      failureMessage = "The server returned an unreadable result. Please try again.";
      const analysis = await response.json();
      if (!isAnalysis(analysis)) throw new Error("Unexpected analysis response");

      review = { payload, analysis, checkedAt: new Date(), domainChecks: {}, domainErrors: {} };
      renderAnalysis(analysis);
    } catch (error) {
      status.textContent = "";
      errorMessage.textContent = error.name === "AbortError" ?
        "This check took too long. Your text is still here; please try again." : failureMessage;
      errorMessage.hidden = false;
      errorMessage.focus();
    } finally {
      window.clearTimeout(timeout);
      setBusy(false);
    }
  });

  for (const input of [listing, email, website]) {
    input.addEventListener("input", () => {
      listing.setCustomValidity("");
      updateCount();
      resetReview(review ? "Details changed. Run the check again." : "");
    });
  }

  document.querySelectorAll("[data-example]").forEach((button) => {
    button.addEventListener("click", () => {
      const example = examples[button.dataset.example];
      listing.value = example.listing_text;
      email.value = example.recruiter_email;
      website.value = example.company_url;
      listing.setCustomValidity("");
      updateCount();
      resetReview("Synthetic example loaded. Choose ‘Check this listing’ when you’re ready.");
      listing.focus();
    });
  });

  document.querySelector("#clear-button").addEventListener("click", () => {
    form.reset();
    listing.setCustomValidity("");
    updateCount();
    resetReview("Listing and notes cleared.");
    listing.focus();
  });

  aiConsent.addEventListener("change", updateAIButton);
  aiButton.addEventListener("click", requestAI);
  checkboxes.forEach((checkbox) => checkbox.addEventListener("change", updateChecklist));
  for (const [kind, button] of Object.entries(domainButtons)) {
    button.addEventListener("click", () => lookupDomain(kind));
  }

  downloadButton.addEventListener("click", () => {
    if (!review) return;
    const { payload, analysis, checkedAt } = review;
    const lines = [
      "OfferShield review notes",
      "Checked: " + checkedAt.toISOString(),
      "",
      "SCOPE",
      "Rule matches need context; no matches does not mean an offer is safe.",
      "Public domain facts are requested separately; their status is recorded below.",
      review.aiAdvice ?
        "Not checked: employer identity. AI questions are unverified; no individual mailbox is verified." :
        "Not checked: employer identity or AI reasoning. No individual mailbox is verified.",
      "",
      "SUBMITTED DETAILS",
      "Recruiter email: " + (payload.recruiter_email || "Not supplied"),
      "Company website: " + (payload.company_url || "Not supplied"),
      "",
      "LISTING",
      payload.listing_text,
      "",
      "RULE FINDINGS: " + analysis.flag_count,
    ];
    for (const flag of analysis.flags) {
      lines.push(
        "",
        flagTitles[flag.code] || flag.code,
        "Rule priority: " + flag.severity,
        "Evidence: " + flag.evidence,
        flag.explanation,
      );
    }
    if (analysis.flag_count === 0) lines.push("No rules matched.");
    lines.push("", analysis.disclaimer, "", "OPTIONAL AI QUESTIONS");
    if (!review.aiAdvice) {
      lines.push("Not requested or no valid response.");
    } else {
      for (const item of review.aiAdvice.findings) {
        lines.push(
          "", "Quoted listing text: " + item.quote,
          "AI suggestion (unverified): " + item.reason,
          "Question to check: " + item.question,
        );
      }
      if (!review.aiAdvice.findings.length) {
        lines.push("AI returned no questions. This does not imply the offer is safe.");
      }
      lines.push(review.aiAdvice.disclaimer);
    }
    lines.push("", "EXTERNAL DOMAIN CHECKS");
    for (const kind of ["company", "email"]) {
      lines.push("", kind === "company" ? "Company website domain" : "Recruiter email domain");
      const facts = review.domainChecks[kind];
      if (!facts) {
        lines.push(review.domainErrors[kind] ? "No result: " + review.domainErrors[kind] : "Not requested.");
        continue;
      }
      lines.push(
        "Exact hostname: " + facts.domain,
        "Registrable parent domain: " + facts.registration_domain,
        "Checked: " + facts.checked_at,
        "From cache: " + (facts.cache_hit ? "yes (original observation time retained)" : "no"),
        "Registration status: " + facts.rdap.status,
        "Registry source: " + (facts.rdap.source || "Not supplied"),
      );
      if (facts.rdap.registered_at !== null) lines.push("Registered: " + facts.rdap.registered_at);
      if (facts.rdap.age_days !== null) lines.push("Parent domain age at check: " + facts.rdap.age_days + " days");
      if (facts.rdap.reason) lines.push("Registration reason: " + facts.rdap.reason + " — " + reasonText(facts.rdap.reason));
      lines.push("MX status for exact hostname: " + facts.mx.status, "MX source: server DNS resolver");
      for (const record of facts.mx.records) lines.push("MX priority " + record.priority + ": " + record.host);
      if (facts.mx.null_mx !== null) lines.push("Explicit null MX: " + (facts.mx.null_mx ? "yes" : "no"));
      if (facts.mx.reason) lines.push("MX reason: " + facts.mx.reason + " — " + reasonText(facts.mx.reason));
    }
    lines.push("", "Domain facts do not verify an employer, sender or particular mailbox.", "", "PERSONAL CHECKLIST");
    checkboxes.forEach((checkbox) => {
      lines.push((checkbox.checked ? "[x] " : "[ ] ") + checkbox.value);
    });
    lines.push("", "Checklist marks are personal notes, not independent verification.");

    const blob = new Blob([lines.join("\n") + "\n"], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "offershield-review-" + checkedAt.toISOString().slice(0, 10) + ".txt";
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    status.textContent = "Your review notes are ready to download.";
  });

  updateCount();
  resetReview();
  fields.disabled = false;
  loadAIAvailability();
})();
