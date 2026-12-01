# Dokumentasi UML — DesaWisata Guide
**AI Assistant Bot Telegram untuk Desa Wisata Lembah Asri**

Dokumen ini disusun berdasarkan implementasi aktual proyek `desa-desawisata` ([main.py](file:///d:/tubes-hihu/desa-desawisata/app/main.py), [bot.py](file:///d:/tubes-hihu/desa-desawisata/app/bot.py), [graph.py](file:///d:/tubes-hihu/desa-desawisata/app/graph.py), [tools.py](file:///d:/tubes-hihu/desa-desawisata/app/tools.py), [db_tools.py](file:///d:/tubes-hihu/desa-desawisata/app/db_tools.py), [weather.py](file:///d:/tubes-hihu/desa-desawisata/app/weather.py), [ingest.py](file:///d:/tubes-hihu/desa-desawisata/app/ingest.py), dan [seed.sql](file:///d:/tubes-hihu/desa-desawisata/data/seed.sql)) serta mengikuti format referensi yang diberikan.

---

## 1. Use Case Diagram

Diagram ini menggambarkan interaksi antara **Wisatawan**, **Pengelola Desa**, dan **AI Agent (LangGraph + Gemini)** terhadap seluruh layanan utama di dalam sistem **DesaWisata Guide**.

```mermaid
flowchart LR
    W["Wisatawan"]
    P["Pengelola Desa"]
    AI["AI Agent (LangGraph + Gemini)"]

    subgraph SYS["Sistem DesaWisata Guide"]
        direction TB
        UC01(["UC-01: Memulai & Reset Sesi (/start, /reset)"])
        UC02(["UC-02: Bertanya Info Wisata & Aturan Resmi (RAG PDF)"])
        UC03(["UC-03: Cek Ketersediaan Homestay & Status Booking"])
        UC04(["UC-04: Menghitung Estimasi Harga Kunjungan"])
        UC05(["UC-05: Membuat Reservasi (Booking) Homestay & Paket"])
        UC06(["UC-06: Membatalkan Reservasi & Cek Refund DP"])
        UC07(["UC-07: Cek Prakiraan Cuaca & Jadwal Kegiatan"])
        UC08(["UC-08: Melihat Rekap Booking Bulanan"])
        UC09(["UC-09: Mengelola & Mengindeks Dokumen PDF (Ingest)"])
    end

    %% Relasi Wisatawan
    W --> UC01
    W --> UC02
    W --> UC03
    W --> UC04
    W --> UC05
    W --> UC06
    W --> UC07

    %% Relasi Pengelola Desa
    P --> UC01
    P --> UC08
    P --> UC09

    %% Relasi AI Agent
    UC02 <-- AI
    UC03 <-- AI
    UC04 <-- AI
    UC05 <-- AI
    UC06 <-- AI
    UC07 <-- AI
    UC08 <-- AI

    %% Include & Extend
    UC05 -. "<<include>>" .-> UC04
    UC05 -. "<<include>>" .-> UC02
    UC06 -. "<<include>>" .-> UC02
    UC07 -. "<<extend>>" .-> UC02
```

### Ringkasan Aktor & Use Case

| Kode | Nama Use Case | Aktor Terlibat | Modul / Tool Terkait |
| :--- | :--- | :--- | :--- |
| **UC-01** | Memulai & Reset Sesi (`/start`, `/reset`) | Wisatawan, Pengelola Desa | `app/bot.py`, `reset_thread_memory()` |
| **UC-02** | Bertanya Info Wisata & Aturan Resmi (RAG PDF) | Wisatawan, AI Agent | `cari_dokumen` (ChromaDB + Sitasi) |
| **UC-03** | Cek Ketersediaan Homestay & Status Booking | Wisatawan, AI Agent | `query_data` (`homestay_kosong`, `status_booking`) |
| **UC-04** | Menghitung Estimasi Harga Kunjungan | Wisatawan, AI Agent | `hitung_harga` (PostgreSQL) |
| **UC-05** | Membuat Reservasi (Booking) Homestay & Paket | Wisatawan, AI Agent | `booking(mode='create')` + `cari_dokumen` |
| **UC-06** | Membatalkan Reservasi & Cek Refund DP | Wisatawan, AI Agent | `booking(mode='cancel')` + `cari_dokumen` |
| **UC-07** | Cek Prakiraan Cuaca & Jadwal Kegiatan | Wisatawan, AI Agent | `cek_cuaca` (Open-Meteo + `get_paket_info`) |
| **UC-08** | Melihat Rekap Booking Bulanan | Pengelola Desa, AI Agent | `query_data` (`rekap_bulanan`) |
| **UC-09** | Mengelola & Mengindeks Dokumen PDF (Ingest) | Pengelola Desa | `POST /ingest`, `app/ingest.py` |

---

## 2. Activity Diagram

Activity Diagram berikut menggambarkan alur utama **Cek Ketersediaan & Pembuatan Reservasi (Booking) Homestay via AI Agent** dengan 3 swimlane: **Wisatawan**, **Bot Telegram & Sistem**, dan **AI Agent & Tools (LangGraph)**.

```mermaid
flowchart TD
    subgraph LANE1["WISATAWAN"]
        S1(["Start"])
        W1["1. Membuka Bot Telegram & mengirim pertanyaan ketersediaan homestay"]
        W2["4. Menerima daftar homestay kosong & mengirim permintaan booking"]
        W3["10. Menerima konfirmasi kode booking, total harga & aturan DP 30%"]
        W4{"Evaluasi / Lanjut?"}
        W5["Mengubah tanggal, homestay, atau jumlah tamu"]
        W6["Mengirim pesan terima kasih / selesai"]
    end

    subgraph LANE2["BOT TELEGRAM & SISTEM"]
        B1["2. Menerima pesan teks & meneruskan chat_id sebagai thread_id"]
        B2["5. Meneruskan pesan lanjutan dengan riwayat MemorySaver"]
        B3["9. Mengirimkan balasan bersih hasil _extract_text() ke Telegram"]
        B4["Menampilkan pesan kendala / error ramah pengguna"]
        E1((("End")))
    end

    subgraph LANE3["AI AGENT & TOOLS (LANGGRAPH)"]
        A1["3. Memanggil tool query_data (homestay_kosong) di PostgreSQL"]
        A2["6. Menganalisis konteks multi-turn & memanggil tool booking (mode='create')"]
        D1{"Validasi Kapasitas & Anti-Bentrok Berhasil?"}
        A3["7. Mengunci tabel, hitung total_harga & simpan booking baru (BK-1xx)"]
        A4["8. Memanggil tool cari_dokumen (RAG PDF) untuk aturan DP 30% maks 24 jam"]
        A5["Menyusun pesan penolakan (bentrok/melebihi kapasitas) & saran alternatif"]
    end

    S1 --> W1
    W1 --> B1
    B1 --> A1
    A1 --> W2
    W2 --> B2
    B2 --> A2
    A2 --> D1

    D1 -- "Ya (Valid)" --> A3
    A3 --> A4
    A4 --> B3
    B3 --> W3
    W3 --> W4

    D1 -- "Tidak (Gagal / Bentrok)" --> A5
    A5 --> B4
    B4 --> W5
    W5 --> B2

    W4 -- "Ubah / Booking Lain" --> W5
    W4 -- "Selesai" --> W6
    W6 --> E1
```

---

## 3. Class Diagram

Class Diagram berikut memetakan struktur aktor, layanan AI Agent, dokumen RAG, layanan cuaca, serta 3 entitas utama database PostgreSQL (`homestay`, `paket_wisata`, dan `booking`) beserta atribut, method, dan kardinalitasnya.

```mermaid
classDiagram
    class Pengguna {
        -chatId: String
        -nama: String
        +mulaiSesi() void
        +resetSesi() void
        +kirimPesan(teks: String) void
    }

    class Wisatawan {
        +tanyaInformasi(query: String) String
        +cekKetersediaan(checkin: Date, checkout: Date, tamu: Integer) List
        +hitungEstimasiHarga() Integer
        +buatBooking() Dict
        +batalkanBooking(kode: String) Dict
        +cekCuaca(tanggal: String, paket: String) Dict
    }

    class PengelolaDesa {
        -role: String
        +lihatRekapBulanan(tahun: Integer, bulan: Integer) List
        +triggerIngestDokumen() Dict
    }

    class AsistenAI {
        -threadId: String
        -llmModel: String
        -referenceDate: Date
        +processMessage(userInput: String, threadId: String) String
        +cariDokumen(query: String) String
        +cekCuaca(tanggal: String, paket: String) Dict
        +resetThreadMemory(threadId: String) void
    }

    class DokumenResmi {
        -idChunk: String
        -judulDokumen: String
        -halaman: Integer
        -isiTeks: String
        +ingestDocuments() Integer
        +cariSemantik(query: String) List
    }

    class PrakiraanCuaca {
        -latitude: Float
        -longitude: Float
        -sumber: String
        +getWeatherForecast(days: Integer) Dict
    }

    class Homestay {
        -kode: String
        -nama: String
        -kapasitas: Integer
        -jumlahKamar: Integer
        -hargaPerMalam: Integer
        -fasilitas: String
        -ramahAnak: Boolean
        +cekHomestayKosong(checkin: Date, checkout: Date, jumlahTamu: Integer) List
    }

    class PaketWisata {
        -kode: String
        -nama: String
        -hargaPerOrang: Integer
        -durasiJam: Integer
        -usiaMin: Integer
        -jamMulai: Time
        -jamSelesai: Time
        -luarRuang: Boolean
        +getPaketInfo(identifier: String) Dict
    }

    class Booking {
        -kode: String
        -homestayKode: String
        -paketKode: String
        -namaTamu: String
        -tglCheckin: Date
        -tglCheckout: Date
        -jumlahTamu: Integer
        -status: String
        -totalHarga: Integer
        +hitungHarga() Integer
        +createBooking() Dict
        +cancelBooking() Dict
        +hitungPersenRefundDP() Integer
        +cekStatusBooking(kode: String) Dict
        +rekapBulanan(tahun: Integer, bulan: Integer) List
    }

    Pengguna <|-- Wisatawan
    Pengguna <|-- PengelolaDesa

    Wisatawan "1" -- "1" AsistenAI : berinteraksi
    PengelolaDesa "1" -- "1" AsistenAI : memantau
    PengelolaDesa "1" -- "1..*" DokumenResmi : mengelola
    AsistenAI "1" -- "1..*" DokumenResmi : mencari RAG
    AsistenAI "1" -- "1" PrakiraanCuaca : mengambil data
    AsistenAI "1" -- "0..*" Booking : memproses transaksi
    Homestay "1" -- "0..*" Booking : dipesan pada
    PaketWisata "0..1" -- "0..*" Booking : opsional pada
    PrakiraanCuaca "1" ..> "0..1" PaketWisata : cocokkan jam kegiatan
```

---

## 4. Use Case Scenario

Format tabel di bawah ini disusun persis mengikuti struktur komponen pada referensi (**Komponen | Deskripsi**).

### Skenario 1 — UC-05: Membuat Reservasi (Booking) Homestay & Paket Wisata via AI Agent

| Komponen | Deskripsi |
| :--- | :--- |
| **Nama Use Case** | Membuat Reservasi (Booking) Homestay & Paket Wisata via AI Agent |
| **Deskripsi Use Case** | Use case ini memungkinkan Wisatawan untuk melakukan pemesanan homestay (dengan atau tanpa paket wisata) melalui percakapan Telegram. AI Agent secara otomatis memvalidasi kapasitas dan ketersediaan tanggal pada database PostgreSQL, menghitung total biaya secara deterministik, menyimpan kode booking baru, serta menyertakan aturan pembayaran DP 30% dari dokumen resmi PDF. |
| **Aktor** | 1. Wisatawan<br>2. AI Agent (LangGraph + Gemini) |
| **Precondition** | 1. Service FastAPI, Bot Telegram, PostgreSQL, dan ChromaDB sedang aktif berjalan.<br>2. Wisatawan sudah membuka chat Bot Telegram Desa Wisata Lembah Asri (opsional: telah mengecek ketersediaan homestay pada pesan sebelumnya). |
| **Post Condition** | 1. Data reservasi baru tersimpan di tabel `booking` PostgreSQL dengan status `'booked'` dan kode urut baru (misal `BK-101`).<br>2. Wisatawan menerima konfirmasi detail booking, rincian total harga, serta pengingat pembayaran DP 30% maksimal dalam 24 jam beserta sitasi dokumen resmi.<br>3. Riwayat percakapan tersimpan di `MemorySaver` berdasarkan `thread_id` (`chat_id`). |
| **Normal Flow Of Event** | **Aksi Aktor dan Respon Sistem**<br>1. Wisatawan mengirim pesan permintaan cek ketersediaan homestay (misal: *"Tanggal 20–21 Desember 2026 ada homestay kosong untuk 5 orang?"*).<br>2. Sistem meneruskan pesan ke AI Agent menggunakan `thread_id = chat_id`, lalu AI Agent memanggil tool `query_data(homestay_kosong)` dan menampilkan daftar homestay tersedia yang diurutkan dari harga termurah.<br>3. Wisatawan mengirim pesan lanjutan untuk memesan (misal: *"Booking-kan yang paling murah atas nama Andi untuk 5 orang, tanpa paket"*).<br>4. AI Agent membaca konteks multi-turn dari `MemorySaver`, lalu memanggil tool `booking(mode='create')`.<br>5. Sistem mengunci tabel transaksi, memvalidasi `jumlah_tamu <= kapasitas` serta memastikan tidak ada bentrok tanggal dengan booking berstatus `'booked'`.<br>6. Sistem menghitung `total_harga = (jumlah_malam × harga_per_malam) + (harga_per_orang × jumlah_tamu)` dan menyimpan data ke PostgreSQL dengan kode booking baru (`BK-101`).<br>7. AI Agent memanggil tool `cari_dokumen` untuk mengambil aturan DP resmi dari ChromaDB.<br>8. Sistem mengekstrak teks respons bersih dan mengirim konfirmasi booking lengkap dengan kode booking, rincian harga, kewajiban DP 30% dalam 24 jam, dan sitasi `Sumber: <judul>, hal. <n>` ke Telegram Wisatawan. |
| **Alternative Flow Of Event** | **A1. Jumlah tamu melebihi kapasitas homestay atau tanggal sudah terisi (bentrok)**<br>5a. Pada langkah ke-5, sistem mendeteksi `jumlah_tamu > kapasitas` atau terdapat booking aktif (`status = 'booked'`) yang bertabrakan dengan rentang tanggal check-in/check-out.<br>5b. Sistem membatalkan transaksi (`rollback`) dan mengembalikan pesan error validasi ke AI Agent.<br>5c. AI Agent menyampaikan alasan penolakan dengan sopan dan menyarankan alternatif homestay lain yang tersedia; alur kembali ke langkah ke-3.<br><br>**A2. Wisatawan menanyakan paket wisata yang tidak tersedia (misal: rafting / paralayang)**<br>4a. Pada langkah ke-4, sistem tidak menemukan paket wisata tersebut di database maupun dokumen PDF.<br>4b. AI Agent menolak secara jujur tanpa mengarang (anti-halusinasi) dan menawarkan daftar paket wisata resmi yang tersedia beserta sitasinya.<br><br>**A3. Terjadi gangguan koneksi ke LLM Gemini atau Database**<br>4a. Pada langkah ke-4 atau ke-5, sistem gagal menghubungi layanan Gemini/PostgreSQL atau mengalami timeout.<br>4b. Sistem mencatat error pada log server dan menampilkan pesan kesalahan ramah pengguna di Telegram agar Wisatawan dapat mencoba kembali. |

---

### Skenario 2 — UC-06: Membatalkan Reservasi & Menghitung Pengembalian DP via AI Agent

| Komponen | Deskripsi |
| :--- | :--- |
| **Nama Use Case** | Membatalkan Reservasi & Menghitung Pengembalian DP via AI Agent |
| **Deskripsi Use Case** | Use case ini memungkinkan Wisatawan untuk membatalkan reservasi aktif melalui chat Telegram (baik menyebut kode booking secara eksplisit maupun merujuk booking sebelumnya via memori multi-turn) serta mendapatkan perhitungan persentase pengembalian DP sesuai aturan resmi Desa Wisata Lembah Asri. |
| **Aktor** | 1. Wisatawan<br>2. AI Agent (LangGraph + Gemini) |
| **Precondition** | 1. Wisatawan memiliki reservasi aktif dengan status `'booked'` di database PostgreSQL.<br>2. Service Bot Telegram, PostgreSQL, dan ChromaDB aktif berjalan. |
| **Post Condition** | 1. Status booking pada tabel `booking` berubah dari `'booked'` menjadi `'cancelled'`.<br>2. Wisatawan menerima konfirmasi pembatalan beserta persentase pengembalian DP (100%, 50%, atau 0%) yang didukung sitasi dokumen resmi. |
| **Normal Flow Of Event** | **Aksi Aktor dan Respon Sistem**<br>1. Wisatawan mengirim pesan pembatalan di Telegram (misal: *"Batalkan booking BK-101"* atau *"Batalkan booking tadi"*).<br>2. Sistem meneruskan pesan ke AI Agent dengan `thread_id = chat_id`.<br>3. AI Agent mengenali kode booking (langsung dari pesan atau dari memori percakapan `MemorySaver`), lalu memanggil tool `booking(mode='cancel')`.<br>4. Sistem memvalidasi keberadaan kode booking dan memastikan statusnya masih `'booked'`.<br>5. Sistem mengubah status booking menjadi `'cancelled'` di PostgreSQL dan menghitung selisih hari antara `tgl_checkin` dengan tanggal acuan (`REFERENCE_DATE = 2026-11-17`) untuk menentukan pengembalian DP (`>= 7 hari: 100%`, `3–6 hari: 50%`, `< 3 hari: 0%`).<br>6. AI Agent memanggil tool `cari_dokumen` untuk mengambil aturan pembatalan resmi dari dokumen PDF.<br>7. Sistem mengirimkan konfirmasi pembatalan, nominal/persentase pengembalian DP, serta sitasi `Sumber: <judul>, hal. <n>` ke Telegram Wisatawan. |
| **Alternative Flow Of Event** | **A1. Kode booking tidak ditemukan atau status sudah dibatalkan (`'cancelled'`)**<br>4a. Pada langkah ke-4, sistem mendeteksi kode booking tidak terdaftar atau statusnya sudah `'cancelled'`.<br>4b. Sistem mengembalikan informasi kegagalan pembatalan ke AI Agent tanpa mengubah data.<br>4c. AI Agent menginformasikan kepada Wisatawan bahwa booking tidak ditemukan atau sudah dibatalkan sebelumnya. |
