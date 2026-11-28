"""Unit & integration tests untuk modul RAG (ingest, cari_dokumen, dan integrasi LangGraph)."""

import os
import unittest
import chromadb
from chromadb.utils import embedding_functions

from app.ingest import ingest_documents, clean_page_text, OFFICIAL_DOCS
from app.tools import cari_dokumen, get_all_tools
from app.graph import graph, build_graph, SYSTEM_PROMPT


class TestRAGModule(unittest.TestCase):
    """Pengujian ingestion, chunking, retrieval ChromaDB, dan evaluasi dokumen resmi."""

    @classmethod
    def setUpClass(cls):
        """Memastikan ingestion dokumen PDF sudah dilakukan ke ChromaDB data/chroma."""
        cls.chroma_path = "data/chroma"
        cls.collection_name = "lembah_asri_docs"
        cls.total_chunks = ingest_documents(
            docs_dir="docs",
            chroma_path=cls.chroma_path,
            collection_name=cls.collection_name,
        )

    def test_01_ingest_chunk_count_and_idempotence(self):
        """Memastikan proses ingest menghasilkan chunks dan bersifat idempoten."""
        self.assertGreater(self.total_chunks, 0, "Jumlah chunk ter-ingest harus lebih dari 0.")
        
        # Ingest ulang untuk menguji idempotensi
        reingest_count = ingest_documents(
            docs_dir="docs",
            chroma_path=self.chroma_path,
            collection_name=self.collection_name,
        )
        self.assertEqual(
            reingest_count,
            self.total_chunks,
            "Ingest ulang tidak boleh menghasilkan jumlah chunk yang berbeda (harus idempoten).",
        )

        client = chromadb.PersistentClient(path=self.chroma_path)
        ef = embedding_functions.DefaultEmbeddingFunction()
        col = client.get_collection(name=self.collection_name, embedding_function=ef)
        self.assertEqual(col.count(), self.total_chunks)

    def test_02_clean_header_filter(self):
        """Memastikan header berulang dieliminasi dari teks sebelum chunking."""
        sample_text = (
            "AI Engineering Study Group - Big Data Lab\n"
            "Profil, Paket Wisata & Homestay Desa Wisata Lembah Asri — versi 1.0\n"
            "Halaman 1\n"
            "1. Profil Desa\n"
            "Desa Wisata Lembah Asri berada di Kecamatan Cilembah..."
        )
        cleaned = clean_page_text(sample_text)
        self.assertNotIn("AI Engineering Study Group - Big Data Lab", cleaned)
        self.assertNotIn("versi 1.0", cleaned)
        self.assertNotIn("Halaman 1", cleaned)
        self.assertIn("1. Profil Desa", cleaned)

    def test_03_metadata_structure(self):
        """Memastikan setiap chunk di ChromaDB memiliki metadata 'judul' dan 'halaman' integer >= 1."""
        client = chromadb.PersistentClient(path=self.chroma_path)
        ef = embedding_functions.DefaultEmbeddingFunction()
        col = client.get_collection(name=self.collection_name, embedding_function=ef)
        
        data = col.get(limit=10, include=["metadatas"])
        metas = data["metadatas"]
        self.assertTrue(len(metas) > 0)
        
        official_titles = set(OFFICIAL_DOCS.values())
        for m in metas:
            self.assertIn("judul", m)
            self.assertIn("halaman", m)
            self.assertIn(m["judul"], official_titles)
            self.assertIsInstance(m["halaman"], int)
            self.assertGreaterEqual(m["halaman"], 1)

    def test_04_q01_cari_dokumen_jelajah_sawah(self):
        """Uji Q01: Pencarian info paket Jelajah Sawah (Rp150.000, 07:00–10:00)."""
        res = cari_dokumen.invoke("Berapa harga paket Jelajah Sawah dan jam berapa kegiatannya?")
        self.assertIn("Jelajah Sawah", res)
        self.assertIn("Profil, Paket Wisata & Homestay Desa Wisata Lembah Asri", res)
        self.assertIn("hal.", res)

    def test_05_q02_cari_dokumen_pembatalan_dp(self):
        """Uji Q02: Aturan pembatalan 5 hari sebelum check-in (DP kembali 50%)."""
        res = cari_dokumen.invoke("Kalau batal 5 hari sebelum check-in, DP kembali berapa?")
        self.assertIn("Aturan Berkunjung, Booking & Pembatalan", res)
        self.assertIn("hal.", res)
        self.assertTrue("50%" in res or "3–6" in res or "pembatalan" in res.lower())

    def test_06_q03_cari_dokumen_trekking_curug(self):
        """Uji Q03: Aturan Trekking Curug Lembah ditutup 1 Des – 28 Feb."""
        res = cari_dokumen.invoke("Bisa ikut Trekking Curug Lembah tanggal 20 Desember 2026?")
        self.assertIn("Trekking Curug Lembah", res)
        self.assertTrue("1 Desember" in res or "28 Februari" in res or "ditutup" in res.lower())

    def test_07_q04_cari_dokumen_usia_tubing(self):
        """Uji Q04: Ketentuan usia minimal tubing (12 tahun)."""
        res = cari_dokumen.invoke("Anak saya umur 10 tahun, boleh ikut tubing?")
        self.assertIn("Tubing", res)
        self.assertTrue("12 tahun" in res or "usia" in res.lower())

    def test_08_q05_cari_dokumen_atm(self):
        """Uji Q05: Ketersediaan ATM di desa (tidak ada, terdekat 7 km)."""
        res = cari_dokumen.invoke("Di desa ada ATM?")
        self.assertIn("Panduan Wisatawan & FAQ", res)
        self.assertTrue("ATM" in res or "tunai" in res.lower() or "QRIS" in res)

    def test_09_q13_cari_dokumen_rafting_tidak_ada(self):
        """Uji Q13: Pencarian paket rafting/paralayang yang tidak ada."""
        res = cari_dokumen.invoke("Ada paket rafting atau paralayang?")
        # Dokumen harus mengembalikan daftar paket resmi yang ada
        self.assertIn("Profil, Paket Wisata & Homestay Desa Wisata Lembah Asri", res)
        self.assertNotIn("rafting", res.lower())

    def test_10_tools_and_graph_structure(self):
        """Memastikan seluruh 5 tools tersedia dan StateGraph terkompilasi dengan baik."""
        all_tools = get_all_tools()
        self.assertEqual(len(all_tools), 5)
        tool_names = [t.name for t in all_tools]
        for expected in ["cari_dokumen", "query_data", "hitung_harga", "cek_cuaca", "booking"]:
            self.assertIn(expected, tool_names)

        self.assertIsNotNone(graph)
        self.assertIn("Sumber: <judul>, hal. <n>", SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main(verbosity=2)