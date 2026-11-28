"""Kumpulan tools untuk Agent DesaWisata Guide: RAG, Database, Cuaca, dan Transaksional."""

from typing import Any, Dict, List, Optional, Set
import os
import logging
import chromadb
from chromadb.utils import embedding_functions
from langchain_core.tools import tool

from app.ingest import ingest_documents
from app.weather import get_weather_forecast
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
    ef = embedding_functions.DefaultEmbeddingFunction()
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
    
    Args:
        query: Pertanyaan atau kata kunci pencarian informasi desa wisata.
        
    Returns:
        Potongan teks relevan dari dokumen resmi beserta metadata judul dan halaman.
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
def cek_cuaca(hari_atau_tanggal: str = "hari_ini", paket: Optional[str] = None) -> Dict[str, Any]:
    """
    Mengecek perkiraan cuaca di kawasan Desa Wisata Lembah Asri (-6.83, 107.62) menggunakan Open-Meteo API.
    Jika paket wisata disebutkan, informasi jam kegiatan paket juga disertakan.
    
    Args:
        hari_atau_tanggal: 'hari_ini', 'besok', atau tanggal spesifik format YYYY-MM-DD.
        paket: Kode (contoh 'PK05') atau nama paket (contoh 'Susur Sungai (Tubing)') jika ada.
        
    Returns:
        Informasi suhu, peluang hujan, dan kondisi cuaca bersumber dari Open-Meteo.
    """
    days = 1
    if hari_atau_tanggal in ["besok", "mingguan"]:
        days = 3 if hari_atau_tanggal == "besok" else 7

    weather_data = get_weather_forecast(days=days)
    
    # Tambahkan jam kegiatan jika ada info paket
    if paket:
        paket_info = get_paket_info(paket)
        if paket_info:
            weather_data["paket_terkait"] = {
                "nama": paket_info.get("nama"),
                "jam_mulai": paket_info.get("jam_mulai"),
                "jam_selesai": paket_info.get("jam_selesai"),
                "luar_ruang": paket_info.get("luar_ruang"),
            }
            
    weather_data["sumber"] = "Open-Meteo Forecast API"
    return weather_data


def get_all_tools() -> List[Any]:
    """Mengembalikan daftar semua tools yang tersedia untuk di-bind ke model LangGraph."""
    return [cari_dokumen, query_data, hitung_harga, cek_cuaca, booking]
