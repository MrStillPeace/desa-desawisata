# DesaWisata Guide

AI Assistant Bot Telegram untuk **Desa Wisata Lembah Asri**.

> **Status Proyek Saat Ini**: Seluruh modul utama telah selesai diimplementasikan dan terintegrasi penuh, mencakup **Database & Transactional Tools (PostgreSQL)**, **RAG Dokumen PDF Resmi (ChromaDB)**, **Integrasi Prakiraan Cuaca (Open-Meteo)**, **Orkestrasi Agent LangGraph (Google Gemini + MemorySaver)**, **Runner FastAPI & Bot Telegram**, serta **Skrip Evaluasi End-to-End (`Q01`–`Q13`)**.

## Status Modul

| Modul | File Terkait | Status |
| --- | --- | --- |
| Database & Seed PostgreSQL | `docker-compose.yml`, `data/seed.sql` | Selesai |
| Koneksi Database | `db/__init__.py`, `db/connection.py` | Selesai |
| Transactional & DB Tools | `app/db_tools.py` | Selesai |
| Unit & Integration Tests (DB) | `tests/test_db_tools.py` | Selesai |
| Ingestion & RAG Dokumen PDF | `app/ingest.py`, `app/tools.py` | Selesai |
| Prakiraan Cuaca Open-Meteo | `app/weather.py`, `app/tools.py` | Selesai |
| Agent Graph, Bot Telegram & API | `app/graph.py`, `app/bot.py`, `app/main.py` | Selesai |
| Evaluasi End-to-End (13 Skenario) | `eval/eval_runner.py`, `eval/qa_eval.csv` | Selesai |

## Fitur Lengkap Sistem

### 1. Koneksi Database (`db/connection.py`)
- `get_db_cursor(commit=False)`: context manager koneksi `psycopg2` dengan `RealDictCursor` menggunakan `DATABASE_URL` dari `.env` (otomatis `commit` saat `commit=True`, `rollback` saat read-only atau terjadi exception).
- `check_db_health() -> bool`: pengecekan koneksi ke PostgreSQL melalui query `SELECT 1 AS ok;`.

### 2. Helper & Transactional Tools (`app/db_tools.py`)
- `get_paket_info(paket_kode_atau_nama: str)`: helper parameterized untuk mengambil detail paket wisata (termasuk `jam_mulai`, `jam_selesai`, dan `luar_ruang`) guna kebutuhan modul prakiraan cuaca.
- `query_data` (`@tool`) & `run_query_data`: menjalankan 3 parameterized query read-only:
  - `homestay_kosong`: mencari homestay tersedia berdasarkan `checkin`, `checkout`, dan `jumlah_tamu` (mengabaikan booking berstatus `'cancelled'`, diurutkan dari `harga_per_malam` termurah).
  - `status_booking`: melihat detail booking berdasarkan `kode` (mis. `BK-094`).
  - `rekap_bulanan`: rekap jumlah booking dan total rupiah per status berdasarkan `tahun` dan `bulan` check-in.
- `hitung_harga` (`@tool`), `run_hitung_harga` & `hitung_total_harga_murni`: menghitung biaya secara deterministik dengan rumus:
  `total_harga = (jumlah_malam * harga_per_malam) + (harga_per_orang * jumlah_tamu)`
  Mendukung input `jumlah_malam` langsung maupun pasangan `tgl_checkin` + `tgl_checkout`, serta pencarian homestay/paket berdasarkan kode (`HS05`, `PK02`) atau nama.
- `booking` (`@tool`), `run_booking` & `hitung_persen_pengembalian_dp`:
  - **Mode `create`**: validasi `jumlah_tamu <= kapasitas`, anti bentrok tanggal pada booking berstatus `'booked'`, penguncian tabel saat transaksi, pembuatan kode urut baru (`BK-101`, `BK-102`, ...), penyimpanan status `'booked'`, serta pengingat DP 30% maksimal dalam 24 jam.
  - **Mode `cancel`**: validasi booking berstatus `'booked'`, mengubah status menjadi `'cancelled'`, dan menghitung pengembalian DP terhadap `REFERENCE_DATE` (`2026-11-17`):
    - `>= 7` hari sebelum check-in: **100%**
    - `3–6` hari sebelum check-in: **50%**
    - `< 3` hari sebelum check-in: **0%**
- `get_db_tools()`: mengembalikan daftar LangChain tools `[query_data, hitung_harga, booking]`.

