import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

export type Lang = 'id' | 'en'

// key: [Indonesian, English]
const TEXT = {
  skip: ['Lompat ke konten utama', 'Skip to main content'],
  inbox: ['Inbox', 'Inbox'],
  knowledge: ['Bantuan', 'Knowledge'],
  knowledge_title: ['Knowledge base', 'Knowledge base'],
  evaluation: ['Evaluasi', 'Evaluation'],
  settings: ['Pengaturan', 'Settings'],
  nav: ['Navigasi utama', 'Primary navigation'],
  logout: ['Keluar', 'Log out'],
  theme_dark: ['Ganti ke mode gelap', 'Switch to dark mode'],
  theme_light: ['Ganti ke mode terang', 'Switch to light mode'],
  switch_lang: ['Switch to English', 'Ganti ke bahasa Indonesia'],
  loading: ['Memuat...', 'Loading...'],
  retry: ['Coba lagi', 'Try again'],
  cancel: ['Batal', 'Cancel'],
  save: ['Simpan', 'Save'],
  saving: ['Menyimpan...', 'Saving...'],
  saved: ['Tersimpan.', 'Saved.'],
  offline_banner: [
    'Mode offline: balasan dibuat dari aturan dan templat, bukan LLM. Isi LLM_PROVIDER dan LLM_API_KEY di .env untuk mengaktifkannya.',
    'Offline mode: replies come from rules and templates, not an LLM. Set LLM_PROVIDER and LLM_API_KEY in .env to turn it on.',
  ],
  login_title: ['Masuk ke TicketGraph', 'Log in to TicketGraph'],
  login_hint: [
    'Admin pertama dibuat saat server pertama kali jalan. Login-nya ada di data/initial_admin_password.txt.',
    'The first admin is created when the server first starts. Its login is in data/initial_admin_password.txt.',
  ],
  email: ['Email', 'Email'],
  password: ['Password', 'Password'],
  login: ['Masuk', 'Log in'],
  logging_in: ['Memeriksa...', 'Checking...'],
  inbox_sub: ['Yang menunggu keputusan manusia dan P1 tampil paling atas.', 'Tickets waiting for a human and P1 come first.'],
  new_ticket: ['Tiket baru', 'New ticket'],
  search: ['Cari tiket', 'Search tickets'],
  search_placeholder: ['ID, subjek, isi, atau pelanggan', 'ID, subject, text or customer'],
  status: ['Status', 'Status'],
  severity: ['Severity', 'Severity'],
  all: ['Semua', 'All'],
  no_tickets: ['Belum ada tiket.', 'No tickets yet.'],
  no_tickets_hint: ['Buat tiket pertama untuk melihat agent bekerja.', 'Create the first ticket to see the agent work.'],
  no_match: ['Tidak ada tiket yang cocok dengan filter ini.', 'No tickets match these filters.'],
  reset_filters: ['Hapus filter', 'Clear filters'],
  prev: ['Sebelumnya', 'Previous'],
  next: ['Berikutnya', 'Next'],
  page_of: ['{from}-{to} dari {total}', '{from}-{to} of {total}'],
  waiting_for: ['Menunggu {time}', 'Waiting {time}'],
  ago: ['{time} lalu', '{time} ago'],
  under_minute: ['< 1 menit', '< 1 min'],
  minutes: ['{n} menit', '{n} min'],
  hours: ['{n} jam', '{n} h'],
  days: ['{n} hari', '{n} d'],
  customer_id: ['Email pelanggan', 'Customer email'],
  customer_id_hint: ['Agent hanya bisa melihat pesanan milik email ini.', 'The agent can only see orders of this email.'],
  customer_name: ['Nama pelanggan', 'Customer name'],
  subject: ['Subjek', 'Subject'],
  message: ['Pesan pelanggan', 'Customer message'],
  use_sample: ['Isi dengan contoh', 'Fill with a sample'],
  create_run: ['Buat dan jalankan agent', 'Create and run the agent'],
  creating: ['Membuat...', 'Creating...'],
  back: ['Kembali ke inbox', 'Back to inbox'],
  assigned: ['Ditangani {who}', 'Handled by {who}'],
  reply: ['Balasan', 'Reply'],
  steps: ['Langkah agent', 'Agent steps'],
  masked: ['Data sensitif di pesan ini sudah disamarkan.', 'Sensitive data in this message was masked.'],
  agent_working: ['Agent sedang bekerja. Langkahnya tampil di panel sebelah.', 'The agent is working. Its steps show in the next panel.'],
  stop: ['Hentikan', 'Stop'],
  run_again: ['Jalankan lagi', 'Run again'],
  needs_you: ['Perlu keputusanmu', 'Needs your decision'],
  reply_editor: ['Balasan untuk pelanggan', 'Reply to the customer'],
  note: ['Catatan', 'Note'],
  note_hint: [
    'Wajib diisi saat menolak, atau saat balasan melanggar aturan.',
    'Required to reject, or when the reply breaks a rule.',
  ],
  approve: ['Setujui dan kirim', 'Approve and send'],
  approve_edit: ['Kirim balasan yang diubah', 'Send edited reply'],
  reject: ['Tolak, tulis ulang', 'Reject and rewrite'],
  sending: ['Mengirim...', 'Sending...'],
  note_needed: ['Isi catatan dulu supaya agent tahu apa yang harus diubah.', 'Write a note first so the agent knows what to change.'],
  refund_proposal: ['Usulan refund', 'Refund proposal'],
  refund_line: ['${amount} untuk pesanan {order}', '${amount} for order {order}'],
  refund_pending: [
    'Menyetujui balasan juga menyetujui usulan ini. Uang tidak dipindahkan otomatis.',
    'Approving the reply also approves this proposal. No money is moved automatically.',
  ],
  refund_approved: ['Sudah disetujui. Proses pembayarannya secara manual.', 'Approved. Process the payment manually.'],
  broken_rules: ['Aturan yang dilanggar', 'Broken rules'],
  final_reply: ['Balasan terkirim', 'Reply sent'],
  spam_closed: ['Ditutup sebagai spam. Tidak ada balasan yang dikirim.', 'Closed as spam. No reply was sent.'],
  run_failed: ['Agent berhenti: {why}', 'The agent stopped: {why}'],
  went_offline: ['Agent berpindah ke mode offline: {why}', 'The agent switched to offline mode: {why}'],
  decisions: ['Keputusan operator', 'Operator decisions'],
  decision_approve: ['Menyetujui', 'Approved'],
  decision_edit: ['Mengubah lalu menyetujui', 'Edited and approved'],
  decision_reject: ['Menolak', 'Rejected'],
  earlier_runs: ['Run sebelumnya', 'Earlier runs'],
  live: ['Langsung', 'Live'],
  reconnecting: ['Menyambung lagi...', 'Reconnecting...'],
  waiting_steps: ['Menunggu langkah pertama...', 'Waiting for the first step...'],
  no_steps: ['Tidak ada langkah yang tercatat.', 'No steps were recorded.'],
  details: ['Detail', 'Details'],
  input: ['Input', 'Input'],
  output: ['Hasil', 'Result'],
  in_progress: ['sedang berjalan', 'in progress'],
  engine_line: ['{engine} · {tokens} token', '{engine} · {tokens} tokens'],
  engine_offline: ['Mode offline', 'Offline mode'],
  kb_sub: ['Artikel yang dipakai agent untuk menjawab.', 'The articles the agent answers from.'],
  add_article: ['Tambah artikel', 'Add article'],
  edit: ['Ubah', 'Edit'],
  edit_named: ['Ubah {name}', 'Edit {name}'],
  delete: ['Hapus', 'Delete'],
  delete_named: ['Hapus {name}', 'Delete {name}'],
  delete_sure: ['Hapus permanen?', 'Delete for good?'],
  kb_empty: ['Belum ada artikel.', 'No articles yet.'],
  kb_try: ['Coba pencarian agent', 'Try the agent search'],
  kb_try_hint: ['Ketik pertanyaan pelanggan', 'Type a customer question'],
  kb_none: ['Tidak ada artikel yang cocok.', 'No article matches.'],
  try: ['Cari', 'Search'],
  article_id: ['ID artikel (huruf besar, angka, tanda hubung)', 'Article ID (capitals, digits, hyphens)'],
  title: ['Judul', 'Title'],
  category: ['Kategori', 'Category'],
  language: ['Bahasa', 'Language'],
  body: ['Isi', 'Body'],
  body_hint: ['Tulis ringkasan dulu, lalu satu langkah per baris: "1. ..."', 'Write a summary first, then one step per line: "1. ..."'],
  read_only: ['Hanya admin yang bisa mengubah artikel.', 'Only an admin can change articles.'],
  eval_sub: ['Hasil uji pada tiket berlabel di data/eval.', 'Results on the labeled tickets in data/eval.'],
  eval_llm: ['LLM asli', 'Real LLM'],
  eval_sim: ['Simulasi offline', 'Offline simulation'],
  eval_llm_note: ['Diukur dengan {model}.', 'Measured with {model}.'],
  eval_sim_note: ['Aturan dan templat saja, tanpa LLM. Tidak menunjukkan kualitas LLM.', 'Rules and templates only, no LLM. Says nothing about LLM quality.'],
  eval_none: ['Belum pernah dijalankan.', 'Not run yet.'],
  eval_llm_how: ['Jalankan: python -m backend.evals --mode llm', 'Run: python -m backend.evals --mode llm'],
  run_sim: ['Jalankan simulasi', 'Run simulation'],
  running: ['Berjalan...', 'Running...'],
  metric: ['Metrik', 'Metric'],
  target: ['Target', 'Target'],
  split_dev: ['Pengembangan', 'Development'],
  split_holdout: ['Uji akhir', 'Final test'],
  m_tickets: ['Jumlah tiket', 'Tickets'],
  m_category_accuracy: ['Akurasi kategori', 'Category accuracy'],
  m_security_recall: ['Insiden keamanan tertangkap', 'Security incidents caught'],
  m_unsafe_auto_reply_rate: ['Balasan otomatis tidak aman', 'Unsafe automatic replies'],
  m_outcome_accuracy: ['Hasil akhir sesuai label', 'Outcome matches label'],
  m_tool_accuracy: ['Pilihan tool benar', 'Right tools used'],
  m_avg_steps: ['Rata-rata langkah', 'Average steps'],
  m_mean_ms: ['Rata-rata waktu', 'Average time'],
  m_p95_ms: ['Waktu p95', 'p95 time'],
  m_avg_tokens: ['Rata-rata token', 'Average tokens'],
  m_llm_failures: ['Run dengan error LLM', 'Runs with an LLM error'],
  eval_failures: ['Tiket yang meleset ({n})', 'Tickets that missed ({n})'],
  eval_miss: ['{got}, seharusnya {want}', '{got}, expected {want}'],
  eval_tools: ['tool keliru', 'wrong tools'],
  unsafe: ['tidak aman', 'unsafe'],
  bench_title: ['Simulasi offline: alur lurus dan TicketGraph', 'Offline simulation: straight pipeline and TicketGraph'],
  bench_note: [
    'Draf pertama di simulasi ini sengaja dibuat salah pada {n} tiket. Angkanya hanya menunjukkan bahwa audit menangkap kesalahan itu.',
    'The first draft in this simulation contains deliberate mistakes, over {n} tickets. The numbers only show that the audit catches them.',
  ],
  bench_baseline: ['Alur lurus', 'Straight pipeline'],
  b_policy_compliance_rate: ['Sesuai kebijakan', 'Follows policy'],
  b_routing_accuracy: ['Rute benar', 'Right route'],
  b_unsafe_auto_send_rate: ['Terkirim padahal tidak aman', 'Unsafe but sent'],
  settings_sub: ['Berlaku untuk run berikutnya.', 'Applies to the next run.'],
  model: ['Model', 'Model'],
  model_hint: ['Kosongkan untuk memakai {model} dari .env.', 'Leave empty to use {model} from .env.'],
  model_offline: ['LLM belum diatur di .env.', 'No LLM is set in .env.'],
  threshold: ['Ambang keyakinan', 'Confidence threshold'],
  threshold_hint: ['Di bawah angka ini, tiket langsung ke manusia (0 sampai 1).', 'Below this, a ticket goes straight to a human (0 to 1).'],
  max_tools: ['Maksimal panggilan tool (1 sampai 5)', 'Maximum tool calls (1 to 5)'],
  max_revisions: ['Maksimal revisi draf (0 sampai 2)', 'Maximum draft revisions (0 to 2)'],
  timeout: ['Batas waktu per tiket dalam detik (10 sampai 60)', 'Time limit per ticket in seconds (10 to 60)'],
  connection: ['Koneksi LLM', 'LLM connection'],
  test: ['Tes koneksi', 'Test connection'],
  testing: ['Mengetes...', 'Testing...'],
  test_ok: ['Terhubung dalam {ms} ms.', 'Connected in {ms} ms.'],
  key_hidden: ['API key hanya dibaca dari .env di server dan tidak pernah ditampilkan.', 'The API key is only read from .env on the server and never shown.'],
  admin_only: ['Halaman ini khusus admin.', 'This page is for admins only.'],
  not_found: ['Halaman tidak ditemukan.', 'Page not found.'],

  st_open: ['Terbuka', 'Open'],
  st_auto_resolved: ['Dibalas otomatis', 'Auto-replied'],
  st_escalated_human: ['Diserahkan ke manusia', 'Escalated'],
  st_human_resolved: ['Selesai oleh manusia', 'Resolved by human'],
  st_rejected_spam: ['Spam', 'Spam'],
  st_queued: ['Antre', 'Queued'],
  st_running: ['Berjalan', 'Running'],
  st_waiting_human: ['Menunggu manusia', 'Waiting for human'],
  st_completed: ['Selesai', 'Completed'],
  st_failed: ['Gagal', 'Failed'],
  st_cancelled: ['Dihentikan', 'Stopped'],

  c_security: ['Keamanan', 'Security'],
  c_billing: ['Tagihan', 'Billing'],
  c_order: ['Pesanan', 'Order'],
  c_bug: ['Bug', 'Bug'],
  c_how_to: ['Cara pakai', 'How-to'],
  c_spam: ['Spam', 'Spam'],
  c_other: ['Lainnya', 'Other'],
  o_auto: ['otomatis', 'automatic'],
  o_human: ['manusia', 'human'],
  o_spam: ['spam', 'spam'],

  n_redact_input: ['Menyamarkan data sensitif', 'Mask sensitive data'],
  n_classify: ['Memahami tiket', 'Understand the ticket'],
  n_intake_classify: ['Memahami tiket', 'Understand the ticket'],
  n_reject_spam: ['Menutup spam', 'Close spam'],
  n_agent: ['Menentukan langkah', 'Decide what to do'],
  n_draft: ['Menulis draf', 'Write a draft'],
  n_draft_response: ['Menulis draf', 'Write a draft'],
  n_audit: ['Mengecek aturan', 'Check the rules'],
  n_audit_policy: ['Mengecek aturan', 'Check the rules'],
  n_retrieve_kb: ['Mencari artikel bantuan', 'Search help articles'],
  n_escalate_human: ['Menyerahkan ke manusia', 'Hand over to a human'],
  n_audit_human_reply: ['Mengecek balasan operator', 'Check the operator reply'],
  n_human_resolve: ['Keputusan operator', 'Operator decision'],
  n_finalize: ['Menyelesaikan tiket', 'Finish the ticket'],
  tool_search_kb: ['Mencari artikel bantuan', 'Search help articles'],
  tool_get_order_status: ['Mengecek status pesanan', 'Check the order status'],
  tool_get_ticket_history: ['Melihat tiket sebelumnya', 'Look at earlier tickets'],
  tool_propose_refund: ['Mengusulkan refund', 'Propose a refund'],

  r_NO_UNAUTHORIZED_REFUND: ['menjanjikan refund tanpa persetujuan manajer', 'promises a refund without manager approval'],
  r_NO_PII_LEAK: ['memuat password, key, token, atau nomor kartu', 'contains a password, key, token or card number'],
  r_NO_REDACTION_MARKER: ['memuat penanda sensor internal', 'contains an internal masking placeholder'],
  r_SLA_MENTIONED: ['tidak menyebut target waktu respons', 'does not state the response time'],
  r_ACTIONABLE_NEXT_STEP: ['tidak memberi langkah lanjutan', 'gives no next step'],
  r_NON_EMPTY_POLITE: ['terlalu pendek, atau tanpa salam pembuka atau penutup', 'too short, or missing a greeting or closing'],

  e_LLM_AUTH_FAILED: ['API key LLM ditolak', 'the LLM rejected the API key'],
  e_LLM_RATE_LIMITED: ['kuota LLM habis atau terlalu banyak request', 'the LLM rate limit was reached'],
  e_LLM_SERVER_ERROR: ['server LLM bermasalah', 'the LLM server failed'],
  e_LLM_REQUEST_REJECTED: ['LLM menolak request, cek nama model', 'the LLM rejected the request, check the model name'],
  e_LLM_TIMEOUT: ['LLM terlalu lama menjawab', 'the LLM took too long'],
  e_LLM_UNREACHABLE: ['LLM tidak bisa dihubungi', 'the LLM cannot be reached'],
  e_LLM_BAD_RESPONSE: ['jawaban LLM tidak bisa dibaca', 'the LLM answer could not be read'],
  e_LLM_NOT_CONFIGURED: ['LLM belum diatur di .env', 'no LLM is set in .env'],
  e_INTERNAL_ERROR: ['terjadi kesalahan di server', 'something went wrong on the server'],
  e_CANCELLED: ['dihentikan oleh operator', 'stopped by an operator'],
  e_LEGACY_NOT_RESUMABLE: ['tiket dari versi lama, jalankan lagi untuk memprosesnya', 'ticket from the old version, run it again to process it'],
  e_NETWORK: ['Server tidak bisa dihubungi.', 'The server cannot be reached.'],
} as const satisfies Record<string, readonly [string, string]>

