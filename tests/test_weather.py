"""Unit test modul cuaca (app/weather.py) tanpa memanggil jaringan maupun database."""

import datetime as dt
import os
import sys

import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.weather import (  # noqa: E402
    PAKET_FALLBACK,
    cek_cuaca_kegiatan,
    filter_jam_kegiatan,
    ringkas,
)

HARI_INI = dt.date(2026, 11, 17)


def _fake_per_jam(peluang: int = 40):
    return [
        {"jam": f"{j:02d}:00", "suhu_c": 20.0 + j / 10, "peluang_hujan": peluang,
         "curah_mm": 0.0, "kondisi": "berawan sebagian"}
        for j in range(24)
    ]


def _lookup(paket):
    q = paket.lower()
    for info in PAKET_FALLBACK.values():
        if q in (info["kode"].lower(), info["nama"].lower()) or q in info["nama"].lower():
            return dict(info)
    return None


def test_filter_jam_tubing():
    hasil = filter_jam_kegiatan(_fake_per_jam(), "13:00", "15:00")
    assert [x["jam"] for x in hasil] == ["13:00", "14:00"]


def test_ringkas_kosong_aman():
    r = ringkas([])
    assert r["suhu_min"] is None and r["peluang_hujan_maks"] is None


def test_q10_tubing_per_jam_dan_sumber():
    dipanggil = []

    def fetcher(tgl):
        dipanggil.append(tgl)
        return _fake_per_jam(40)

    res = cek_cuaca_kegiatan("2026-11-21", "Tubing", paket_lookup=_lookup, fetcher=fetcher, hari_ini=HARI_INI)
    assert res["status"] == "ok"
    assert dipanggil == [dt.date(2026, 11, 21)]
    assert [x["jam"] for x in res["per_jam"]] == ["13:00", "14:00"]
    assert "13:00" in res["jawaban"] and "14:00" in res["jawaban"]
    assert "Open-Meteo" in res["jawaban"]
    assert res["sarankan_pindah"] is False


def test_trekking_desember_ditolak_tanpa_api():
    def fetcher(_):
        raise AssertionError("API tidak boleh dipanggil")

    res = cek_cuaca_kegiatan("2026-12-20", "PK03", paket_lookup=_lookup, fetcher=fetcher,
                             hari_ini=dt.date(2026, 12, 10))
    assert res["status"] == "ditolak" and res["alasan"] == "trekking_ditutup"


def test_tanggal_lewat_dan_terlalu_jauh():
    res = cek_cuaca_kegiatan("2026-11-10", "PK01", paket_lookup=_lookup, fetcher=lambda _: _fake_per_jam(), hari_ini=HARI_INI)
    assert res["alasan"] == "tanggal_lewat"
    res = cek_cuaca_kegiatan("2026-12-05", "PK01", paket_lookup=_lookup, fetcher=lambda _: _fake_per_jam(), hari_ini=HARI_INI)
    assert res["alasan"] == "di_luar_jangkauan"


def test_hujan_tinggi_luar_ruang_sarankan_pindah():
    res = cek_cuaca_kegiatan("2026-11-21", "PK05", paket_lookup=_lookup,
                             fetcher=lambda _: _fake_per_jam(80), hari_ini=HARI_INI)
    assert res["sarankan_pindah"] is True


def test_hujan_tinggi_dalam_ruang_tidak_disarankan_pindah():
    res = cek_cuaca_kegiatan("2026-11-21", "Belajar Membatik", paket_lookup=_lookup,
                             fetcher=lambda _: _fake_per_jam(80), hari_ini=HARI_INI)
    assert res["sarankan_pindah"] is False


def test_timeout_dan_http_error_sopan():
    def timeout(_):
        raise requests.Timeout()

    def http_error(_):
        raise requests.HTTPError(response=None)

    res = cek_cuaca_kegiatan("2026-11-21", "PK05", paket_lookup=_lookup, fetcher=timeout, hari_ini=HARI_INI)
    assert res["status"] == "error" and res["alasan"] == "timeout"
    res = cek_cuaca_kegiatan("2026-11-21", "PK05", paket_lookup=_lookup, fetcher=http_error, hari_ini=HARI_INI)
    assert res["status"] == "error" and res["alasan"].startswith("http")


def test_paket_tidak_ada_dan_db_mati_fallback():
    res = cek_cuaca_kegiatan("2026-11-21", "Rafting", paket_lookup=_lookup, fetcher=lambda _: _fake_per_jam(), hari_ini=HARI_INI)
    assert res["alasan"] == "paket_tidak_ditemukan"

    def db_mati(_):
        raise ConnectionError("db down")

    res = cek_cuaca_kegiatan("2026-11-21", "Tubing", paket_lookup=db_mati, fetcher=lambda _: _fake_per_jam(), hari_ini=HARI_INI)
    assert res["status"] == "ok" and res["paket"]["kode"] == "PK05"


def test_tanpa_paket_dan_kata_besok():
    res = cek_cuaca_kegiatan("besok", None, fetcher=lambda _: _fake_per_jam(), hari_ini=HARI_INI)
    assert res["status"] == "ok" and res["tanggal"] == "2026-11-18"
    assert res["per_jam"][0]["jam"] == "07:00"


if __name__ == "__main__":
    # Bisa dijalankan tanpa pytest: python -m tests.test_weather
    tests = [obj for name, obj in sorted(globals().items()) if name.startswith("test_") and callable(obj)]
    for fn in tests:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"\n{len(tests)} tes cuaca lulus.")
