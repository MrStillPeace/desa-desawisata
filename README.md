# DesaWisata Guide

AI Assistant Bot Telegram untuk **Desa Wisata Lembah Asri**.

> **Status Proyek**: Seluruh modul utama sudah diimplementasikan dan terintegrasi: **Database & Transactional Tools (PostgreSQL)**, **RAG Dokumen PDF Resmi (ChromaDB)**, **Prakiraan Cuaca per Jam (Open-Meteo)**, **Orkestrasi Agent LangGraph (LLM OpenAI-compatible + MemorySaver)**, **FastAPI & Bot Telegram**, **Docker Compose (postgres + app)**, serta **Skrip Evaluasi (`Q01`–`Q13`)**.

## Status Modul

| Modul | File Terkait | Status |
| --- | --- | --- |
| Database & Seed PostgreSQL | `docker-compose.yml`, `data/seed.sql` | Selesai |
| Koneksi Database | `db/__init__.py`, `db/connection.py` | Selesai |
| Transactional & DB Tools | `app/db_tools.py` | Selesai |
| Ingestion & RAG Dokumen PDF | `app/ingest.py`, `app/tools.py` | Selesai |
| Prakiraan Cuaca Open-Meteo | `app/weather.py`, `app/tools.py` | Selesai (wajib a–c + opsional d–g) |
| Agent Graph, Bot Telegram & API | `app/graph.py`, `app/bot.py`, `app/main.py` | Selesai |
| Containerisasi | `Dockerfile`, `docker-compose.yml`, `.dockerignore` | Selesai |
| Tes & Evaluasi (13 Skenario) | `tests/`, `eval/eval_runner.py`, `eval/qa_eval.csv` | Selesai |

## Arsitektur Singkat

```mermaid
flowchart LR
    U["Pengguna Telegram"] --> B["app/bot.py"]
    B --> G["app/graph.py (LangGraph + MemorySaver)"]
    G --> T1["cari_dokumen (ChromaDB)"]
    G --> T2["query_data / hitung_harga / booking (PostgreSQL)"]
    G --> T3["cek_cuaca (Open-Meteo)"]
    T3 --> T2
```

## Fitur

### 1. Database & Transaksi (`db/connection.py`, `app/db_tools.py`)
- `get_db_cursor(commit=False)`: context manager `psycopg2` + `RealDictCursor` dari `DATABASE_URL`.
- `query_data` (`@tool`): 3 query read-only terparameter sesuai `contoh_query.sql`:
  - `homestay_kosong` (`checkin`, `checkout`, `jumlah_tamu`) — booking `cancelled` diabaikan, urut harga termurah.
  - `status_booking` (`kode`, mis. `BK-094`).
  - `rekap_bulanan` (`tahun`, `bulan`).
- `hitung_harga` (`@tool`): `total = malam × harga_per_malam + harga_per_orang × jumlah_tamu`.
- `booking` (`@tool`):
  - `create`: validasi kapasitas & bentrok tanggal, kode baru `BK-101`, `BK-102`, …, pengingat DP 30% dalam 24 jam.
  - `cancel`: status → `cancelled`, pengembalian DP terhadap `REFERENCE_DATE`: ≥ 7 hari **100%**, 3–6 hari **50%**, < 3 hari **0%**.

### 2. RAG Dokumen Resmi (`app/ingest.py`, `cari_dokumen`)
- Membaca 3 PDF di `docs/`, membersihkan header/nomor halaman, chunking 700/150, menyimpan ke ChromaDB (`lembah_asri_docs`) dengan metadata `judul` & `halaman`. Idempoten (tidak re-embedding bila indeks sudah ada).
- Jawaban berbasis dokumen selalu diakhiri sitasi `Sumber: <judul>, hal. <n>`.

### 3. Prakiraan Cuaca (`app/weather.py`, `cek_cuaca`)
Diturunkan dari file referensi resmi `contoh_open_meteo.py` (fungsi `ambil_prakiraan_per_jam`, `filter_jam_kegiatan`, `ringkas`, tabel kode `WMO`, konstanta `LAT/LON/TZ/BATAS_HARI` dipertahankan apa adanya).

Tool: `cek_cuaca(tanggal: str, paket: Optional[str])` — `tanggal` format `YYYY-MM-DD` (atau `hari ini`/`besok`/`lusa`), `paket` berupa kode (`PK05`) atau nama (`Tubing`).

| Poin "TUGAS TIM" | Implementasi |
| --- | --- |
| **a (wajib)** Ambil `jam_mulai`/`jam_selesai` dari `paket_wisata` | `get_paket_info()` (DB); fallback data paket statis jika DB tidak terjangkau |
| **b (wajib)** `ambil_prakiraan_per_jam()` → `filter_jam_kegiatan()` | Satu tanggal (`start_date = end_date`), jam mulai s.d. sebelum jam selesai |
| **c (wajib)** Jawaban per jam + sebut Open-Meteo | Field `jawaban`: suhu, peluang hujan, kondisi per jam + `Sumber: Open-Meteo Forecast API` |
| **d (opsional)** Tolak tanggal lewat / > 15 hari | Acuan "hari ini" = `REFERENCE_DATE` (atau tanggal sistem jika kosong) |
| **e (opsional)** Tolak Trekking (PK03) 1 Des – 28 Feb | Ditolak **tanpa** memanggil API |
| **f (opsional)** Peluang hujan maks ≥ 70% pada paket luar ruang | `sarankan_pindah = true` + saran pindah jadwal / paket dalam ruang |
| **g (opsional)** Tangani `requests.Timeout` / `requests.HTTPError` | Jawaban sopan dengan `status = "error"` |