### 3. RAG Dokumen Resmi & Prakiraan Cuaca (`app/ingest.py`, `app/weather.py`, `app/tools.py`)
- **Ingestion PDF (`app/ingest.py`)**:
  - `ingest_documents()`: membaca seluruh dokumen PDF resmi di folder `docs/` menggunakan `pypdf`, memecah teks per halaman menjadi potongan (*chunks*), dan menyimpannya ke vector store lokal **ChromaDB** (`data/chroma`, collection `lembah_asri_docs`) secara idempotent.
- **Tool Pencarian Dokumen (`cari_dokumen` di `app/tools.py`)**:
  - Melakukan pencarian semantik di ChromaDB untuk profil desa, daftar & harga paket wisata, syarat usia minimal, jam operasional, fasilitas umum, tata tertib, aturan DP, serta kebijakan pembatalan.
  - Mengembalikan potongan teks beserta metadata judul dokumen dan nomor halaman agar setiap jawaban berbasis dokumen selalu menyertakan sitasi baku: `Sumber: <judul>, hal. <n>`.
- **Prakiraan Cuaca (`app/weather.py` & `cek_cuaca` di `app/tools.py`)**:
  - Mengambil prakiraan cuaca Desa Wisata Lembah Asri secara real-time dari **Open-Meteo Forecast API**.
  - Jika pengguna menyebut nama kegiatan/paket wisata (misalnya *tubing*), tool otomatis mengambil `jam_mulai` dan `jam_selesai` dari database melalui `get_paket_info(...)`, lalu menampilkan suhu serta peluang hujan pada jam kegiatan tersebut.
- `get_all_tools()`: menggabungkan seluruh LangChain tools `[cari_dokumen, cek_cuaca, query_data, hitung_harga, booking]`.

### 4. Orkestrasi Agent LangGraph, FastAPI & Bot Telegram (`app/graph.py`, `app/bot.py`, `app/main.py`)
- **LangGraph Agent (`app/graph.py`)**:
  - Menghubungkan model **Google Gemini** (`ChatGoogleGenerativeAI` dari `langchain-google-genai`) dengan seluruh tools melalui `StateGraph` (`agent` <-> `tools` menggunakan `ToolNode` dan `tools_condition`).
  - **Memori Percakapan Multi-Turn (`MemorySaver`)**: menyimpan riwayat percakapan berdasarkan `thread_id` (`str(chat_id)` dari Telegram) sehingga mendukung pertanyaan berantai seperti *"booking-kan yang paling murah"* setelah mengecek homestay kosong, atau *"batalkan booking tadi"*.
  - **Integrasi RAG + Database & Anti-Halusinasi**: setiap pembuatan maupun pembatalan booking dipadukan dengan pencarian aturan resmi dari PDF, serta menolak dengan jujur apabila layanan/paket yang ditanyakan tidak tersedia (misalnya *rafting* atau *paralayang*).
  - `_extract_text()`: membersihkan blok respons Gemini agar teks yang dikirim ke Telegram bersih tanpa metadata/signature mentah.
- **FastAPI Runner & Telegram Bot (`app/main.py` & `app/bot.py`)**:
  - `app/main.py`: menjalankan FastAPI beserta *lifespan* yang otomatis mengeksekusi `ingest_documents()` saat startup dan memulai polling bot Telegram di latar belakang.
  - `app/bot.py`: menangani perintah `/start` (pesan sambutan), `/reset` (menghapus memori `MemorySaver` milik `chat_id` pengguna), dan seluruh pesan teks bebas melalui `process_message(...)`.

## Struktur Direktori Saat Ini

```text
desawisata-guide/
├── app/
│   ├── __init__.py
│   ├── bot.py             # Handler bot Telegram (/start, /reset, pesan teks)
│   ├── db_tools.py        # Helper & LangChain tools database/transaksi
│   ├── graph.py           # Orkestrasi LangGraph Agent (Gemini + MemorySaver)
│   ├── ingest.py          # Ingestion dokumen PDF ke ChromaDB
│   ├── main.py            # Entrypoint FastAPI + lifecycle polling Telegram
│   ├── tools.py           # Registrasi tools RAG, Cuaca, dan gabungan get_all_tools()
│   └── weather.py         # Integrasi Open-Meteo Forecast API
├── data/
│   ├── chroma/            # Vector store ChromaDB (auto-generated saat ingest)
│   └── seed.sql           # Skema & seed awal PostgreSQL (8 homestay, 5 paket, 100 booking)
├── db/
│   ├── __init__.py
│   └── connection.py      # Context manager psycopg2 & health check
├── docs/                  # Tempat dokumen PDF resmi desa wisata
├── eval/
│   ├── eval_runner.py     # Skrip evaluasi otomatis Tool-Level & Agent E2E
│   └── qa_eval.csv        # 13 skenario evaluasi (Q01–Q13)
├── tests/
│   └── test_db_tools.py   # Pengujian koneksi DB, NFR-04, dan skenario Q06–Q12
├── .env.example
├── .gitignore
├── docker-compose.yml     # Service PostgreSQL 16 Alpine
├── README.md
└── requirements.txt
```

