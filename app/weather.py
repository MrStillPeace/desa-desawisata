"""Klien Open-Meteo untuk DesaWisata Guide.

Diturunkan dari file referensi resmi `contoh_open_meteo.py`:
- Konstanta, kode cuaca WMO, `ambil_prakiraan_per_jam`, `filter_jam_kegiatan`, `ringkas`
  dipertahankan sesuai referensi.
- Ditambah logika "TUGAS TIM" (wajib a-c, opsional d-g) di `cek_cuaca_kegiatan`
  yang dibungkus menjadi tool LangGraph `cek_cuaca` di `app/tools.py`.

API: Open-Meteo Forecast API (https://api.open-meteo.com/v1/forecast), tanpa API key.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
from typing import Any, Callable, Dict, List, Optional

import requests

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 1. Konstanta (sesuai contoh_open_meteo.py)
# ---------------------------------------------------------------------------
URL = "https://api.open-meteo.com/v1/forecast"
LAT, LON = -6.83, 107.62      # koordinat Desa Wisata Lembah Asri (Dok 1 bagian 2)
TZ = "Asia/Jakarta"           # supaya jam di respons sudah dalam WIB
BATAS_HARI = 15               # forecast maksimal 16 hari = hari ini + 15 hari ke depan
SUMBER = "Open-Meteo Forecast API"

# Aturan Dok 2: peluang hujan >= 70% pada kegiatan luar ruang -> sarankan pindah jadwal
AMBANG_HUJAN_PERSEN = 70

# Kode paket Trekking Curug Lembah yang ditutup 1 Desember - 28 Februari (Dok 2)
KODE_TREKKING = "PK03"
BULAN_TUTUP_TREKKING = {12, 1, 2}

# Jam default jika pengguna tidak menyebut paket (rentang siang hari wisata)
JAM_DEFAULT_MULAI = "07:00"
JAM_DEFAULT_SELESAI = "17:00"

# Kode cuaca WMO yang dikembalikan di kolom "weather_code".
WMO = {
    0: "cerah", 1: "cerah berawan", 2: "berawan sebagian", 3: "mendung",
    45: "berkabut", 48: "berkabut",
    51: "gerimis ringan", 53: "gerimis", 55: "gerimis lebat",
    61: "hujan ringan", 63: "hujan sedang", 65: "hujan lebat",
    80: "hujan lokal ringan", 81: "hujan lokal sedang", 82: "hujan lokal sangat lebat",
    95: "badai petir", 96: "badai petir dan hujan es", 99: "badai petir dan hujan es",
}

# Data paket cadangan (sama dengan paket_wisata.csv / seed.sql) dipakai hanya jika
# database tidak dapat dihubungi, agar fitur cuaca tetap berjalan.
PAKET_FALLBACK: Dict[str, Dict[str, Any]] = {
    "PK01": {"kode": "PK01", "nama": "Jelajah Sawah", "jam_mulai": "07:00", "jam_selesai": "10:00", "luar_ruang": True},
    "PK02": {"kode": "PK02", "nama": "Belajar Membatik", "jam_mulai": "09:00", "jam_selesai": "11:00", "luar_ruang": False},
    "PK03": {"kode": "PK03", "nama": "Trekking Curug Lembah", "jam_mulai": "07:00", "jam_selesai": "11:00", "luar_ruang": True},
    "PK04": {"kode": "PK04", "nama": "Kelas Masak Kuliner Desa", "jam_mulai": "10:00", "jam_selesai": "13:00", "luar_ruang": False},
    "PK05": {"kode": "PK05", "nama": "Susur Sungai (Tubing)", "jam_mulai": "13:00", "jam_selesai": "15:00", "luar_ruang": True},
}


# ---------------------------------------------------------------------------
# 2. Memanggil API (sesuai contoh_open_meteo.py)
# ---------------------------------------------------------------------------
def ambil_prakiraan_per_jam(tanggal: dt.date, timeout: int = 10) -> List[Dict[str, Any]]:
    """Ambil prakiraan per jam (00:00-23:00 WIB) untuk SATU tanggal."""
    params = {
        "latitude": LAT,
        "longitude": LON,
        "hourly": "temperature_2m,precipitation_probability,precipitation,weather_code",
        "timezone": TZ,
        "start_date": tanggal.isoformat(),
        "end_date": tanggal.isoformat(),
    }
    resp = requests.get(URL, params=params, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()

    h = data["hourly"]
    hasil = []
    for i, waktu in enumerate(h["time"]):
        kode = h["weather_code"][i]
        hasil.append({
            "jam": waktu[11:16],                       # "2026-11-21T13:00" -> "13:00"
            "suhu_c": h["temperature_2m"][i],
            "peluang_hujan": h["precipitation_probability"][i],   # bisa None
            "curah_mm": h["precipitation"][i],
            "kondisi": WMO.get(kode, f"kode cuaca {kode}"),
        })
    return hasil


# ---------------------------------------------------------------------------
# 3. Memilih jam kegiatan dan meringkas (sesuai contoh_open_meteo.py)
# ---------------------------------------------------------------------------
def filter_jam_kegiatan(per_jam: List[Dict[str, Any]], jam_mulai: str, jam_selesai: str) -> List[Dict[str, Any]]:
    """Ambil jam mulai s.d. SEBELUM jam selesai (Tubing 13:00-15:00 -> 13:00 & 14:00)."""
    return [x for x in per_jam if jam_mulai <= x["jam"] < jam_selesai]


def ringkas(jam_kegiatan: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Ringkasan untuk dipakai agent saat menyusun jawaban."""
    peluang = [x["peluang_hujan"] for x in jam_kegiatan if x["peluang_hujan"] is not None]
    suhu = [x["suhu_c"] for x in jam_kegiatan if x["suhu_c"] is not None]
    return {
        "peluang_hujan_maks": max(peluang) if peluang else None,
        "suhu_min": min(suhu) if suhu else None,
        "suhu_maks": max(suhu) if suhu else None,
        "per_jam": jam_kegiatan,
        "sumber": SUMBER,
    }