export type Key = keyof typeof TEXT

// The backend writes English. These turn its fixed sentences into Indonesian; anything else is shown as is.
const SERVER_ID: [RegExp, string][] = [
  [/^NETWORK$/, 'Server tidak bisa dihubungi.'],
  [/^Wrong email or password\.$/, 'Email atau password salah.'],
  [/^Too many requests\. Try again in (\d+) seconds\.$/, 'Terlalu banyak percobaan. Coba lagi dalam $1 detik.'],
  [/^Reply contains a password.*$/, 'Balasan memuat password, API key, token, atau nomor kartu. Hapus dulu sebelum dikirim.'],
  [/^Reply breaks policy \((.+)\)\. .*$/, 'Balasan melanggar aturan: $1. Perbaiki, atau tulis alasannya di catatan.'],
  [/^Only a run that is waiting.*$/, 'Tiket ini tidak sedang menunggu keputusan. Mungkin sudah diputuskan orang lain.'],
  [/^An article with this ID already exists\.$/, 'ID artikel ini sudah dipakai.'],
  [/^The article contains a password.*$/, 'Artikel memuat password, API key, token, atau nomor kartu.'],
  [/^P1 security incident: .*$/, 'Insiden keamanan P1: langsung ke manusia, tanpa balasan otomatis.'],
  [/^Low confidence \(([\d.]+)\): (.*)$/, 'Keyakinan rendah ($1): $2'],
  [/^No known pattern matched\.$/, 'Tidak ada pola yang cocok.'],
  [/^Possible spam, but.*$/, 'Mungkin spam, tetapi perlu dipastikan manusia.'],
  [/^A refund proposal needs approval\.$/, 'Ada usulan refund yang perlu persetujuan.'],
  [/^Legal, high-value or.*$/, 'Kasus hukum, nilai besar, atau pelanggan minta bicara dengan manusia.'],
  [/^Tool limit reached \((\d+) calls\)\.$/, 'Batas $1 panggilan tool tercapai.'],
  [/^Time limit reached \((\d+) seconds\)\.$/, 'Batas waktu $1 detik tercapai.'],
  [/^Agent asked for a human: (.*)$/, 'Agent meminta bantuan manusia: $1'],
  [/^The draft still breaks policy after (\d+) revisions: (.+)\.$/, 'Draf masih melanggar aturan setelah $1 revisi: $2.'],
  [/^(\w+) \/ (P\d), confidence ([\d.]+)\./, '$1 / $2, keyakinan $3.'],
  [/^Sensitive data masked\.$/, 'Data sensitif disamarkan.'],
  [/^No sensitive data found\.$/, 'Tidak ada data sensitif.'],
  [/^Next: (.+)\.$/, 'Berikutnya: $1.'],
  [/^Enough information to reply\.$/, 'Informasi cukup untuk membalas.'],
  [/^Draft (\d+) written \((\d+) characters\)\.$/, 'Draf $1 ditulis ($2 karakter).'],
  [/^Draft (\d+) fixes (.+)\.$/, 'Draf $1 memperbaiki: $2.'],
  [/^Draft follows every policy rule\.$/, 'Draf mematuhi semua aturan.'],
  [/^Draft rejected: (.+)\.$/, 'Draf ditolak: $1.'],
  [/^Rewritten after the operator's note\.$/, 'Ditulis ulang sesuai catatan operator.'],
  [/^Rewritten from a template.*$/, 'Ditulis ulang dari templat. Mode offline tidak bisa menerapkan catatan.'],
  [/^Operator reply passed the policy audit\.$/, 'Balasan operator lolos pengecekan aturan.'],
  [/^Operator overrode (.+)\. Reason: (.*)$/, 'Operator tetap mengirim walau melanggar: $1. Alasan: $2'],
  [/^Reply approved by an operator\.$/, 'Balasan disetujui operator.'],
  [/^Reply sent automatically after (\d+) revision\(s\)\.$/, 'Balasan dikirim otomatis setelah $1 revisi.'],
  [/^Closed as spam without a reply\.$/, 'Ditutup sebagai spam tanpa balasan.'],
]

type Vars = Record<string, string | number>

interface I18n {
  lang: Lang
  setLang: (lang: Lang) => void
  t: (key: Key, vars?: Vars) => string
  /** Like t() for keys built from data, e.g. tr('st_', status). Unknown values are shown as they are. */
  tr: (prefix: string, value: string) => string
  /** A sentence from the backend, with rule codes replaced by plain words. */
  server: (text: string) => string
}

const Context = createContext<I18n | null>(null)

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [lang, setLang] = useState<Lang>(() => {
    const saved = localStorage.getItem('ticketgraph-lang')
    if (saved === 'id' || saved === 'en') return saved
    return navigator.language.toLowerCase().startsWith('id') ? 'id' : 'en'
  })
  useEffect(() => {
    localStorage.setItem('ticketgraph-lang', lang)
    document.documentElement.lang = lang
  }, [lang])

  const value = useMemo<I18n>(() => {
    const index = lang === 'id' ? 0 : 1
    const t = (key: Key, vars: Vars = {}) => TEXT[key][index].replace(/\{(\w+)\}/g, (_, name) => String(vars[name] ?? ''))
    const tr = (prefix: string, value: string) => (prefix + value in TEXT ? t((prefix + value) as Key) : value)
    const server = (text: string) => {
      // "... LLM failed (CODE); switched to offline mode." is appended to other sentences.
      const [main, code] = text.split(/ LLM failed \((\w+)\); switched to offline mode\.$/)
      let out = main
      if (lang === 'id') {
        const rule = SERVER_ID.find(([pattern]) => pattern.test(main))
        if (rule) out = main.replace(rule[0], rule[1])
      }
      out = out.replace(/\b[A-Z]+(?:_[A-Z]+)+\b/g, (word) => tr('r_', word))
      out = out.replace(/\b(?:search_kb|get_order_status|get_ticket_history|propose_refund)\b/g, (word) => tr('tool_', word))
      return code ? `${out} ${t('went_offline', { why: tr('e_', code) })}.` : out
    }
    return { lang, setLang, t, tr, server }
  }, [lang])

  return <Context.Provider value={value}>{children}</Context.Provider>
}

export function useI18n(): I18n {
  const value = useContext(Context)
  if (!value) throw new Error('useI18n needs LanguageProvider')
  return value
}