## Cara Menjalankan & Menguji Modul Database

### 1. Siapkan Environment Variable

Salin `.env.example` menjadi `.env`:

```bash
cp .env.example .env
```

Nilai default untuk database lokal pada `.env`:

```env
# Database PostgreSQL
POSTGRES_USER=app
POSTGRES_PASSWORD=app
POSTGRES_DB=desawisata
DATABASE_URL=postgresql://app:app@localhost:5432/desawisata
REFERENCE_DATE=2026-11-17

# LLM Google Gemini (dari Google AI Studio)
LLM_MODEL=gemini-3.5-flash-lite
LLM_API_KEY=ISI_API_KEY_GOOGLE_AI_STUDIO_KAMU

# Telegram Bot (dari @BotFather)
TELEGRAM_BOT_TOKEN=ISI_TOKEN_BOT_TELEGRAM_KAMU
```

### 2. Instal Dependensi Python

Disarankan menggunakan virtual environment:

```bash
python -m venv .venv
# Windows CMD:
.venv\Scripts\activate
# Windows PowerShell:
# .\.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 3. Jalankan PostgreSQL dengan Docker Compose

Pastikan Docker Desktop sudah aktif, lalu jalankan service `postgres` (container akan otomatis mengimpor `data/seed.sql` saat volume masih baru):

```bash
docker compose up -d
```

Apabila ingin mereset isi database kembali ke kondisi awal (8 homestay, 5 paket wisata, 100 booking) setelah melakukan simulasi transaksi:
```bash
docker compose down -v
docker compose up -d
```

### 4. Jalankan Server FastAPI & Bot Telegram

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Saat aplikasi berhasil dijalankan:

1. Terminal akan otomatis melakukan indexing dokumen PDF dari docs/ ke data/chroma (Auto-ingest selesai).
2. Bot Telegram mulai aktif mendengarkan pesan (Bot Telegram sedang aktif mendengarkan pesan...).
3. Buka aplikasi Telegram, cari username bot kamu, tekan Start (/start), lalu mulai ajukan pertanyaan:
  a. Tanya Info Brosur (RAG + Sitasi): "Berapa harga paket Jelajah Sawah dan jam berapa kegiatannya?"
  b. Cek Ketersediaan & Harga: "Berapa harga menginap 2 malam di Homestay Dahlia untuk 4 orang ditambah paket Belajar Membatik?"
  c. Cek Prakiraan Cuaca: "Kalau tubing tanggal 21 November, cuacanya bagaimana?"
  d. Alur Booking Multi-Turn:
    1. "Tanggal 20–21 Desember 2026 ada homestay kosong untuk 5 orang?"
    2. "Booking-kan yang paling murah atas nama Andi untuk 5 orang, tanpa paket."
    3. "Batalkan booking tadi."
  e. Reset Riwayat Percakapan: Kirim /reset untuk menghapus memori percakapan pada chat tersebut.

5. Jalankan Pengujian & Evaluasi Otomatis
A. Unit & Integration Tests Modul Database
```bash
python -m tests.test_db_tools
```
B. Evaluasi End-to-End LangGraph Agent (Q01–Q13)
```bash
python -m eval.eval_runner
```


## Contoh Pemakaian untuk Rekan Tim
```python
from db.connection import check_db_health
from app.db_tools import get_paket_info, get_db_tools
from app.tools import get_all_tools
from app.graph import process_message_sync, reset_thread_memory

# Cek koneksi database
assert check_db_health() is True

# Ambil jam kegiatan & status luar_ruang untuk modul cuaca
paket = get_paket_info("Susur Sungai (Tubing)")
# -> {'kode': 'PK05', 'jam_mulai': '13:00', 'jam_selesai': '15:00', 'luar_ruang': True, ...}

# Bind seluruh tools (RAG, Cuaca, DB) ke LLM / LangGraph
all_tools = get_all_tools()  # [cari_dokumen, cek_cuaca, query_data, hitung_harga, booking]

# Jalankan percakapan end-to-end dengan memori per thread_id
jawaban = process_message_sync("Berapa harga paket Jelajah Sawah?", thread_id="user_01")
print(jawaban)

# Hapus memori percakapan untuk thread_id tertentu
reset_thread_memory("user_01")
```