# ---------------------------------------------------------------------------
# 4. Helper TUGAS TIM
# ---------------------------------------------------------------------------
def get_hari_ini() -> dt.date:
    """Tanggal "hari ini" sistem: REFERENCE_DATE dari .env (default tanggal lokal)."""
    raw = (os.getenv("REFERENCE_DATE") or "").strip()
    if raw:
        try:
            return dt.date.fromisoformat(raw)
        except ValueError:
            logger.warning("REFERENCE_DATE '%s' tidak valid, memakai tanggal hari ini.", raw)
    return dt.date.today()


def parse_tanggal(nilai: str, hari_ini: Optional[dt.date] = None) -> dt.date:
    """Parsing 'YYYY-MM-DD' atau kata relatif 'hari ini' / 'besok' / 'lusa'."""
    hari_ini = hari_ini or get_hari_ini()
    teks = (nilai or "").strip().lower().replace("_", " ")
    relatif = {"": 0, "hari ini": 0, "sekarang": 0, "besok": 1, "lusa": 2}
    if teks in relatif:
        return hari_ini + dt.timedelta(days=relatif[teks])
    try:
        return dt.date.fromisoformat(teks)
    except ValueError as exc:
        raise ValueError(
            f"Format tanggal '{nilai}' tidak dikenali. Gunakan format YYYY-MM-DD (contoh 2026-11-21)."
        ) from exc


def _format_angka(nilai: Any, satuan: str) -> str:
    return "-" if nilai is None else f"{nilai}{satuan}"


def susun_jawaban(
    tanggal: dt.date,
    label_kegiatan: str,
    jam_mulai: str,
    jam_selesai: str,
    ringkasan: Dict[str, Any],
    saran: Optional[str] = None,
) -> str:
    """Wajib (c): susun jawaban per jam (suhu, peluang hujan, kondisi) + sebut Open-Meteo."""
    baris = [f"Prakiraan cuaca {label_kegiatan} pada {tanggal.isoformat()} ({jam_mulai}-{jam_selesai} WIB):"]
    for x in ringkasan["per_jam"]:
        baris.append(
            f"- {x['jam']} WIB: {_format_angka(x['suhu_c'], '°C')}, "
            f"peluang hujan {_format_angka(x['peluang_hujan'], '%')}, {x['kondisi']}"
        )
    baris.append(
        f"Peluang hujan tertinggi: {_format_angka(ringkasan['peluang_hujan_maks'], '%')}; "
        f"suhu {_format_angka(ringkasan['suhu_min'], '°C')} - {_format_angka(ringkasan['suhu_maks'], '°C')}."
    )
    if saran:
        baris.append(saran)
    baris.append(f"Sumber: {SUMBER} (open-meteo.com)")
    return "\n".join(baris)