Contoh hasil untuk Q10 (*"Kalau tubing tanggal 21 November, cuacanya bagaimana?"*):

```text
Prakiraan cuaca kegiatan Susur Sungai (Tubing) pada 2026-11-21 (13:00-15:00 WIB):
- 13:00 WIB: 24.1°C, peluang hujan 55%, hujan ringan
- 14:00 WIB: 23.8°C, peluang hujan 62%, hujan sedang
Peluang hujan tertinggi: 62%; suhu 23.8°C - 24.1°C.
Sumber: Open-Meteo Forecast API (open-meteo.com)
```

> Catatan: Open-Meteo memberi prakiraan berdasarkan tanggal nyata. Jika `REFERENCE_DATE` jauh dari tanggal hari ini yang sebenarnya, API bisa menolak tanggal tersebut (ditangani sebagai `status = "error"` yang sopan).

### 4. Agent, FastAPI & Bot Telegram
- `app/graph.py`: `StateGraph` (`agent` ↔ `tools`) dengan `ChatOpenAI` (endpoint OpenAI-compatible: `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`) dan `MemorySaver` per `thread_id` = `chat_id` Telegram.
- `app/main.py`: `GET /health`, `POST /ingest`, auto-ingest saat startup, dan polling bot Telegram di background.
- `app/bot.py`: `/start` (sambutan), `/reset` (menghapus memori percakapan chat tersebut via `reset_thread_memory`), dan pesan teks bebas.

## Struktur Direktori

```text
desa-desawisata/
├── app/
│   ├── bot.py          # Handler Telegram (/start, /reset, pesan teks)
│   ├── db_tools.py     # Tools database: query_data, hitung_harga, booking
│   ├── graph.py        # LangGraph agent + MemorySaver
│   ├── ingest.py       # Ingestion PDF -> ChromaDB
│   ├── main.py         # FastAPI + lifecycle bot polling
│   ├── tools.py        # cari_dokumen, cek_cuaca, get_all_tools()
│   └── weather.py      # Klien Open-Meteo + logika cek cuaca kegiatan
├── data/seed.sql       # Skema & seed (8 homestay, 5 paket, 100 booking)
├── db/connection.py    # Koneksi psycopg2 & health check
├── docs/               # 3 PDF resmi Desa Wisata Lembah Asri
├── eval/               # eval_runner.py & qa_eval.csv (Q01–Q13)
├── tests/              # test_db_tools.py, test_rag.py, test_weather.py
├── .dockerignore
├── .env.example
├── docker-compose.yml  # service postgres + app
├── Dockerfile
└── requirements.txt
```

## Cara Menjalankan

### 1. Siapkan `.env`

```bash
cp .env.example .env      # Windows CMD: copy .env.example .env
```

Isi minimal `TELEGRAM_BOT_TOKEN`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`. Variabel lain sudah memiliki nilai default (lihat komentar di `.env.example`).

### 2A. Jalankan Semua via Docker Compose (disarankan)

```bash
docker compose up -d --build
docker compose logs -f app
```

- `postgres`: PostgreSQL 16, otomatis mengimpor `data/seed.sql` saat volume masih baru.
- `app`: FastAPI (port `8000`) + auto-ingest PDF ke volume `chroma_data` (`/data/chroma`) + polling bot Telegram. `DATABASE_URL` otomatis diarahkan ke host `postgres`.
- Cek kesehatan: buka http://localhost:8000/health.

Reset database ke kondisi awal (setelah simulasi booking):

```bash
docker compose down -v
docker compose up -d --build
```

### 2B. Jalankan Lokal (tanpa container app)

```bash
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

docker compose up -d postgres     # hanya database
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### 3. Coba di Telegram

1. RAG + sitasi: *"Berapa harga paket Jelajah Sawah dan jam berapa kegiatannya?"*
2. Harga: *"Berapa harga menginap 2 malam di Homestay Dahlia untuk 4 orang ditambah paket Belajar Membatik?"*
3. Cuaca: *"Kalau tubing tanggal 21 November, cuacanya bagaimana?"*
4. Trekking musim hujan (ditolak tanpa API): *"Cuaca trekking tanggal 20 Desember gimana?"*
5. Multi-turn booking:
   1. *"Tanggal 20–21 Desember 2026 ada homestay kosong untuk 5 orang?"*
   2. *"Booking-kan yang paling murah atas nama Andi untuk 5 orang, tanpa paket."*
   3. *"Batalkan booking tadi."*
6. `/reset` untuk menghapus memori percakapan.

### 4. Tes & Evaluasi

```bash
python -m tests.test_weather               # unit test cuaca (tanpa jaringan/DB; bisa juga via pytest)
python -m tests.test_db_tools              # butuh PostgreSQL aktif
python -m eval.eval_runner                 # evaluasi Q01–Q13 (butuh DB, LLM, internet)
```

Di dalam container:

```bash
docker compose exec app python -m eval.eval_runner
```

## Contoh Pemakaian untuk Rekan Tim

```python
from app.weather import cek_cuaca_kegiatan
from app.db_tools import get_paket_info
from app.graph import process_message_sync, reset_thread_memory

hasil = cek_cuaca_kegiatan("2026-11-21", "Tubing", paket_lookup=get_paket_info)
print(hasil["status"], hasil["jawaban"])

print(process_message_sync("Berapa harga paket Jelajah Sawah?", thread_id="user_01"))
reset_thread_memory("user_01")
```
