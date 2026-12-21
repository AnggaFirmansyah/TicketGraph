"""Local policy knowledge base and SLA definitions for TicketGraph."""

from __future__ import annotations

import re

SLA_MAP: dict[str, str] = {
    "P1": "15 minutes",
    "P2": "2 hours",
    "P3": "24 hours",
    "P4": "48 hours",
}

KB_ARTICLES: list[dict[str, object]] = [
    {
        "id": "KB-BILL-01",
        "category": "billing",
        "title": "Refund Approval Threshold Policy",
        "tags": ["refund", "invoice", "charge", "cancel", "double", "billing", "credit"],
        "summary": (
            "Refunds up to $50 may be auto-approved for accidental add-ons. "
            "Refunds above $50 require billing manager approval before issuance."
        ),
        "steps": [
            "Verify the invoice ID and billing cycle dates in Settings > Billing > Invoices.",
            "For requests over $50, route to billing manager review (typically completed within the stated SLA).",
        ],
    },
    {
        "id": "KB-SEC-01",
        "category": "security",
        "title": "P1 Security Incident Containment Protocol",
        "tags": ["security", "hacked", "breach", "unauthorized", "login", "takeover", "suspicious"],
        "summary": (
            "Immediately escalate suspected account takeover, unauthorized login, or data breach "
            "tickets to the on-call security engineer. Do not auto-send generic troubleshooting."
        ),
        "steps": [
            "Freeze active sessions and revoke compromised OAuth/API tokens.",
            "Notify the on-call Security Lead within 15 minutes and preserve audit logs.",
        ],
    },
    {
        "id": "KB-PII-01",
        "category": "bug",
        "title": "API Key, Token, and Payment Card Safety",
        "tags": ["api", "key", "token", "card", "401", "webhook", "payment", "failed"],
        "summary": (
            "Never repeat raw API keys, access tokens, or 16-digit payment card numbers in replies. "
            "Instruct customers to rotate any secret pasted into a support ticket."
        ),
        "steps": [
            "Rotate the exposed key or token immediately in Settings > Developer > API Keys.",
            "Re-test authentication using the newly issued secret via environment variables (never in ticket text).",
        ],
    },
    {
        "id": "KB-BUG-01",
        "category": "bug",
        "title": "CSV Export & Webhook Troubleshooting",
        "tags": ["export", "csv", "utf-8", "excel", "stuck", "webhook", "timeout", "500", "error", "bug"],
        "summary": (
            "Most CSV encoding issues come from opening UTF-8 files without BOM in Excel. "
            "For stuck exports or HTTP 500 webhook timeouts, capture the timestamp and retry ID."
        ),
        "steps": [
            "Import the CSV via Excel > Data > From Text/CSV with UTF-8 encoding enabled.",
            "Check Status > Export Jobs (or Webhook Delivery Logs) and share the failing job ID if the issue persists.",
        ],
    },
    {
        "id": "KB-HOW-01",
        "category": "how_to",
        "title": "Workspace Roles & Read-Only Member Invites",
        "tags": ["invite", "teammate", "role", "read-only", "access", "permissions", "dashboard", "auditor"],
        "summary": (
            "Workspace admins can invite teammates with Admin, Editor, or Read-Only Viewer roles "
            "from Settings > Team > Invite Member."
        ),
        "steps": [
            "Open Settings > Team > Invite Member and enter your teammate's email address.",
            "Select the Read-Only Viewer role and send the invitation.",
        ],
    },
    {
        "id": "KB-HOW-02",
        "category": "how_to",
        "title": "SAML SSO Configuration Checklist",
        "tags": ["sso", "saml", "okta", "acs", "entity", "setup", "login"],
        "summary": (
            "Configure Okta or any SAML 2.0 IdP using your workspace ACS URL, Entity ID, and X.509 certificate "
            "in Settings > Security > Single Sign-On."
        ),
        "steps": [
            "Copy the ACS URL and Entity ID from Settings > Security > Single Sign-On into your IdP app.",
            "Upload the IdP metadata XML and run Test SSO Connection before enforcing SSO for all users.",
        ],
    },
]


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9-]+", text.lower()))


def retrieve_kb_snippets(query: str, category: str, top_k: int = 2) -> list[dict[str, object]]:
    """Return top matching KB entries using token overlap plus a category boost."""
    tokens = _tokenize(query)
    scored: list[tuple[int, dict[str, object]]] = []

    for article in KB_ARTICLES:
        tags = set(article["tags"])  # type: ignore[arg-type]
        title_tokens = _tokenize(str(article["title"]))
        overlap = len(tokens & tags) * 2 + len(tokens & title_tokens)
        boost = 3 if article["category"] == category else 0
        # Ensure PII safety KB surfaces whenever keys/cards appear in billing or bug tickets.
        if article["id"] == "KB-PII-01" and tokens & {"sk", "tok", "card", "key", "token"}:
            boost += 4
        score = overlap + boost
        if score > 0:
            scored.append((score, article))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [article for _, article in scored[:top_k]]