# ---------------------------------------------------------------------------
# 5. Logika utama tool cek_cuaca
# ---------------------------------------------------------------------------
def cek_cuaca_kegiatan(
    tanggal: str,
    paket: Optional[str] = None,
    paket_lookup: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None,
    fetcher: Callable[[dt.date], List[Dict[str, Any]]] = ambil_prakiraan_per_jam,
    hari_ini: Optional[dt.date] = None,
) -> Dict[str, Any]:
    """Cek cuaca Open-Meteo untuk tanggal kunjungan dan (opsional) jam kegiatan paket.

    Mengembalikan dict dengan kunci `status` ('ok' | 'ditolak' | 'error'),
    `jawaban` (teks siap pakai untuk agent) dan data terstruktur pendukung.
    """
    hari_ini = hari_ini or get_hari_ini()

    # Parsing tanggal
    try:
        tgl = parse_tanggal(tanggal, hari_ini)
    except ValueError as err:
        return {"status": "ditolak", "alasan": "format_tanggal", "jawaban": str(err), "sumber": SUMBER}

    # Wajib (a): ambil jam_mulai & jam_selesai paket dari tabel paket_wisata
    info_paket: Optional[Dict[str, Any]] = None
    if paket and paket.strip():
        if paket_lookup is not None:
            try:
                info_paket = paket_lookup(paket)
            except Exception as err:  # DB tidak tersedia -> pakai data cadangan
                logger.warning("Lookup paket ke database gagal (%s), memakai data cadangan.", err)
                info_paket = _cari_paket_fallback(paket)
        else:
            info_paket = _cari_paket_fallback(paket)

        if not info_paket:
            daftar = ", ".join(p["nama"] for p in PAKET_FALLBACK.values())
            return {
                "status": "ditolak",
                "alasan": "paket_tidak_ditemukan",
                "jawaban": (
                    f"Paket '{paket}' tidak tersedia di Desa Wisata Lembah Asri. "
                    f"Paket yang tersedia: {daftar}."
                ),
                "sumber": SUMBER,
            }

    kode_paket = (info_paket or {}).get("kode")
    nama_paket = (info_paket or {}).get("nama")
    luar_ruang = bool((info_paket or {}).get("luar_ruang", True))
    jam_mulai = str((info_paket or {}).get("jam_mulai") or JAM_DEFAULT_MULAI)[:5]
    jam_selesai = str((info_paket or {}).get("jam_selesai") or JAM_DEFAULT_SELESAI)[:5]
    label = f"kegiatan {nama_paket}" if nama_paket else "di Desa Wisata Lembah Asri"

    dasar = {
        "tanggal": tgl.isoformat(),
        "paket": {"kode": kode_paket, "nama": nama_paket, "jam_mulai": jam_mulai,
                  "jam_selesai": jam_selesai, "luar_ruang": luar_ruang} if info_paket else None,
        "lokasi": {"nama": "Desa Wisata Lembah Asri", "latitude": LAT, "longitude": LON},
        "sumber": SUMBER,
    }

    # Opsional (e): tolak Trekking (PK03) pada 1 Des - 28/29 Feb TANPA memanggil API
    if kode_paket == KODE_TREKKING and tgl.month in BULAN_TUTUP_TREKKING:
        return {
            **dasar,
            "status": "ditolak",
            "alasan": "trekking_ditutup",
            "jawaban": (
                f"Trekking Curug Lembah tidak dapat diikuti pada {tgl.isoformat()} karena jalur "
                "ditutup setiap 1 Desember - 28 Februari (musim hujan). Silakan pilih paket lain "
                "seperti Jelajah Sawah, Belajar Membatik, atau Kelas Masak Kuliner Desa."
            ),
        }

    # Opsional (d): tolak tanggal lewat atau di luar jangkauan forecast (hari ini + 15 hari)
    batas = hari_ini + dt.timedelta(days=BATAS_HARI)
    if tgl < hari_ini:
        return {
            **dasar,
            "status": "ditolak",
            "alasan": "tanggal_lewat",
            "jawaban": f"Tanggal {tgl.isoformat()} sudah lewat (hari ini {hari_ini.isoformat()}), "
                       "jadi prakiraan cuaca tidak tersedia.",
        }
    if tgl > batas:
        return {
            **dasar,
            "status": "ditolak",
            "alasan": "di_luar_jangkauan",
            "jawaban": f"Prakiraan Open-Meteo hanya tersedia sampai {BATAS_HARI} hari ke depan "
                       f"(maksimal {batas.isoformat()}). Silakan cek kembali mendekati tanggal kunjungan.",
        }

    # Wajib (b) + Opsional (g): panggil API dengan penanganan error yang sopan
    try:
        per_jam = fetcher(tgl)
    except requests.Timeout:
        return {**dasar, "status": "error", "alasan": "timeout",
                "jawaban": "Mohon maaf, layanan cuaca Open-Meteo sedang lambat merespons. "
                           "Silakan coba beberapa saat lagi."}
    except requests.HTTPError as err:
        kode_http = getattr(err.response, "status_code", None)
        return {**dasar, "status": "error", "alasan": f"http_{kode_http}",
                "jawaban": "Mohon maaf, data prakiraan cuaca Open-Meteo untuk tanggal tersebut "
                           "belum dapat diambil. Silakan coba tanggal lain atau beberapa saat lagi."}
    except (requests.RequestException, KeyError, ValueError) as err:
        logger.error("Gagal mengambil data Open-Meteo: %s", err)
        return {**dasar, "status": "error", "alasan": "koneksi",
                "jawaban": "Mohon maaf, layanan cuaca Open-Meteo sedang tidak dapat dihubungi. "
                           "Silakan coba beberapa saat lagi."}

    jam_kegiatan = filter_jam_kegiatan(per_jam, jam_mulai, jam_selesai)
    if not jam_kegiatan:
        return {**dasar, "status": "error", "alasan": "data_kosong",
                "jawaban": "Mohon maaf, data prakiraan per jam untuk rentang kegiatan tersebut kosong."}

    hasil = ringkas(jam_kegiatan)

    # Opsional (f): aturan Dok 2 -> peluang hujan >= 70% pada paket luar ruang -> sarankan pindah
    saran = None
    sarankan_pindah = False
    pmaks = hasil["peluang_hujan_maks"]
    if info_paket and luar_ruang and pmaks is not None and pmaks >= AMBANG_HUJAN_PERSEN:
        sarankan_pindah = True
        saran = (
            f"Peluang hujan mencapai {pmaks}% (>= {AMBANG_HUJAN_PERSEN}%) untuk kegiatan luar ruang. "
            "Sesuai aturan pengelola, disarankan memindahkan jadwal ke tanggal/jam lain "
            "atau memilih paket dalam ruang (Belajar Membatik / Kelas Masak Kuliner Desa)."
        )

    return {
        **dasar,
        "status": "ok",
        **hasil,
        "sarankan_pindah": sarankan_pindah,
        "jawaban": susun_jawaban(tgl, label, jam_mulai, jam_selesai, hasil, saran),
    }


def _cari_paket_fallback(paket: str) -> Optional[Dict[str, Any]]:
    """Cari paket di data cadangan berdasarkan kode atau potongan nama."""
    q = paket.strip().lower()
    for kode, info in PAKET_FALLBACK.items():
        if q == kode.lower() or q == info["nama"].lower() or q in info["nama"].lower():
            return dict(info)
    return None


# ---------------------------------------------------------------------------
# 6. Coba jalankan
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    besok = dt.date.today() + dt.timedelta(days=1)
    hasil_cek = cek_cuaca_kegiatan(besok.isoformat(), "PK05", hari_ini=dt.date.today())
    print(hasil_cek["jawaban"])
