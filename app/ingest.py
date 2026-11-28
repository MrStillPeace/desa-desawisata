"""Modul RAG Ingestion untuk Desa Wisata Lembah Asri.

Membaca 3 file PDF resmi dari DOCS_DIR, membersihkan header berulang,
melakukan chunking proporsional, dan menyimpannya ke ChromaDB secara idempoten.
"""

from typing import Dict, List, Optional
import os
import re
import logging
import pypdf
import chromadb
from chromadb.utils import embedding_functions
from langchain_text_splitters import RecursiveCharacterTextSplitter

logger = logging.getLogger(__name__)

# Daftar 3 PDF resmi yang wajib di-ingest beserta judul resminya
OFFICIAL_DOCS: Dict[str, str] = {
    "01_Profil_Paket_Homestay_Lembah_Asri_v1.0.pdf": "Profil, Paket Wisata & Homestay Desa Wisata Lembah Asri",
    "02_Aturan_Booking_Pembatalan_Lembah_Asri_v1.0.pdf": "Aturan Berkunjung, Booking & Pembatalan",
    "03_Panduan_Wisatawan_FAQ_Lembah_Asri_v1.0.pdf": "Panduan Wisatawan & FAQ",
}

# Pola header berulang dan nomor halaman yang harus dibersihkan
HEADER_PATTERNS = [
    re.compile(r"^AI Engineering Study Group\s*-\s*Big Data Lab$", re.IGNORECASE),
    re.compile(
        r"^(Profil, Paket Wisata & Homestay|Aturan Berkunjung, Booking & Pembatalan|Panduan Wisatawan & FAQ)\s*Desa Wisata Lembah Asri\s*[-–—]\s*versi 1\.0$",
        re.IGNORECASE,
    ),
    re.compile(r"^Halaman\s+\d+$", re.IGNORECASE),
]


def clean_page_text(text: str) -> str:
    """
    Membersihkan header berulang ("AI Engineering Study Group - Big Data Lab",
    judul dokumen berulang, dan nomor halaman) dari teks PDF sebelum chunking.
    """
    lines = text.split("\n")
    cleaned_lines: List[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            cleaned_lines.append("")
            continue
        if any(pat.match(stripped) for pat in HEADER_PATTERNS):
            continue
        cleaned_lines.append(line)
    return "\n".join(cleaned_lines).strip()


def ingest_documents(
    docs_dir: Optional[str] = None,
    chroma_path: Optional[str] = None,
    collection_name: str = "lembah_asri_docs",
) -> int:
    """
    Membaca dokumen PDF resmi dari folder docs/ dan melakukan embedding ke ChromaDB.
    
    Args:
        docs_dir: Path folder sumber dokumen PDF (default env DOCS_DIR atau 'docs').
        chroma_path: Path direktori penyimpanan vektor ChromaDB (default env CHROMA_PATH atau 'data/chroma').
        collection_name: Nama collection pada ChromaDB (default 'lembah_asri_docs').
        
    Returns:
        Jumlah chunk yang berhasil disimpan ke dalam ChromaDB.
    """
    target_docs_dir = docs_dir or os.getenv("DOCS_DIR", "docs")
    target_chroma_path = chroma_path or os.getenv("CHROMA_PATH", "data/chroma")

    logger.info(f"Memulai proses ingestion dari '{target_docs_dir}' ke ChromaDB '{target_chroma_path}'...")

    if not os.path.exists(target_docs_dir):
        logger.warning(f"Direktori dokumen '{target_docs_dir}' tidak ditemukan.")
        return 0

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=700,
        chunk_overlap=150,
        separators=["\n\n", "\n", ". ", " ", ""],
    )

    client = chromadb.PersistentClient(path=target_chroma_path)
    ef = embedding_functions.DefaultEmbeddingFunction()
    collection = client.get_or_create_collection(name=collection_name, embedding_function=ef)

    all_ids: List[str] = []
    all_docs: List[str] = []
    all_metas: List[dict] = []

    for filename, official_title in OFFICIAL_DOCS.items():
        file_path = os.path.join(target_docs_dir, filename)
        if not os.path.exists(file_path):
            logger.warning(f"File resmi '{filename}' tidak ditemukan di '{target_docs_dir}'.")
            continue

        try:
            reader = pypdf.PdfReader(file_path)
            for page_num, page in enumerate(reader.pages, start=1):
                raw_text = page.extract_text() or ""
                cleaned_text = clean_page_text(raw_text)
                if not cleaned_text:
                    continue

                chunks = splitter.split_text(cleaned_text)
                for chunk_idx, chunk in enumerate(chunks):
                    # Deterministic ID menjamin operasi upsert bersifat idempoten
                    chunk_id = f"{filename}_p{page_num}_c{chunk_idx}"
                    all_ids.append(chunk_id)
                    all_docs.append(chunk)
                    all_metas.append({
                        "judul": official_title,
                        "halaman": int(page_num),
                        "filename": filename,
                    })
        except Exception as e:
            logger.error(f"Gagal membaca file PDF '{filename}': {e}", exc_info=True)

    if all_ids:
        collection.upsert(ids=all_ids, documents=all_docs, metadatas=all_metas)
        logger.info(
            f"Proses ingestion selesai: {len(all_ids)} chunks tersimpan di collection '{collection_name}'."
        )

    return len(all_ids)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    ingested = ingest_documents()
    print(f"Total chunk berhasil di-ingest: {ingested}")
