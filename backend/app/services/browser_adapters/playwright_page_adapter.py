"""Playwright adapter for an already-open, user-managed browser page.

This module accepts a page object and never launches a browser, persists a login,
or stores credentials. The host application must inject a user-controlled page
and explicitly register this adapter for an allowlisted origin.
"""

import re
from urllib.parse import urlsplit


def _origin(url):
    parsed = urlsplit(url)
    return parsed.scheme.casefold(), (parsed.hostname or "").casefold(), parsed.port


class PlaywrightPageAdapter:
    name = "playwright_page"
    kind = "browser"

    def __init__(self, page):
        self.page = page

    def _blocked_reason(self):
        text = self.page.locator("body").inner_text(timeout=3000).casefold()
        if re.search(r"captcha|verify you are human|robot check", text):
            return "captcha_detected"
        if re.search(r"access denied|automated requests|unusual activity", text):
            return "access_restricted"
        if re.search(r"sign in to continue|log in to continue|session expired", text):
            return "session_expired"
        return None

    def inspect_form(self, application_url):
        self.page.goto(application_url, wait_until="domcontentloaded", timeout=20000)
        if _origin(self.page.url) != _origin(application_url):
            return {"fields": [], "blocked_reason": "redirect_to_unconfigured_origin"}
        blocked = self._blocked_reason()
        if blocked:
            return {"fields": [], "blocked_reason": blocked}
        fields = self.page.locator("input, textarea, select").evaluate_all("""elements => elements.map((element, index) => {
          const label = element.labels && element.labels.length
            ? Array.from(element.labels).map(item => item.innerText).join(' ')
            : (element.getAttribute('aria-label') || element.getAttribute('placeholder') || '');
          return {
            field_id: element.id || element.name || `field-${index}`,
            label: label.trim(),
            field_type: element.type || element.tagName.toLowerCase(),
            required: Boolean(element.required),
            legal_declaration: /agree|certify|declare|consent|authorize|acknowledge|terms and conditions|privacy policy|accurate and complete/i.test(label)
          };
        })""")
        return {"fields": [item for item in fields if item["label"]]}

    def fill_form(self, application_url, mappings):
        if not str(self.page.url).startswith(application_url):
            self.page.goto(application_url, wait_until="domcontentloaded", timeout=20000)
        if _origin(self.page.url) != _origin(application_url):
            return {"blocked_reason": "redirect_to_unconfigured_origin", "access_restricted": True}
        blocked = self._blocked_reason()
        if blocked:
            return {"blocked_reason": blocked, "session_expired": blocked == "session_expired",
                    "captcha_detected": blocked == "captcha_detected",
                    "access_restricted": blocked == "access_restricted"}
        filled = []
        missing = []
        for mapping in mappings:
            if mapping.get("legal_declaration") or mapping.get("value") is None:
                if mapping.get("required"):
                    missing.append(mapping["field_id"])
                continue
            selector = f"#{mapping['field_id']}"
            locator = self.page.locator(selector)
            if locator.count() == 0:
                locator = self.page.locator(f"[name='{mapping['field_id']}']")
            if locator.count() == 0:
                missing.append(mapping["field_id"])
                continue
            field_type = locator.first.get_attribute("type") or "text"
            if field_type in {"checkbox", "radio"}:
                # Declarations and consent checkboxes are never auto-agreed to.
                locator.first.set_checked(bool(mapping["value"]))
            else:
                locator.first.fill(str(mapping["value"]))
            filled.append(mapping["field_id"])
        return {"filled_fields": filled, "required_fields_missing": missing}

    def submit(self, application_url, *, approved, application_payload):
        if not approved:
            raise PermissionError("Explicit approval is required before portal submission.")
        blocked = self._blocked_reason()
        if blocked or _origin(self.page.url) != _origin(application_url):
            return {"blocked_reason": blocked or "redirect_to_unconfigured_origin"}
        submit = self.page.get_by_role("button", name=re.compile(r"submit application|submit", re.I))
        if submit.count() != 1:
            return {"evidence": {}}
        submit.click(timeout=10000)
        if _origin(self.page.url) != _origin(application_url):
            return {"blocked_reason": "redirect_to_unconfigured_origin"}
        try:
            self.page.get_by_text(re.compile(r"application (?:was )?submitted|thank you for applying|application received", re.I)).wait_for(timeout=8000)
        except Exception:
            return {"evidence": {}}
        confirmation = self.page.get_by_text(
            re.compile(r"application (?:was )?submitted|thank you for applying|application received", re.I)
        ).first.inner_text()
        return {"evidence": {"confirmation_text": confirmation[:1000], "evidence_type": "portal_confirmation"}}

