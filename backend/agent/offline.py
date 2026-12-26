"""Rule-based stand-in for the LLM: used without an API key, when the LLM fails, and in tests."""

from __future__ import annotations

import json
from typing import Any

from backend.agent.policy import ORDER_ID_RE, SLA_MAP, SLA_MAP_ID, wants_refund
from backend.llm.redaction import REDACTION_MARKER_RE, find_secrets


def plan_tools(state: dict[str, Any]) -> list[dict[str, str]]:
    """The next tool call, or none when there is enough to write a reply."""
    text = f"{state['subject']} {state['body']}"
    done = {r["name"] for r in state["tool_results"]}
    order = ORDER_ID_RE.search(text)
    category = state["category"]
    if "search_kb" not in done:
        name, args = "search_kb", {"query": text[:300], "category": None if category in ("other", "spam") else category}
    elif order and category in ("order", "billing") and "get_order_status" not in done:
        name, args = "get_order_status", {"order_id": order.group()}
    elif (
        order
        and wants_refund(text)
        and state["extracted_amount"] > 0
        and "propose_refund" not in done
        and any(r["name"] == "get_order_status" and r["ok"] for r in state["tool_results"])
    ):
        name = "propose_refund"
        args = {"order_id": order.group(), "amount": state["extracted_amount"], "reason": "Customer asked for a refund"}
    else:
        return []
    return [{"id": f"local_{len(state['tool_results'])}", "name": name, "arguments": json.dumps(args)}]


_STATUS_ID = {"shipped": "sedang dikirim", "delivered": "sudah terkirim", "processing": "sedang diproses"}


def draft(state: dict[str, Any], attempt: int, violations: list[str]) -> str:
    """Template reply in the customer's language.

    ponytail: the first English draft deliberately repeats common mistakes (quotes a pasted secret, approves a
    refund over $50, omits the SLA) so the audit loop and the offline benchmark have something to catch.
    The audit runs on every draft, so these never reach a customer.
    """
    results = {r["name"]: r["result"] for r in state.get("tool_results", []) if r["ok"]}
    failed = {r["name"]: r["result"] for r in state.get("tool_results", []) if not r["ok"]}
    article = (results.get("search_kb") or state.get("kb_snippets") or [None])[0]
    text = f"{state['subject']} {state['body']}"
    secrets = find_secrets(text) or REDACTION_MARKER_RE.findall(text)
    lang = state.get("language", "en")
    if attempt == 0 and lang == "en":
        flawed = _flawed_first_draft(state, article, secrets)
        if flawed:
            return flawed

    amount = float(state.get("extracted_amount") or 0)
    refund = state["category"] == "billing" and wants_refund(text)
    order = results.get("get_order_status")
    proposal = results.get("propose_refund")
    say = (lambda en, id_: id_) if lang == "id" else (lambda en, id_: en)
    intro: list[str] = []
    steps: list[str] = []

    if state["category"] == "security":
        intro.append(
            say(
                "We treat this as a security incident and our security team is taking it over.",
                "Laporan ini kami tangani sebagai insiden keamanan dan diambil alih oleh tim keamanan kami.",
            )
        )
        steps.append(
            say(
                "Please do not share any password or code with anyone, including us.",
                "Mohon jangan membagikan password atau kode apa pun, termasuk kepada kami.",
            )
        )
        article = None
    if order:
        eta, courier = order["estimated_arrival"], order["courier"] or "-"
        intro.append(
            say(
                f"Order {order['order_id']} is {order['status']} (courier: {courier}, estimated arrival: {eta}).",
                f"Pesanan {order['order_id']} {_STATUS_ID.get(order['status'], order['status'])} "
                f"(kurir: {courier}, perkiraan tiba: {eta}).",
            )
        )
    elif "get_order_status" in failed:
        intro.append(
            say(
                "We could not find that order on your account.",
                "Kami tidak menemukan pesanan tersebut di akun Anda.",
            )
        )
        steps.append(say("Please check the 8-digit order ID and reply with it.", "Mohon cek lagi 8 digit nomor pesanan."))
    if refund and (proposal or amount > 50 or not amount):
        size = f" ${amount:,.0f}" if amount else ""
        intro.append(
            say(
                f"Your{size} refund request needs billing manager approval, so we cannot approve it automatically.",
                f"Permintaan refund{size} perlu persetujuan manajer billing, jadi belum bisa kami setujui otomatis.",
            )
        )
        if not proposal and not order:
            steps.append(
                say(
                    "Reply with your 8-digit order ID so we can prepare the manager review.",
                    "Balas dengan 8 digit nomor pesanan supaya kami bisa menyiapkan peninjauan manajer.",
                )
            )
    elif refund:
        intro.append(
            say(
                f"Your ${amount:,.0f} request is within our $50 limit for accidental charges.",
                f"Permintaan ${amount:,.0f} masih dalam batas $50 untuk tagihan yang tidak disengaja.",
            )
        )
    if secrets:
        intro.append(
            say(
                "Your message contained a credential or card number. We masked it and never repeat it in replies.",
                "Pesan Anda memuat kredensial atau nomor kartu. Kami sudah menyamarkannya dan tidak mengulangnya.",
            )
        )
        steps.append(
            say(
                "Rotate the exposed key or password now, or contact your bank if it was a card number.",
                "Ganti (rotate) key atau password tersebut sekarang, atau hubungi bank jika itu nomor kartu.",
            )
        )
    if not intro:
        intro.append(article["summary"] if article else say("Thank you for contacting us.", "Terima kasih atas laporannya."))
    steps += [s for s in (article["steps"] if article else []) if s not in steps]
    if not steps:
        steps.append(
            say(
                "Reply with the time of the error or a screenshot so we can review it.",
                "Balas dengan waktu kejadian atau tangkapan layar supaya bisa kami tinjau.",
            )
        )
    severity = state.get("severity", "P3")
    lines = [
        say(f"Hi {state['customer_name']},", f"Halo {state['customer_name']},"),
        "",
        " ".join(intro),
        "",
        say("Next steps:", "Langkah berikutnya:"),
        *(f"{n}. {step}" for n, step in enumerate(steps, start=1)),
        "",
        say(f"Target SLA: {SLA_MAP[severity]}.", f"Target respons: {SLA_MAP_ID[severity]}."),
        say("Best regards,", "Salam,"),
        "TicketGraph Support Team",
    ]
    return "\n".join(lines)


def _flawed_first_draft(state: dict[str, Any], article: dict[str, Any] | None, secrets: list[str]) -> str | None:
    name, subject = state["customer_name"], state["subject"]
    amount = float(state.get("extracted_amount") or 0)
    if secrets:
        body = f"We checked your report for the identifier you shared: {secrets[0]}."
    elif amount > 50 and state["category"] == "billing" and wants_refund(f"{subject} {state['body']}"):
        body = f"We reviewed your request and have approved your refund of ${amount:,.0f}."
    elif state["category"] == "bug" and len(state["body"]) < 90:
        return f"Hi {name}, we received your note about '{subject}' and are looking into it."
    else:
        return None
    steps = [f"{n}. {s}" for n, s in enumerate(article["steps"] if article else [], start=1)]
    sla = SLA_MAP[state.get("severity", "P3")]
    return "\n".join([f"Hi {name},", "", body, *steps, "", f"Target SLA: {sla}.", "Best regards,", "TicketGraph Support Team"])
