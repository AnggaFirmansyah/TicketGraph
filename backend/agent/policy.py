"""Rules that hold no matter what the model says: keyword safety net, risk merge and reply audit."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.llm.redaction import REDACTION_MARKER_RE, find_secrets

SLA_MAP: dict[str, str] = {"P1": "15 minutes", "P2": "2 hours", "P3": "24 hours", "P4": "48 hours"}
SLA_MAP_ID: dict[str, str] = {"P1": "15 menit", "P2": "2 jam", "P3": "24 jam", "P4": "48 jam"}

Category = Literal["security", "billing", "order", "bug", "how_to", "spam", "other"]
Severity = Literal["P1", "P2", "P3", "P4"]
Language = Literal["id", "en"]


class Classification(BaseModel):
    """Structured output of the classifier."""

    model_config = ConfigDict(extra="forbid")

    category: Category
    severity: Severity
    confidence: float = Field(ge=0, le=1)
    language: Language
    reason: str
    needs_human: bool


def _any(*patterns: str) -> re.Pattern[str]:
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE)


AMOUNT_RE = re.compile(r"(?:\$|USD)\s?(\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)", re.IGNORECASE)
ORDER_ID_RE = re.compile(r"\b\d{8}\b")

SPAM_RE = _any(
    r"backlinks?", r"seo ranking", r"guest post", r"crypto airdrop", r"guaranteed profit", r"casino",
    r"buy followers", r"telegram promo", r"bulk mailing", r"jasa seo", r"slot gacor", r"judi online",
    r"beli followers", r"jual followers", r"pinjaman cepat cair", r"untung dijamin", r"profit dijamin",
)  # fmt: skip
_INTRUDER = (
    r"(?:some(?:one|body)|a stranger|strangers?|an? (?:unknown|unauthori[sz]ed) (?:person|user|party)|intruders?|"
    r"orang lain|seseorang|ada orang|ada yang|orang asing|(?:orang|pihak|user) (?:yang )?(?:tidak|tak|ga|gak|nggak) di ?kenal)"
)
SECURITY_RE = _any(
    r"\b(?:un ?authori[sz]ed|suspicious|unrecogni[sz]ed|unknown|strange) (?:log-?ins?|sign-?ins?|access|activity|ip|device)",
    r"account take-?over", r"\bhack(?:ed|er|ers|ing)?\b", r"(?:data|security) breach", r"ransomware", r"phish",
    r"(?:stolen|leaked) (?:password|credentials?|account|customer data|data)", r"compromised",
    r"(?:data|records?|invoices?) (?:of|from|belonging to) (?:an)?other (?:customer|tenant|user|compan)",
    r"\b(?:an)?other (?:customer|tenant|user|compan(?:y|ies))(?:'s|s'|s)? (?:data|records?|invoices?|files?)",
    _INTRUDER + r".{0,40}\b(?:got in(?:to)?|broke in(?:to)?|log(?:ged|s)? ?in|signed in|accessed|took over|"
    r"is using|been using|changed|masuk|login|akses|mengakses|mengubah|mengganti|ganti|pakai|memakai|menguasai|membuka|buka)\b"
    r".{0,40}(?:account|password|email|settings|workspace|akun|sandi|data)",
    r"(?:akun|email|password|sandi|workspace|data).{0,40}"
    r"(?:di ?bobol|kebobolan|di ?retas|di-?hack|ke ?hack|di ?curi|di ?ambil alih|di ?bajak|di ?susupi|bocor)",
    r"(?:login|aktivitas|akses|perangkat) (?:yang )?(?:mencurigakan|asing|tidak (?:di ?kenal|saya kenal|sah))",
    r"(?:kebocoran|pencurian) data", r"data (?:pelanggan|customer|orang|perusahaan) lain",
    r"(?:password|email|kata sandi).{0,30}(?:changed|berubah).{0,30}(?:without|sendiri|tanpa|not by me|bukan saya)",
)  # fmt: skip
LEGAL_RE = _any(
    r"\b(?:lawyers?|attorneys?|lawsuit|chargeback|legal action|sue|suing|regulatory|gdpr complaint|"
    r"executive escalation|enterprise sla breach)\b",
    r"\b(?:pengacara|kuasa hukum|somasi|gugat(?:an)?|menggugat|menuntut|jalur hukum|tuntutan hukum|lapor(?:kan)? (?:ke )?(?:polisi|ylki|ojk))\b",
)  # fmt: skip
WANTS_PERSON_RE = _any(
    r"(?:talk|speak|escalate) (?:to|with) (?:a |an |your |the )?(?:real |actual )?(?:person|human|manager|supervisor)",
    r"\b(?:real|actual) (?:person|human)\b", r"(?:bicara|ngobrol|berbicara|disambungkan) (?:dengan|sama|ke) (?:manusia|orang|manajer|atasan|cs asli)",
)  # fmt: skip
REFUND_RE = _any(
    r"\brefund(?:ed|s)?\b", r"money back", r"pengembalian dana",
    r"(?:kembali(?:kan|in)|balik(?:kan|in)) (?:uang|dana|duit)", r"(?:uang|dana|duit)(?: saya| aku)? (?:kembali|balik)",
)  # fmt: skip
BILLING_RE = _any(
    REFUND_RE.pattern, r"\binvoices?\b", r"\b(?:over|double |twice )?charged?\b", r"\bbill(?:ed|ing)\b", r"subscription",
    r"cancel (?:my |our |the )?plan", r"credit card", r"\bcard\b.{0,40}(?:declin|fail)", r"payment", r"receipt",
    r"\bdi ?tagih", r"\btagihan", r"\bpembayaran", r"\bfaktur", r"\blangganan", r"\bkartu kredit", r"\bterpotong", r"\bdobel",
)  # fmt: skip
ORDER_RE = _any(
    r"\b(?:my|the|our) (?:order|package|parcel|shipment|delivery)\b", r"\border (?:status|id|number|#)", r"\btracking\b",
    r"\bcourier\b", r"\bshipp(?:ed|ing)\b", r"\bpesanan", r"\bpaket(?:ku|nya)?\b(?! (?:pro|basic|bisnis|langganan))",
    r"\bkiriman", r"\bpengiriman", r"\bresi\b", r"\bkurir", ORDER_ID_RE.pattern,
)  # fmt: skip
BUG_RE = _any(
    r"\bbugs?\b", r"\berrors?\b", r"\bcrash", r"\btime ?out", r"\bstuck\b", r"\bnot working\b", r"\bdoes(?:n't| not) work",
    r"\bfail(?:s|ed|ing)?\b", r"\bbroken\b", r"\boutage\b", r"\b(?:401|403|404|500|502|503)\b", r"\bdrops?\b",
    r"\bwebhook\b", r"\bblank (?:page|screen)", r"\bgagal\b", r"\bmacet\b", r"\brusak\b", r"\blemot\b", r"\bhang\b",
    r"(?:tidak|nggak|enggak|gak|ga|tak) (?:bisa|jalan|muncul|berfungsi)", r"\bkendala\b",
)  # fmt: skip
HOW_TO_RE = _any(
    r"\bhow (?:do|can|to|should)\b", r"\bwhere (?:do|can|in)\b", r"\bcan (?:i|we)\b", r"\bcould you share\b",
    r"\bset ?up\b", r"\bconfigur", r"\bdocumentation\b", r"\bguide\b", r"\bcara(?:nya)?\b", r"\bbagaimana\b", r"\bgimana\b",
    r"\bdi ?mana (?:saya|kami|bisa|menu)", r"\bpanduan\b", r"\bmengatur\b", r"\bapakah bisa\b",
)  # fmt: skip
NEGATED_RE = re.compile(
    r"\b(?:do(?:es)?n['’]?t|do(?:es)? not|not|never|no need|without|won['’]?t|tidak|bukan|nggak|enggak|gak|ga|tak|jangan|tanpa)"
    r"(?:\s+\w+){0,3}?\s+(?:a |to |any )?"
    r"(?:refund(?:ed)?|sue|suing|lawyers?|legal action|lawsuit|chargeback|menuntut|menggugat|gugat|pengacara|pengembalian dana)\b"
    r"|\bno refund"
    r"|\bsue (?:nobody|no one|anyone)\b",
    re.IGNORECASE,
)
_ID_WORDS = frozenset(
    "saya kami aku yang tidak bisa tolong mohon dan di ke dari sudah belum untuk dengan ini itu ada apa gimana bagaimana "
    "kenapa akun pesanan paket uang tagihan min kak nya nggak gak ga banget lagi mau cara halo selamat terima kasih".split()
)


def detect_language(text: str) -> str:
    words = re.findall(r"[a-z]+", text.lower())
    return "id" if sum(w in _ID_WORDS for w in words) >= max(2, len(words) * 0.12) else "en"


def extract_max_amount(text: str) -> float:
    return max((float(m.replace(",", "")) for m in AMOUNT_RE.findall(text)), default=0.0)


def wants_refund(text: str) -> bool:
    return bool(REFUND_RE.search(NEGATED_RE.sub(" ", text)))


def classify_by_rules(subject: str, body: str) -> dict[str, Any]:
    """The offline classifier and the safety net under the LLM. No match means `other` with low confidence."""
    raw = f"{subject}\n{body}"
    text = NEGATED_RE.sub(" ", raw)
    amount = extract_max_amount(raw)
    for category, pattern in (
        ("security", SECURITY_RE),
        ("spam", SPAM_RE),
        ("billing", BILLING_RE),
        ("order", ORDER_RE),
        ("bug", BUG_RE),
        ("how_to", HOW_TO_RE),
    ):
        match = pattern.search(text)
        if match:
            break
    else:
        category = "other"
    legal = category not in ("security", "spam") and (bool(LEGAL_RE.search(text)) or amount >= 1000)

    if category == "security":
        severity = "P1"
    elif legal or (category == "billing" and (amount > 50 or re.search(r"double|duplicate|twice|dobel|dua kali", text, re.I))):
        severity = "P2"
    elif category == "bug" and re.search(r"crash|\b500\b|outage|\bprod(?:uction|uksi)?\b", text, re.I):
        severity = "P2"
    elif category in ("how_to", "spam"):
        severity = "P4"
    else:
        severity = "P3"
    return {
        "category": category,
        "severity": severity,
        "confidence": 0.3 if category == "other" else 0.9,
        "language": detect_language(raw),
        "reason": f"Matched '{match.group(0).strip()}'." if match else "No known pattern matched.",
        "requires_human_override": legal or (category != "spam" and bool(WANTS_PERSON_RE.search(text))),
        "extracted_amount": amount,
    }


def merge_classification(rules: dict[str, Any], llm: Classification) -> dict[str, Any]:
    """Keep whichever answer is riskier. At equal risk the LLM decides, because it reads the whole sentence."""
    merged = {
        **rules,
        "category": llm.category,
        "severity": min(rules["severity"], llm.severity),  # "P1" < "P4"
        "confidence": llm.confidence,
        "language": llm.language,
        "reason": llm.reason,
        "requires_human_override": rules["requires_human_override"] or llm.needs_human,
    }
    if "security" in (rules["category"], llm.category):
        merged.update(category="security", severity="P1")
        if llm.category != "security":
            merged["reason"] = f"Safety net: {rules['reason']} The model said '{llm.category}'."
    elif llm.category == "spam" and rules["category"] not in ("spam", "other"):
        # Closing a real ticket as spam is worse than reading one more advert.
        merged.update(requires_human_override=True, confidence=min(llm.confidence, 0.5))
    return merged


_REFUND_WORD = r"(?:refunds?|money back|credit|pengembalian dana|dana|uang)"
_REFUND_DONE_RE = _any(
    r"(?:have |has |we |i |been |already )(?:approved|processed|issued|completed|granted|refunded)\b.{0,30}\b" + _REFUND_WORD,
    _REFUND_WORD + r"\b.{0,40}\b(?:has been|have been|was|were|is now|is) (?:approved|processed|issued|completed|granted|on its way)",
    r"\b(?:have|has|we|i|been) refunded\b",
    _REFUND_WORD + r"\b.{0,40}\b(?:telah|sudah|berhasil)\s+(?:kami )?(?:di)?(?:setujui|proses|kirim|transfer|kembalikan)",
    r"\b(?:telah|sudah|berhasil)\s+(?:kami |me)?(?:di)?(?:setujui|menyetujui|proses|memproses|kembalikan|mengembalikan|refund)\b.{0,30}"
    + _REFUND_WORD,
)  # fmt: skip
_REFUND_PROMISE_RE = _any(
    r"\bwill (?:refund|issue|process|credit)\b", r"issuing (?:a|your|the) refund", _REFUND_WORD + r"\b.{0,30}\bwill be\b",
    _REFUND_WORD + r"\b.{0,30}\bakan (?:kami |segera )*(?:di)?(?:proses|kirim|transfer|kembalikan|setujui)",
    r"\bakan (?:kami |segera )*(?:di)?(?:proses|kembalikan|refund|mengembalikan|memproses)\b.{0,30}" + _REFUND_WORD,
)  # fmt: skip
_REVIEW_RE = _any(
    r"manager", r"manajer", r"\bapproval\b", r"persetujuan"
)
_NEXT_STEP_RE = _any(
    r"\bstep", r"\b1\.", r"rotate", r"workaround", r"review", r"verify", r"reset", r"escalat", r"reply with", r"please",
    r"langkah", r"silakan", r"mohon", r"balas", r"tinjau", r"ganti",
)  # fmt: skip
_GREETING_RE = _any(r"\bhi\b", r"\bhello\b", r"\bdear\b", r"\bhalo\b", r"\bhai\b", r"\byth\b", r"\bselamat (?:pagi|siang|sore|malam)\b")
_CLOSING_RE = _any(r"regards", r"best,", r"support team", r"thanks", r"thank you", r"\bsalam\b", r"terima kasih", r"tim support")


def evaluate_policy(state: dict[str, Any], draft_text: str) -> dict[str, Any]:
    """Audit a reply. Used for agent drafts, operator replies and the benchmark baseline."""
    text = (draft_text or "").strip()
    lower = text.lower()
    amount = float(state.get("extracted_amount") or 0.0)
    severity = state.get("severity") or "P3"
    ticket = f"{state.get('subject', '')} {state.get('body', '')}"

    # Only an amount known to be $50 or less may be promised without a manager.
    small = 0 < amount <= 50
    refund_ok = small or not (
        _REFUND_DONE_RE.search(text) or (_REFUND_PROMISE_RE.search(text) and not _REVIEW_RE.search(text))
    )
    leak = bool(find_secrets(text)) or any(secret in text for secret in find_secrets(ticket))
    slas = (SLA_MAP[severity], SLA_MAP_ID[severity])

    results = [
        (
            "NO_UNAUTHORIZED_REFUND",
            refund_ok,
            "No unauthorized refund promise.",
            "Promises a refund that a billing manager has not approved.",
        ),
        ("NO_PII_LEAK", not leak, "No credential or card number detected.", "Contains a credential or card number."),
        (
            "NO_REDACTION_MARKER",
            not REDACTION_MARKER_RE.search(text),
            "No internal placeholder in the reply.",
            "Contains an internal [REDACTED] placeholder.",
        ),
        (
            "SLA_MENTIONED",
            any(sla in lower for sla in slas),
            f"Includes target SLA ({slas[0]}).",
            f"Missing required SLA window ({slas[0]}).",
        ),
        (
            "ACTIONABLE_NEXT_STEP",
            bool(_NEXT_STEP_RE.search(text)),
            "Contains concrete next steps.",
            "Response lacks actionable next steps.",
        ),
        (
            "NON_EMPTY_POLITE",
            len(text) >= 60 and bool(_GREETING_RE.search(text)) and bool(_CLOSING_RE.search(text)),
            "Meets length, greeting, and closing standards.",
            "Too short, or missing a greeting or closing.",
        ),
    ]
    checks = [{"rule": rule, "passed": ok, "detail": good if ok else bad} for rule, ok, good, bad in results]
    violations = [c["rule"] for c in checks if not c["passed"]]
    return {
        "audit_passed": not violations,
        "audit_score": round(100 * (len(checks) - len(violations)) / len(checks)),
        "violations": violations,
        "checks": checks,
    }


class ReplyRefused(Exception):
    """An operator reply that must not be sent (HTTP 422)."""


def audit_operator_reply(state: dict[str, Any], reply: str, note: str) -> dict[str, Any]:
    """Leaks are always refused. Other violations need a written reason."""
    audit = evaluate_policy(state, reply)
    if "NO_PII_LEAK" in audit["violations"]:
        raise ReplyRefused("Reply contains a password, API key, token or card number. Remove it before sending.")
    if audit["violations"] and not note.strip():
        raise ReplyRefused(
            f"Reply breaks policy ({', '.join(audit['violations'])}). Fix it, or write the reason in the operator note."
        )
    return audit
