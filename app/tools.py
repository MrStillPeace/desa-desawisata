"""Kumpulan tools untuk Agent DesaWisata Guide: RAG, Database, Cuaca, dan Transaksional."""

from typing import Any, Dict, List, Optional, Set
import os
import logging
import chromadb
from langchain_core.tools import tool

from app.ingest import get_embedding_function, ingest_documents
from app.weather import cek_cuaca_kegiatan
from app.db_tools import (
    query_data,
    hitung_harga,
    booking,
    get_paket_info,
)

logger = logging.getLogger(__name__)

# Daftar kata kunci entitas untuk augmentasi pencarian RAG
ENTITY_KEYWORDS = [
    "jelajah sawah", "membatik", "belajar membatik", "trekking", "curug lembah",
    "tubing", "susur sungai", "kelas masak", "kuliner desa", "pembatalan", "dp",
    "uang muka", "atm", "qris", "air panas", "ramah anak", "drone", "alkohol",
    "hewan peliharaan", "etika", "fasilitas", "kontak", "stasiun wanasari",
    "homestay", "dahlia", "melati", "kenanga", "anggrek", "teratai", "mawar",
    "sedap malam", "flamboyan"
]


def _get_vector_collection(
    chroma_path: Optional[str] = None,
    collection_name: str = "lembah_asri_docs",
):
    """Mengambil atau menginisialisasi collection ChromaDB untuk dokumen Desa Wisata."""
    target_path = chroma_path or os.getenv("CHROMA_PATH", "data/chroma")
    client = chromadb.PersistentClient(path=target_path)
    ef = get_embedding_function()
    collection = client.get_or_create_collection(name=collection_name, embedding_function=ef)

    # Auto-ingest jika collection masih kosong
    if collection.count() == 0:
        logger.info("ChromaDB collection kosong. Menjalankan auto-ingest...")
        ingest_documents(chroma_path=target_path, collection_name=collection_name)

    return collection


@tool
def cari_dokumen(query: str) -> str:
    """
    Mencari informasi dokumen/brosur resmi Desa Wisata Lembah Asri menggunakan RAG (ChromaDB).
    Gunakan tool ini untuk menjawab pertanyaan seputar aturan berkunjung, booking & pembatalan,
    profil desa, paket wisata, etika, fasilitas umum, dan FAQ.
    """
    try:
        collection = _get_vector_collection()
        q_lower = query.lower()

        # Augmentasi kata kunci entitas jika terdeteksi dalam query
        matched_kws = [kw for kw in ENTITY_KEYWORDS if kw in q_lower]
        query_texts = [query]
        if matched_kws:
            query_texts.append(" ".join(matched_kws))

        results = collection.query(
            query_texts=query_texts,
            n_results=4,
        )

        all_ids = results.get("ids", [])
        all_docs = results.get("documents", [])
        all_metas = results.get("metadatas", [])

        seen_ids: Set[str] = set()
        formatted_chunks: List[str] = []

        for sub_ids, sub_docs, sub_metas in zip(all_ids, all_docs, all_metas):
            for cid, doc, meta in zip(sub_ids, sub_docs, sub_metas):
                if cid not in seen_ids:
                    seen_ids.add(cid)
                    judul = meta.get("judul", "Dokumen Resmi")
                    halaman = meta.get("halaman", 1)
                    formatted_chunks.append(
                        f"--- [Dokumen: {judul}, hal. {halaman}] ---\n{doc.strip()}"
                    )

        if not formatted_chunks:
            return (
                "Informasi tidak ditemukan dalam dokumen resmi Desa Wisata Lembah Asri. "
                "Jawab secara jujur bahwa informasi tersebut tidak tersedia tanpa mengarang."
            )

        return "\n\n".join(formatted_chunks)
    except Exception as err:
        logger.error(f"Error saat mencari dokumen RAG: {err}", exc_info=True)
        return f"Terjadi kesalahan saat mencari dokumen: {err}"


@tool
def cek_cuaca(tanggal: str, paket: Optional[str] = None) -> Dict[str, Any]:
    """
    Mengecek prakiraan cuaca per jam di Desa Wisata Lembah Asri (-6.83, 107.62) dari Open-Meteo.

    Args:
        tanggal: Tanggal kunjungan format YYYY-MM-DD (contoh '2026-11-21'),
                 atau kata relatif 'hari ini' / 'besok' / 'lusa'.
        paket: Kode (mis. 'PK05') atau nama paket wisata (mis. 'Tubing', 'Jelajah Sawah').
               Jika diisi, jam kegiatan diambil dari tabel paket_wisata dan cuaca hanya
               ditampilkan untuk jam kegiatan tersebut. Kosongkan jika tidak ada paket.

    Hasil berisi 'jawaban' (ringkasan per jam: suhu, peluang hujan, kondisi + sumber Open-Meteo),
    'status' ('ok' | 'ditolak' | 'error'), serta 'sarankan_pindah' bila peluang hujan >= 70%
    pada paket luar ruang. Trekking Curug Lembah ditolak otomatis pada 1 Des - 28 Feb.
    """
    return cek_cuaca_kegiatan(tanggal=tanggal, paket=paket, paket_lookup=get_paket_info)


def get_all_tools() -> List[Any]:
    """Mengembalikan daftar semua tools yang tersedia untuk di-bind ke model LangGraph."""
    return [cari_dokumen, query_data, hitung_harga, cek_cuaca, booking]