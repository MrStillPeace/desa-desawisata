"""Modul RAG Ingestion untuk Desa Wisata Lembah Asri.

Membaca 3 file PDF resmi dari DOCS_DIR, membersihkan header berulang,
melakukan chunking proporsional, dan menyimpannya ke ChromaDB secara hemat anggaran.
"""

from pathlib import Path
from typing import Dict, List, Optional
import os
import re
import logging
import pypdf
import chromadb
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings
from dotenv import load_dotenv
from langchain_text_splitters import RecursiveCharacterTextSplitter
from openai import OpenAI

load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)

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


class GatewayEmbeddingFunction(EmbeddingFunction[Documents]):
    """Adapter embedding model (text-embedding-3-small) melalui endpoint OpenAI-compatible."""

    def __init__(self, model_name: str, api_key: str, base_url: Optional[str] = None):
        self.model_name = model_name
        self.client = OpenAI(api_key=api_key, base_url=base_url)

    def __call__(self, input: Documents) -> Embeddings:
        texts = [text.replace("\n", " ") for text in input]
        response = self.client.embeddings.create(model=self.model_name, input=texts)
        return [item.embedding for item in response.data]


def get_embedding_function() -> EmbeddingFunction[Documents]:
    """Mengembalikan fungsi embedding yang identik untuk proses indexing dan query."""
    model_name = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
    api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
    base_url = os.getenv("LLM_BASE_URL")
    return GatewayEmbeddingFunction(model_name=model_name, api_key=api_key, base_url=base_url)


def clean_page_text(text: str) -> str:
    """Membersihkan header berulang dan nomor halaman dari teks PDF sebelum chunking."""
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
    force_reindex: bool = False,
) -> int:
    """
    Membaca dokumen PDF resmi dari folder docs/ dan melakukan embedding ke ChromaDB.
    Jika indeks sudah tersedia di ChromaDB dan force_reindex=False, proses API embedding
    dilewati untuk menghemat kuota/anggaran.
    """
    target_docs_dir = docs_dir or os.getenv("DOCS_DIR", "docs")
    target_chroma_path = chroma_path or os.getenv("CHROMA_PATH", "data/chroma")

    client = chromadb.PersistentClient(path=target_chroma_path)
    ef = get_embedding_function()
    collection = client.get_or_create_collection(name=collection_name, embedding_function=ef)

    existing_count = collection.count()
    if existing_count > 0 and not force_reindex:
        logger.info(
            f"Indeks ChromaDB '{collection_name}' sudah ada ({existing_count} chunks). "
            "Melewati re-indexing untuk menghemat anggaran API."
        )
        return existing_count

    logger.info(f"Memulai proses ingestion dari '{target_docs_dir}' ke ChromaDB '{target_chroma_path}'...")

    if not os.path.exists(target_docs_dir):
        logger.warning(f"Direktori dokumen '{target_docs_dir}' tidak ditemukan.")
        return 0

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=700,
        chunk_overlap=150,
        separators=["\n\n", "\n", ". ", " ", ""],
    )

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
    ingested = ingest_documents(force_reindex=True)
    print(f"Total chunk berhasil di-ingest: {ingested}")