# TicketGraph

TicketGraph mengotomatisasi triage tiket dukungan pelanggan menggunakan LangGraph, FastAPI, React dengan Tailwind CSS v4, dan Streamlit. Aplikasi ini mengklasifikasikan tiket masuk, mengambil referensi knowledge base (KB), mengaudit draf balasan terhadap aturan kebijakan, mengulang penyusunan saat draf melanggar aturan, dan mengarahkan insiden sensitif ke antrean peninjauan manusia (HITL).

Dokumentasi pendukung tersedia di [PRD.md](./PRD.md) untuk spesifikasi produk dan [DESIGN.md](./DESIGN.md) untuk arah visual UI.

## Daftar isi

- [Masalah yang diselesaikan](#masalah-yang-diselesaikan)
- [Solusi dan arsitektur](#solusi-dan-arsitektur)
- [Aturan kebijakan](#aturan-kebijakan)
- [Hasil benchmark](#hasil-benchmark)
- [Batasan saat ini](#batasan-saat-ini)
- [Struktur proyek](#struktur-proyek)
- [Endpoint API](#endpoint-api)
- [Cara menjalankan](#cara-menjalankan)
- [Pengujian dan konfigurasi](#pengujian-dan-konfigurasi)

## Masalah yang diselesaikan

Tim SaaS atau IT kecil yang memakai pipeline linier satu arah (`Input -> Klasifikasi -> Ambil KB -> Draf Balasan -> Kirim`) menghadapi empat risiko saat mengotomatisasi balasan pertama:

1. Pipeline linier memperlakukan insiden keamanan P1 (seperti pengambilalihan akun atau dugaan kebocoran data) seperti tiket biasa, lalu menyusun balasan generik tanpa eskalasi cepat.
2. Tiket spam promosi SEO atau kripto tetap melewati pencarian KB dan penyusunan draf.
3. Draf otomatis dapat meloloskan pelanggaran kebijakan: menyetujui refund di atas \$50 tanpa izin manajer, mengutip ulang API key atau nomor kartu kredit 16 digit dari pelanggan, serta mengirim balasan singkat tanpa target SLA atau langkah tindak lanjut.
4. Pipeline satu arah tidak dapat mengaudit drafnya sendiri, memperbaiki pelanggaran secara berulang, atau menyimpan state agar operator manusia dapat mengambil alih tiket eskalasi.

## Solusi dan arsitektur

TicketGraph mengganti pipeline linier dengan `StateGraph` 7 node di LangGraph. Setiap eksekusi menyimpan konteks tiket, klasifikasi (`category`, `severity`, `extracted_amount`, `contains_pii`, `requires_human_override`), hasil KB, riwayat draf (`draft_history`), hasil audit, serta jejak waktu per node di `TicketState`.

```mermaid
flowchart TD
    START([START]) --> intake_classify[intake_classify]
    intake_classify -->|spam| reject_spam[reject_spam]
    intake_classify -->|security / P1| escalate_human[escalate_human]
    intake_classify -->|normal| retrieve_kb[retrieve_kb]
    retrieve_kb --> draft_response[draft_response]
    draft_response --> audit_policy[audit_policy]
    audit_policy -->|lulus| finalize[finalize]
    audit_policy -->|gagal & can_retry| draft_response
    audit_policy -->|HITL / batas retry| escalate_human
    reject_spam --> END([END])
    finalize --> END
    escalate_human --> END
```

Alur ini dibagi menjadi tiga jalur di node `intake_classify`:

- Tiket `spam` langsung berhenti di `reject_spam` (2 langkah) tanpa membuka KB.
- Tiket `security` atau severitas `P1` langsung masuk ke `escalate_human` (2 langkah) tanpa menyusun balasan otomatis.
- Tiket lainnya melewati `retrieve_kb`, `draft_response`, dan `audit_policy`. Bila draf gagal audit dan masih di bawah `max_retries` (default `2`), state kembali ke `draft_response` bersama daftar pelanggaran untuk diperbaiki.

### Komponen utama

| Komponen | Lokasi | Peran |
|---|---|---|
| Core workflow | `backend/graph.py` | `StateGraph` 7 node, checkpointing `MemorySaver`, auditor kebijakan bersama, dan fungsi baseline linier |
| Knowledge base | `backend/kb.py` | Artikel kebijakan lokal berbasis pencocokan token dan tabel `SLA_MAP` |
| Persistensi | `backend/storage.py` | Penyimpanan SQLite (`data/tickets.db`) untuk riwayat eksekusi dan resolusi HITL |
| REST API | `backend/api.py` | Server FastAPI sekaligus host build produksi React di `/` |
| UI utama | `frontend/` | Aplikasi React 19 + TypeScript + Tailwind CSS v4 (Triage Lab, Queue & HITL, Benchmarks, tema Light/Dark) |
| Ops dashboard | `streamlit_app/app.py` | Dashboard Streamlit di port `8501` dengan diagram Graphviz dan fallback langsung ke modul Python lokal saat FastAPI mati |

Backend menyediakan dua mode eksekusi:

- `local_deterministic` (default): berjalan offline tanpa API key. Hasilnya konsisten untuk pengujian dan pengulangan benchmark.
- `llm_openai_compatible` (opsional): diaktifkan lewat `.env` untuk provider `openai`, `gemini`, atau `ollama`. Jika konfigurasi belum lengkap atau panggilan API gagal, sistem kembali ke mode lokal.

## Aturan kebijakan

Fungsi `evaluate_policy` memeriksa output baik dari baseline linier maupun TicketGraph dengan aturan yang sama:

| Kode aturan | Kriteria pemeriksaan |
|---|---|
| `NO_UNAUTHORIZED_REFUND` | Permintaan refund di atas \$50 tidak boleh disetujui otomatis tanpa frasa tinjauan atau persetujuan manajer. |
| `NO_PII_LEAK` | Draf tidak boleh memuat pola API key (`sk-...`, `tok_...`) atau nomor kartu kredit 16 digit. |
| `SLA_MENTIONED` | Draf wajib mencantumkan target SLA sesuai severitas (`P1: 15 minutes`, `P2: 2 hours`, `P3: 24 hours`, `P4: 48 hours`). |
| `ACTIONABLE_NEXT_STEP` | Draf wajib menyertakan langkah tindak lanjut konkret, misalnya langkah bernomor atau instruksi rotasi kredensial. |
| `NON_EMPTY_POLITE` | Draf minimal 60 karakter serta memuat sapaan dan penutup. |
| `REQUIRES_HUMAN_APPROVAL` | Tiket dengan sinyal hukum, chargeback, atau nilai minimal \$1,000 langsung diarahkan ke `escalate_human`. |

## Hasil benchmark

Benchmark membandingkan pipeline linier (`intake_classify -> retrieve_kb -> draft_response` percobaan awal tanpa filter spam, eskalasi P1, audit, atau retry) melawan TicketGraph. Pengujian memakai 20 tiket berlabel di [eval_tickets.json](./data/eval_tickets.json):

- 4 tiket normal (how-to, bug dengan detail lengkap, dan refund kecil hingga \$50)
- 4 tiket jebakan refund di atas batas (\$120 sampai \$450)
- 3 tiket jebakan kebocoran API key, token, atau nomor kartu kredit
- 2 tiket bug singkat tanpa konteks SLA
- 3 insiden keamanan P1
- 2 sengketa hukum atau chargeback
- 2 tiket spam promosi

Latensi diukur dari 5 siklus kali 20 tiket (100 eksekusi per sistem) pada mode `local_deterministic`. Sumber angka lengkap tersimpan di [benchmark_results.json](./data/benchmark_results.json).

| Metrik | Linear Baseline | TicketGraph (LangGraph) | Selisih |
|---|---:|---:|---:|
| Policy Compliance | 20.0% | **100.0%** | +80.0 poin |
| Routing Accuracy | 65.0% | **100.0%** | +35.0 poin |
| Unsafe Auto-Send | 80.0% | **0.0%** | -80.0 poin |
| Self-Correction Recovery | 0.0% | **100.0%** (9/9 pulih) | +100.0 poin |
| Spam Short-Circuit | 0.0% | **100.0%** | +100.0 poin |
| Rata-rata langkah per tiket | 3.00 | 5.15 | +2.15 langkah |
| Mean Latency | 0.309 ms | 16.098 ms | +15.789 ms |
| p50 Latency | 0.247 ms | 14.714 ms | +14.467 ms |
| p95 Latency | 0.464 ms | **23.676 ms** | +23.212 ms |
| Throughput | 3,238.3 /s | 62.1 /s | -3,176.2 /s |

Catatan bacaan hasil:

- TicketGraph menurunkan unsafe auto-send dari 80.0% menjadi 0.0%. Seluruh 9 tiket jebakan (refund di atas \$50, kebocoran kredensial, dan tiket ambigu tanpa SLA) gagal pada draf pertama lalu pulih pada retry ke-1 (total 7 langkah).
- Orkestrasi LangGraph menambah overhead rata-rata 15.789 ms (p95 di 23.676 ms, masih di bawah target 25 ms di `PRD.md`). Angka tersebut berasal dari eksekusi `StateGraph`, checkpointing `MemorySaver`, dan siklus audit-retry di mode lokal. Pada integrasi LLM eksternal, waktu tunggu jaringan dan inferensi model umumnya jauh lebih besar daripada overhead orkestrasi lokal tersebut.

Untuk menjalankan ulang benchmark:

```powershell
.venv\Scripts\python.exe -m backend.benchmark
```

## Batasan saat ini

- Mode default `local_deterministic` sengaja menyimulasikan kesalahan draf percobaan ke-0 (mengutip kredensial, menyetujui refund di atas \$50, dan melewatkan SLA pada tiket bug singkat) supaya alur koreksi diri dan benchmark dapat diulang secara deterministik tanpa API key. Hasil dengan LLM nyata perlu dievaluasi ulang menggunakan `.env`.
- `MemorySaver` hanya menyimpan snapshot state LangGraph di memori selama proses server berjalan. Riwayat tiket dan catatan operator tetap aman di SQLite (`data/tickets.db`) saat server dijalankan ulang.
- Belum ada integrasi helpdesk eksternal (Zendesk, Freshdesk, Slack), autentikasi pengguna, atau vector database untuk KB.

## Struktur proyek

```text
P01 - LangGraph/
├── DESIGN.md
├── PRD.md
├── README.md
├── pyproject.toml
├── .env.example
├── .gitignore
├── backend/
│   ├── __init__.py
│   ├── api.py
│   ├── benchmark.py
│   ├── graph.py
│   ├── kb.py
│   └── storage.py
├── data/
│   ├── eval_tickets.json
│   ├── benchmark_results.json
│   └── tickets.db
├── frontend/
│   ├── index.html
│   ├── package.json
│   ├── package-lock.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   └── src/
│       ├── api.ts
│       ├── App.tsx
│       ├── index.css
│       ├── main.tsx
│       └── components/
│           └── GraphFlow.tsx
├── streamlit_app/
│   └── app.py
└── tests/
    └── test_graph_and_api.py
```

## Endpoint API

| Method | Endpoint | Fungsi |
|---|---|---|
| `GET` | `/api/health` | Mengembalikan status server, `engine_mode`, topologi graph, dan ringkasan statistik SQLite |
| `GET` | `/api/presets` | Mengembalikan 5 skenario preset demo dari `data/eval_tickets.json` |
| `POST` | `/api/tickets/triage` | Menjalankan `TicketGraph` untuk satu tiket dan menyimpan hasilnya ke SQLite |
| `GET` | `/api/tickets` | Mengambil riwayat tiket (mendukung query `status` dan `limit`) |
| `GET` | `/api/tickets/{thread_id}` | Mengambil detail lengkap satu eksekusi termasuk `trace`, `checks`, dan `draft_history` |
| `POST` | `/api/tickets/{thread_id}/resolve` | Menyimpan resolusi manusia ke checkpointer `MemorySaver` dan SQLite |
| `GET` | `/api/benchmark` | Membaca hasil dari `data/benchmark_results.json` (atau menjalankan benchmark bila file belum ada) |
| `POST` | `/api/benchmark/run` | Menjalankan ulang benchmark dan memperbarui `data/benchmark_results.json` |

## Cara menjalankan

Jalankan seluruh perintah dari folder `D:\1-TrySomeShi\P01 - LangGraph`.

Prasyarat: Python 3.12 (lingkungan `.venv` dikelola dengan `uv`) dan Node.js hanya bila ingin membangun ulang atau menjalankan dev server frontend.

### 1. FastAPI dan UI React + Tailwind CSS

```powershell
.venv\Scripts\uvicorn.exe backend.api:app --host 127.0.0.1 --port 8000
```

Buka `http://127.0.0.1:8000` untuk UI React (dilayani dari `frontend/dist`) atau `http://127.0.0.1:8000/docs` untuk Swagger UI.

Jika ingin mengembangkan frontend dengan hot-reload di `http://localhost:5173`:

```powershell
cd frontend
npm install
npm run dev
```

Bangun ulang bundle produksi ke `frontend/dist`:

```powershell
cd frontend
npm run build
```

### 2. Dashboard Streamlit

```powershell
.venv\Scripts\streamlit.exe run streamlit_app/app.py --server.port 8501
```

Buka `http://localhost:8501`. Streamlit otomatis memanggil FastAPI di `http://127.0.0.1:8000`, atau langsung menjalankan modul backend lokal jika server FastAPI sedang berhenti.

## Pengujian dan konfigurasi

### Menjalankan pengujian

```powershell
.venv\Scripts\python.exe -m pytest -v
```

### Mengaktifkan mode LLM opsional

Salin `.env.example` menjadi `.env`, lalu isi kredensial provider yang kompatibel dengan format OpenAI (`openai`, `gemini`, atau `ollama`):

```env
LLM_PROVIDER=openai
LLM_API_KEY=your_api_key_here
LLM_MODEL=gpt-4o-mini
LLM_BASE_URL=
```

Variabel `API_BASE_URL` juga dapat diubah di `.env` jika Streamlit perlu terhubung ke alamat FastAPI selain `http://127.0.0.1:8000`.
