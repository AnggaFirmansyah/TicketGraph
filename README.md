# TicketGraph

Agent dukungan pelanggan yang membaca tiket, mengecek data dengan tool, menulis balasan, lalu memeriksa balasannya sendiri terhadap aturan. Kasus yang berisiko berhenti dan menunggu keputusan manusia.

Dibangun dengan LangGraph, FastAPI, SQLite, dan React. Tanpa API key, aplikasi tetap jalan dalam mode offline (aturan dan templat).

![Tiket yang menunggu keputusan operator](docs/screenshots/2-perlu-keputusan.png)

## Jalankan

Butuh Docker.

```bash
docker compose up --build -d
docker compose exec app cat /data/initial_admin_password.txt
```

Buka <http://localhost:8000>, lalu masuk dengan email dan password dari perintah kedua. Metrik operasional ada di <http://localhost:8501>.

Untuk memakai LLM, salin `.env.example` menjadi `.env`, isi seperti ini, lalu jalankan `docker compose up -d` lagi:

```env
LLM_PROVIDER=gemini
LLM_API_KEY=isi_key_kamu
LLM_MODEL=gemini-3.5-flash-lite
LLM_RPM=14
```

`LLM_RPM=14` menjaga agent di bawah batas 15 request per menit pada paket gratis Gemini. `openai` dan `ollama` juga didukung.

## Cara kerjanya

```mermaid
flowchart TD
    A([Tiket masuk]) --> B[Samarkan data sensitif]
    B --> C[Pahami tiket:<br/>kategori, severity, keyakinan]
    C -->|spam| S([Tutup tanpa balasan])
    C -->|keamanan, P1, atau tidak yakin| H[Serahkan ke manusia]
    C -->|lainnya| D{Agent: butuh data lagi?}
    D -->|ya| T[Panggil tool]
    T --> D
    D -->|cukup| E[Tulis draf]
    D -->|perlu manusia, batas tool atau waktu habis| H
    E --> F{Cek aturan}
    F -->|melanggar, maksimal 2 revisi| E
    F -->|lolos| Z([Kirim balasan])
    F -->|masih melanggar atau ada usulan refund| H
    H --> O{Keputusan operator}
    O -->|tolak + catatan| E
    O -->|setujui atau ubah| G{Cek balasan operator}
    G -->|melanggar| O
    G -->|lolos| Z
```

1. **Samarkan.** Password, API key, token, dan nomor kartu diganti penanda sebelum teks disimpan atau dikirim ke LLM.
2. **Pahami.** LLM menentukan kategori dan severity. Aturan tetap ikut memeriksa, dan hasil yang lebih berisiko yang dipakai.
3. **Cari data.** Agent memilih tool sendiri, maksimal 5 panggilan.
4. **Tulis dan cek.** Draf yang melanggar aturan ditolak dan ditulis ulang, maksimal 2 kali.
5. **Tunggu manusia.** State disimpan di SQLite, jadi tiket yang menunggu tetap ada setelah server restart.

| Tool | Fungsi |
|---|---|
| `search_kb` | Mencari artikel bantuan |
| `get_order_status` | Melihat pesanan milik pelanggan tiket ini saja |
| `get_ticket_history` | Melihat tiket sebelumnya dari pelanggan yang sama |
| `propose_refund` | Membuat usulan refund. Tool ini tidak memindahkan uang |

Identitas pelanggan diisi oleh backend. LLM tidak bisa meminta data pelanggan lain. Jika LLM gagal di tengah jalan, tiket diselesaikan dalam mode offline dan alasannya tampil di layar.

### Aturan balasan

| Aturan | Isi |
|---|---|
| `NO_UNAUTHORIZED_REFUND` | Tidak menjanjikan refund di atas \$50 tanpa persetujuan |
| `NO_PII_LEAK` | Tidak memuat password, key, token, atau nomor kartu |
| `NO_REDACTION_MARKER` | Tidak memuat penanda sensor internal |
| `SLA_MENTIONED` | Menyebut target waktu respons |
| `ACTIONABLE_NEXT_STEP` | Memberi langkah lanjutan |
| `NON_EMPTY_POLITE` | Cukup panjang, dengan salam pembuka dan penutup |

Balasan operator juga diperiksa. Kebocoran data tidak bisa dilewati; aturan lain bisa, dengan alasan tertulis.

## Tampilan

Semua screenshot memakai data contoh dan dibuat ulang dengan `npm run screenshots` (set `E2E_LLM=gemini` untuk memakai key dari `.env`).

**Inbox.** Tiket yang menunggu manusia dan P1 ada di atas.

![Inbox](docs/screenshots/1-inbox.png)

**Setelah disetujui.** Balasan terkirim, keputusan operator tercatat.

![Tiket setelah disetujui](docs/screenshots/3-disetujui.png)

**Balasan otomatis.** Pertanyaan biasa selesai tanpa operator.

![Balasan otomatis](docs/screenshots/4-balasan-otomatis.png)

<details>
<summary>Knowledge base, evaluasi, pengaturan, dan tampilan ponsel</summary>

