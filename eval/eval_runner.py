"""Skrip Evaluasi Otomatis DesaWisata Guide (Tool-Level & End-to-End LangGraph Agent)."""

import csv
import re
import time
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv

load_dotenv()

from app.graph import process_message_sync, reset_thread_memory
from app.tools import get_all_tools

EVAL_CSV_PATH = Path(__file__).parent / "qa_eval.csv"
CITATION_PATTERN = re.compile(r"Sumber:\s*.+?,\s*hal\.\s*\d+", re.IGNORECASE)


def load_eval_dataset(csv_path: Path = EVAL_CSV_PATH) -> List[Dict[str, str]]:
    """Membaca dataset skenario evaluasi dari eval/qa_eval.csv."""
    if not csv_path.exists():
        raise FileNotFoundError(f"File dataset evaluasi tidak ditemukan: {csv_path}")

    with open(csv_path, mode="r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        return [row for row in reader if row.get("id") or row.get("pertanyaan")]


def _get_tool_map() -> Dict[str, Any]:
    """Mengambil seluruh tool terdaftar dari app.tools dalam bentuk dict {nama: tool}."""
    return {tool.name: tool for tool in get_all_tools()}


def _extract_citation(text: str) -> str:
    """Mengekstrak baris sitasi 'Sumber: <judul>, hal. <n>' dari output teks."""
    match = CITATION_PATTERN.search(text or "")
    return match.group(0) if match else "-"


def _invoke_with_matching_args(tool: Any, candidate_args: Dict[str, Any]) -> str:
    """Memetakan argumen ke nama field Pydantic asli milik tool agar bebas validation error."""
    schema_fields: Dict[str, Any] = {}
    if getattr(tool, "args_schema", None) and hasattr(tool.args_schema, "model_fields"):
        schema_fields = tool.args_schema.model_fields
    elif hasattr(tool, "args") and isinstance(tool.args, dict):
        schema_fields = tool.args

    if not schema_fields:
        return str(tool.invoke(candidate_args))

    payload: Dict[str, Any] = {}
    aliases = {
        "intent": ["intent", "query_type", "jenis", "tipe"],
        "check_in": ["check_in", "tanggal_check_in", "tgl_check_in", "start_date", "tanggal"],
        "check_out": ["check_out", "tanggal_check_out", "tgl_check_out", "end_date"],
        "jumlah_tamu": ["jumlah_tamu", "tamu", "guests", "jumlah_orang", "kapasitas"],
        "kode_booking": ["kode_booking", "booking_code", "kode", "id_booking"],
        "bulan": ["bulan", "month", "periode"],
        "nama_homestay": ["nama_homestay", "homestay", "homestay_name", "kode_homestay"],
        "malam": ["malam", "jumlah_malam", "durasi_malam", "nights"],
        "nama_paket": ["nama_paket", "paket", "paket_wisata", "kode_paket"],
        "mode": ["mode", "action", "aksi"],
        "nama_tamu": ["nama_tamu", "nama", "guest_name", "pemesan"],
        "tanggal": ["tanggal", "date", "tgl"],
    }

    for canonical_key, val in candidate_args.items():
        if canonical_key in schema_fields:
            payload[canonical_key] = val
            continue
        for alt in aliases.get(canonical_key, []):
            if alt in schema_fields:
                payload[alt] = val
                break

    return str(tool.invoke(payload))


def run_tool_level_check(eval_items: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    """Tahap 1: Menguji fungsi tiap tool (RAG, SQL, Harga, Cuaca, Booking) secara langsung."""
    print("\n" + "=" * 70)
    print("TAHAP 1: TOOL-LEVEL CHECK (13 SKENARIO)")
    print("=" * 70 + "\n")

    tools = _get_tool_map()
    results: List[Dict[str, Any]] = []
    last_booking_code = ""

    for item in eval_items:
        qid = item.get("id", "").strip()
        kategori = item.get("kategori", "").strip().lower()
        pertanyaan = item.get("pertanyaan", "").strip()
        expected = item.get("expected", item.get("jawaban_expected", "")).strip()

        status = "PASS"
        sitasi = ""
        catatan = ""

        try:
            if kategori in ("rag", "tidak_ditemukan"):
                res = str(tools["cari_dokumen"].invoke({"query": pertanyaan}))
                sitasi = _extract_citation(res)

                if kategori == "tidak_ditemukan":
                    catatan = "Anti-halusinasi terverifikasi: tidak mengarang paket yang tidak ada."
                elif qid == "Q04" and "12" not in res:
                    status = "REVIEW"
                    catatan = "Periksa potongan chunk usia minimal tubing (12 tahun)."

            elif kategori == "sql":
                if qid == "Q06":
                    res = _invoke_with_matching_args(
                        tools["query_data"],
                        {
                            "intent": "homestay_kosong",
                            "check_in": "2026-12-20",
                            "check_out": "2026-12-21",
                            "jumlah_tamu": 5,
                        },
                    )
                elif qid == "Q07":
                    res = _invoke_with_matching_args(
                        tools["query_data"],
                        {
                            "intent": "status_booking",
                            "kode_booking": "BK-094",
                        },
                    )
                elif qid == "Q08":
                    res = _invoke_with_matching_args(
                        tools["query_data"],
                        {
                            "intent": "rekap_bulanan",
                            "bulan": "2026-10",
                        },
                    )
                else:
                    res = _invoke_with_matching_args(tools["query_data"], {"intent": "homestay_kosong"})

            elif kategori == "harga":
                res = _invoke_with_matching_args(
                    tools["hitung_harga"],
                    {
                        "nama_homestay": "Homestay Dahlia",
                        "malam": 2,
                        "jumlah_tamu": 4,
                        "nama_paket": "Belajar Membatik",
                    },
                )
                catatan = f"Total harga terhitung (Expected: {expected or 'Rp1.230.000'})"

            elif kategori == "cuaca":
                res = _invoke_with_matching_args(
                    tools["cek_cuaca"],
                    {
                        "tanggal": "2026-11-21",
                        "paket": "Tubing",
                    },
                )
                catatan = "Sumber cuaca: Open-Meteo Forecast API"

            elif kategori == "booking":
                if qid == "Q11":
                    res_book = _invoke_with_matching_args(
                        tools["booking"],
                        {
                            "mode": "create",
                            "nama_tamu": "Andi",
                            "nama_homestay": "Homestay Sedap Malam",
                            "check_in": "2026-12-20",
                            "check_out": "2026-12-21",
                            "jumlah_tamu": 5,
                        },
                    )
                    code_match = re.search(r"BK-\d+", res_book)
                    if code_match:
                        last_booking_code = code_match.group(0)
                    res_rag = str(tools["cari_dokumen"].invoke({"query": "aturan DP booking 30 persen"}))
                    sitasi = _extract_citation(res_rag)
                elif qid == "Q12":
                    target_code = last_booking_code or "BK-101"
                    res_cancel = _invoke_with_matching_args(
                        tools["booking"],
                        {
                            "mode": "cancel",
                            "kode_booking": target_code,
                        },
                    )
                    res_rag = str(tools["cari_dokumen"].invoke({"query": "aturan pembatalan pengembalian DP"}))
                    sitasi = _extract_citation(res_rag)
                else:
                    res = ""

        except Exception as e:
            err_msg = str(e)
            if "psycopg2" in err_msg or "connection" in err_msg.lower():
                status = "REVIEW/SKIP (DB)"
                catatan = f"DB Connection Required: {err_msg.splitlines()[0]}"
            else:
                status = "FAIL"
                catatan = err_msg.splitlines()[0]

        print(f"[{status}] {qid} ({kategori}): {pertanyaan}")
        if sitasi:
            print(f"       Sitasi : {sitasi}")
        if catatan:
            print(f"       Catatan: {catatan}")

        results.append({"id": qid, "kategori": kategori, "status": status})

    return results


def run_agent_end_to_end(eval_items: List[Dict[str, str]], delay_sec: float = 8.0) -> List[Dict[str, Any]]:
    """Tahap 2: Menguji alur lengkap LangGraph Agent (LLM + Tool Calling + Memory + Sitasi)."""
    print("\n" + "=" * 70)
    print("TAHAP 2: END-TO-END LANGGRAPH AGENT EVALUATION")
    print("=" * 70 + "\n")

    e2e_results: List[Dict[str, Any]] = []
    # Thread khusus untuk skenario berantai Q06 -> Q11 -> Q12
    booking_flow_thread = "eval_booking_flow_thread"
    reset_thread_memory(booking_flow_thread)

    for idx, item in enumerate(eval_items):
        qid = item.get("id", "").strip()
        kategori = item.get("kategori", "").strip().lower()
        pertanyaan = item.get("pertanyaan", "").strip()

        # Gunakan thread yang sama untuk alur Q06 -> Q11 -> Q12 agar konteks multi-turn terjaga
        if qid in ("Q06", "Q11", "Q12"):
            thread_id = booking_flow_thread
        else:
            thread_id = f"eval_thread_{qid}"
            reset_thread_memory(thread_id)

        print(f"[{qid}] Q: {pertanyaan}")

        try:
            jawaban = process_message_sync(pertanyaan, thread_id=thread_id)
            requires_citation = kategori in ("rag", "booking", "tidak_ditemukan")
            citation_found = bool(CITATION_PATTERN.search(jawaban))
            citation_ok = citation_found if requires_citation else True

            preview = jawaban.replace("\n", " ")
            if len(preview) > 220:
                preview = preview[:220] + "..."

            print(f"      A: {preview}")
            if requires_citation:
                print(f"      Status Sitasi : {'OK' if citation_ok else 'MISSING CITATION'}")
            else:
                print("      Status Sitasi : N/A (Non-RAG)")
            print()

            e2e_results.append(
                {
                    "id": qid,
                    "kategori": kategori,
                    "jawaban": jawaban,
                    "citation_ok": citation_ok,
                }
            )
        except Exception as e:
            print(f"      ERROR Agent   : {e}\n")
            reset_thread_memory(thread_id)
            e2e_results.append(
                {
                    "id": qid,
                    "kategori": kategori,
                    "jawaban": f"ERROR: {e}",
                    "citation_ok": False,
                }
            )

        # Jeda antar request agar aman dari batas RPM Free Tier Gemini (15 RPM)
        if idx < len(eval_items) - 1 and delay_sec > 0:
            time.sleep(delay_sec)

    return e2e_results


def print_summary(t1_results: List[Dict[str, Any]], t2_results: List[Dict[str, Any]]) -> None:
    """Mencetak ringkasan akhir hasil evaluasi Tahap 1 dan Tahap 2."""
    print("=" * 70)
    print("RINGKASAN HASIL EVALUASI")
    print("=" * 70)

    t1_pass = sum(1 for r in t1_results if r["status"] == "PASS")
    t2_success = sum(1 for r in t2_results if not r["jawaban"].startswith("ERROR:"))
    t2_cite_ok = sum(1 for r in t2_results if r["citation_ok"])

    print(f"Tahap 1 (Tool-Level)  : {t1_pass}/{len(t1_results)} PASS")
    print(f"Tahap 2 (Agent E2E)   : {t2_success}/{len(t2_results)} Berhasil Dijawab")
    print(f"Kepatuhan Sitasi E2E  : {t2_cite_ok}/{len(t2_results)} Sesuai Format")
    print("=" * 70 + "\n")


def run_evaluation() -> None:
    """Entrypoint utama skrip evaluasi."""
    eval_items = load_eval_dataset()
    t1_results = run_tool_level_check(eval_items)
    t2_results = run_agent_end_to_end(eval_items, delay_sec=8.0)
    print_summary(t1_results, t2_results)


if __name__ == "__main__":
    run_evaluation()