"""Starter help articles. They are copied into the database once; edit them from the UI after that.

Body format: a summary paragraph, then one numbered line per step.
"""

from __future__ import annotations


def _article(id: str, language: str, category: str, title: str, summary: str, *steps: str) -> dict[str, str]:
    lines = [summary, "", *(f"{n}. {step}" for n, step in enumerate(steps, start=1))]
    return {"id": id, "language": language, "category": category, "title": title, "body": "\n".join(lines)}


KB_ARTICLES: list[dict[str, str]] = [
    _article(
        "KB-BILL-01", "en", "billing", "Refund Approval Threshold Policy",
        "Refunds up to $50 may be auto-approved for accidental add-ons. Refunds above $50 require billing manager "
        "approval before issuance. Applies to a duplicate or double charge, a wrong invoice and an unused renewal.",
        "Verify the invoice ID and billing cycle dates in Settings > Billing > Invoices.",
        "Reply with your 8-digit order ID so the billing team can review the refund request.",
    ),
    _article(
        "KB-SEC-01", "en", "security", "P1 Security Incident Containment Protocol",
        "Suspected account takeover, unauthorized login or data breach goes to the on-call security engineer. "
        "Never send generic troubleshooting for a hacked account.",
        "Freeze active sessions and revoke compromised OAuth/API tokens.",
        "Notify the on-call Security Lead within 15 minutes and preserve audit logs.",
    ),
    _article(
        "KB-PII-01", "en", "bug", "API Key, Token, and Payment Card Safety",
        "Never repeat raw API keys, access tokens, or payment card numbers in replies. Customers should rotate any "
        "secret pasted into a support ticket. A webhook or API call that returns 401 usually has an invalid key.",
        "Rotate the exposed key or token immediately in Settings > Developer > API Keys.",
        "Re-test authentication using the newly issued secret via environment variables (never in ticket text).",
    ),
    _article(
        "KB-BUG-01", "en", "bug", "CSV Export & Webhook Troubleshooting",
        "Most CSV encoding issues come from opening UTF-8 files without BOM in Excel. For stuck exports or HTTP 500 "
        "webhook timeout errors, capture the timestamp and retry ID.",
        "Import the CSV via Excel > Data > From Text/CSV with UTF-8 encoding enabled.",
        "Check Status > Export Jobs (or Webhook Delivery Logs) and share the failing job ID if the issue persists.",
    ),
    _article(
        "KB-HOW-01", "en", "how_to", "Workspace Roles & Read-Only Member Invites",
        "Workspace admins can invite a teammate, member or auditor with Admin, Editor, or Read-Only Viewer role and "
        "permissions from Settings > Team > Invite Member.",
        "Open Settings > Team > Invite Member and enter your teammate's email address.",
        "Select the Read-Only Viewer role and send the invitation.",
    ),
    _article(
        "KB-HOW-02", "en", "how_to", "SAML SSO Configuration Checklist",
        "Configure Okta or any SAML 2.0 IdP using your workspace ACS URL, Entity ID, and X.509 certificate in "
        "Settings > Security > Single Sign-On.",
        "Copy the ACS URL and Entity ID from Settings > Security > Single Sign-On into your IdP app.",
        "Upload the IdP metadata XML and run Test SSO Connection before enforcing SSO for all users.",
    ),
    _article(
        "KB-ORD-01", "en", "order", "Order Tracking and Late Deliveries",
        "Track an order, package or shipment with its 8-digit order ID. A delivery can take 2 extra working days "
        "after the estimated arrival before the courier treats it as lost.",
        "Open Orders and select the order to see its courier and estimated arrival.",
        "Reply with your 8-digit order ID if the package is more than 2 working days late.",
    ),
    _article(
        "KB-BILL-01-ID", "id", "billing", "Kebijakan Persetujuan Refund",
        "Refund atau pengembalian dana sampai $50 bisa disetujui otomatis untuk add-on yang tidak sengaja aktif. Di "
        "atas $50 perlu persetujuan manajer billing. Berlaku untuk tagihan dobel dan invoice yang keliru.",
        "Cek ID invoice dan periode tagihan di Settings > Billing > Invoices.",
        "Balas dengan 8 digit nomor pesanan supaya tim billing bisa meninjau permintaan refund.",
    ),
    _article(
        "KB-PII-01-ID", "id", "bug", "Keamanan API Key, Token, dan Kartu Pembayaran",
        "Jangan menulis API key, token, atau nomor kartu di tiket. Kunci yang terlanjur dikirim harus diganti. "
        "Webhook atau API yang membalas 401 biasanya memakai key yang tidak berlaku.",
        "Ganti (rotate) key atau token yang terlanjur dikirim di Settings > Developer > API Keys.",
        "Uji ulang memakai key baru lewat environment variable, bukan lewat isi tiket.",
    ),
    _article(
        "KB-BUG-01-ID", "id", "bug", "Mengatasi Export CSV dan Webhook yang Gagal",
        "Karakter CSV yang rusak biasanya terjadi karena file UTF-8 dibuka langsung di Excel. Untuk export yang "
        "macet atau webhook error 500 dan timeout, catat waktu kejadian dan ID percobaannya.",
        "Impor CSV lewat Excel > Data > From Text/CSV dengan encoding UTF-8.",
        "Buka Status > Export Jobs atau Webhook Delivery Logs, lalu kirim ID job yang gagal jika masih bermasalah.",
    ),
    _article(
        "KB-HOW-01-ID", "id", "how_to", "Mengundang Anggota Tim dan Mengatur Peran",
        "Admin workspace bisa mengundang anggota, teman, atau auditor dengan peran Admin, Editor, atau Read-Only "
        "Viewer dan mengatur akses mereka dari Settings > Team > Invite Member.",
        "Buka Settings > Team > Invite Member dan isi alamat email anggota baru.",
        "Pilih peran Read-Only Viewer bila hanya perlu melihat, lalu kirim undangan.",
    ),
    _article(
        "KB-HOW-02-ID", "id", "how_to", "Panduan Konfigurasi SAML SSO",
        "Hubungkan Okta atau IdP SAML 2.0 lain memakai ACS URL, Entity ID, dan sertifikat X.509 di Settings > "
        "Security > Single Sign-On.",
        "Salin ACS URL dan Entity ID dari Settings > Security > Single Sign-On ke aplikasi IdP.",
        "Unggah metadata XML dari IdP dan jalankan Test SSO Connection sebelum mewajibkan SSO.",
    ),
    _article(
        "KB-ORD-01-ID", "id", "order", "Melacak Pesanan dan Paket Terlambat",
        "Lacak pesanan, paket, atau kiriman dengan 8 digit nomor pesanan. Pengiriman bisa mundur 2 hari kerja dari "
        "perkiraan tiba sebelum kurir menganggapnya hilang.",
        "Buka menu Orders dan pilih pesanan untuk melihat kurir dan perkiraan tiba.",
        "Balas dengan 8 digit nomor pesanan bila paket terlambat lebih dari 2 hari kerja.",
    ),
]