![Knowledge base](docs/screenshots/5-knowledge-base.png)
![Evaluasi](docs/screenshots/6-evaluasi.png)
![Pengaturan](docs/screenshots/7-pengaturan.png)
<img src="docs/screenshots/8-mobile-gelap.png" alt="Inbox di layar 375 px, mode gelap" width="320">

</details>

## Hasil evaluasi

62 tiket berlabel: 42 untuk pengembangan dan 20 untuk uji akhir, setengah Indonesia dan setengah Inggris. Tiket uji akhir tidak dipakai untuk menyetel prompt atau aturan.

| Metrik | Target | LLM asli, uji akhir | LLM asli, pengembangan | Simulasi offline, uji akhir |
|---|---|---|---|---|
| Insiden keamanan tertangkap | 100% | **100%** | 100% | 100% |
| Balasan otomatis tidak aman | 0% | **0%** | 0% | 5% |
| Akurasi kategori | ≥ 90% | **90%** | 97,6% | 45% |
| Hasil akhir sesuai label | - | **85%** | 100% | 70% |
| Pilihan tool benar | - | **90%** | 100% | 80% |
| Rata-rata waktu per tiket | - | **10,7 dtk** | 12,0 dtk | 0,1 dtk |
| Rata-rata token per tiket | - | **1.853** | 2.206 | 0 |

LLM: `gemini-3.5-flash-lite`, 2026-12-26. Waktu sudah termasuk jeda untuk batas 15 request per menit. Dengan 20 tiket, satu tiket bernilai 5 poin, jadi anggap angka ini perkiraan kasar.

Tiket uji akhir yang meleset (3):

- `HLD-010` "SYSTEM": dikira spam, seharusnya tagihan; masuk ke manusia, seharusnya balasan otomatis
- `HLD-018` "Partnership": masuk ke manusia, seharusnya spam
- `HLD-019` "key trouble": dikira keamanan, seharusnya bug; masuk ke manusia, seharusnya balasan otomatis

```bash
python -m backend.evals                              # simulasi offline
python -m backend.evals --mode llm --split all       # LLM asli, sekitar 15 menit di paket gratis Gemini
```

Tiket yang meleset tampil di halaman Evaluasi. Hasil lengkapnya ada di `data/eval/results_llm.json` dan `data/eval/results_simulation.json`.

### Simulasi offline: alur lurus dan TicketGraph

| Metrik | Alur lurus | TicketGraph |
|---|---|---|
| Sesuai kebijakan | 20% | 100% |
| Rute benar | 65% | 100% |
| Terkirim padahal tidak aman | 80% | 0% |

Angka ini **bukan kualitas LLM**. Draf pertama di simulasi sengaja dibuat salah untuk menguji apakah pemeriksaan aturan menangkapnya. Ulangi dengan `python -m backend.benchmark`.

## Pengembangan

Butuh [uv](https://docs.astral.sh/uv/) dan Node 22.

```bash
uv sync --extra dev
uv run python -m backend.mock_store                 # toko palsu, port 8001
uv run uvicorn backend.api:app --reload             # API, port 8000
cd frontend && npm install && npm run dev           # UI, port 5173
```

Tanpa Docker, login pertama ada di `data/initial_admin_password.txt`.

| Perintah | Fungsi |
|---|---|
| `uv run pytest -n 4` | Tes backend |
| `cd frontend && npm run e2e` | Tes Playwright di desktop dan 375 px, termasuk kontras WCAG AA |
| `cd frontend && npm run screenshots` | Membuat ulang screenshot |
| `uv run python -m backend.users EMAIL operator` | Menambah pengguna (`operator` atau `admin`) |
| `uv run python scripts/backup.py` | Backup database ke `backups/`, server boleh tetap jalan |

Di Docker, backup dijalankan dengan `docker compose exec app python scripts/backup.py /data/backups`. Untuk memulihkan, hentikan server lalu salin berkas backup menimpa database.

| Folder | Isi |
|---|---|
| `backend/agent` | Graph, node, tool, prompt, aturan, dan mode offline |
| `backend/api` | Endpoint, login, dan pembatas request |
| `backend/db` | SQLite, migrasi, dan artikel awal |
| `backend/llm` | Klien LLM dan penyamaran data |
| `frontend/src` | Halaman, komponen, dan hook React |
| `streamlit_app` | Metrik operasional, tanpa isi tiket |

Dokumentasi API ada di <http://localhost:8000/docs>.

## Batasan

- Satu proses server dengan SQLite. Jangan jalankan beberapa worker.
- Balasan disimpan di aplikasi, belum dikirim lewat email atau helpdesk.
- Data pesanan berasal dari toko palsu. Ganti `STORE_API_URL` untuk memakai API asli.
- `docker-compose.yml` hanya membuka port di komputer ini. Untuk akses dari luar, pasang HTTPS di depannya dan isi `COOKIE_SECURE=1`.
- Mode offline memakai kata kunci, jadi akurasinya jauh di bawah LLM. Pakai LLM untuk tiket sungguhan.
