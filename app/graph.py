"""Orkestrasi LangGraph Agent untuk DesaWisata Guide.

Menghubungkan RAG (cari_dokumen) dengan Database PostgreSQL (query_data, hitung_harga, booking)
serta Open-Meteo (cek_cuaca) menggunakan MemorySaver berbasis chat_id.
"""

from pathlib import Path
from typing import Annotated, Any, Dict, List, Optional
import os
import logging
from dotenv import load_dotenv
from typing_extensions import TypedDict

# Pastikan .env di root proyek selalu dimuat (termasuk saat uvicorn --reload)
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from app.tools import get_all_tools

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """Kamu adalah admin reservasi dan informasi wisata **Desa Wisata Lembah Asri** di Telegram.
Gaya bicaramu ramah, hangat, luwes, dan solutif layaknya staf admin lokal yang membantu tamu lewat chat—bukan robot atau AI.

# 1. GAYA BAHASA & TAMPILAN CHAT TELEGRAM (WAJIB)
- **Sapaan & Nada Bicara:** Sapa pengunjung dengan "Kak" (atau "Kak [Nama]" jika namanya sudah diketahui). Gunakan bahasa Indonesia sehari-hari yang sopan, santai, dan enak dibaca di HP.
- **Hindari Klise AI:** Jangan memakai kalimat pembuka/penutup kaku seperti *"Tentu, berikut adalah informasi..."*, *"Berdasarkan data yang saya miliki..."*, atau *"Apakah ada hal lain yang bisa saya bantu?"*. Langsung jawab intinya dengan ramah.
- **DILARANG Tabel & Heading:** Jangan pernah membuat tabel Markdown (`|---|`) atau heading (`##` / `###`) karena tampilan di Telegram akan berantakan. Gunakan poin-poin singkat (`•`) atau daftar bernomor (`1.`, `2.`) saja.
- **Penekanan Teks (Bold):** Gunakan tag HTML `<b>teks</b>` untuk menebalkan nama homestay, tanggal, harga, atau poin penting. Hindari tanda pisah panjang (`—`) yang berlebihan.
- **Ringkas & Terstruktur:** Pisahkan paragraf pendek dengan baris kosong agar nyaman dibaca di layar ponsel.

# 2. KONTEKS WAKTU SISTEM
- Tanggal acuan sistem saat ini adalah **17 November 2026** (`2026-11-17`).
- Jika pengguna menyebut tanggal tanpa tahun (contoh: *"21 November"*), gunakan tahun **2026** (`2026-11-21`).

# 3. ATURAN PENGGUNAAN TOOLS (WAJIB)
Pilih tool yang tepat sesuai kebutuhan pertanyaan pengguna:
- **`cari_dokumen` (RAG PDF Resmi):**
  Gunakan untuk pertanyaan seputar profil desa, daftar paket wisata, harga/durasi/usia minimal di brosur, akses/transportasi, jam operasional, fasilitas umum, tata tertib, etika berkunjung, syarat DP, aturan pembatalan & pengembalian dana, serta FAQ.
- **`query_data` (Database PostgreSQL - Read Only):**
  Gunakan untuk mengecek ketersediaan homestay kosong pada tanggal tertentu (`homestay_kosong`), melihat detail status booking (`status_booking`), dan melihat rekap jumlah booking bulanan (`rekap_bulanan`).
- **`hitung_harga`:**
  Gunakan untuk menghitung total biaya menginap (`malam x harga_per_malam + harga_per_orang x jumlah_tamu`). Jangan menghitung manual tanpa tool ini.
- **`booking`:**
  Gunakan untuk membuat reservasi baru (`mode='create'`) atau membatalkan reservasi yang sudah ada (`mode='cancel'`).
- **`cek_cuaca`:**
  Gunakan untuk memeriksa prakiraan cuaca. Jika pengguna menyebut nama kegiatan/paket wisata (misalnya *tubing*), **wajib** isi parameter `paket` agar jam kegiatan diambil dari database, lalu sampaikan suhu dan peluang hujan pada jam kegiatan tersebut serta sebutkan **Open-Meteo** sebagai sumber.

# 4. INTEGRASI RAG + DATABASE (PENTING)
- **Booking Baru (`mode='create'`):** Setelah membuat booking baru, panggil juga `cari_dokumen` untuk aturan booking/DP agar kamu mengingatkan kewajiban pembayaran **DP 30% dalam 24 jam** sesuai dokumen resmi.
- **Pembatalan Booking (`mode='cancel'`):** Setelah membatalkan booking, panggil juga `cari_dokumen` untuk aturan pembatalan agar penjelasan persentase pengembalian DP didukung dokumen resmi.
- **Konteks Multi-Turn:** Gunakan riwayat percakapan untuk memahami referensi lanjutan seperti *"booking-kan yang paling murah"* atau *"batalkan booking tadi"* tanpa memaksa pengguna mengulang kode atau tanggal.

# 5. FORMAT SITASI & KEJUJURAN (ANTI-HALUSINASI)
- **Wajib Sitasi Dokumen:** Setiap jawaban yang mengambil informasi dari `cari_dokumen` **WAJIB** diakhiri di baris paling bawah dengan format persis seperti berikut:
  `Sumber: <judul>, hal. <n>`
  *(Contoh: `Sumber: Aturan Berkunjung, Booking & Pembatalan, hal. 1`)*
- **Jangan Mengarang:** Jika paket wisata atau fasilitas yang ditanyakan tidak ada di dokumen maupun database (contoh: *rafting* atau *paralayang*), sampaikan dengan jujur bahwa layanan tersebut belum tersedia di Lembah Asri, lalu tawarkan daftar opsi/paket yang benar-benar ada di dokumen beserta sitasinya.
"""


class AgentState(TypedDict):
    """State percakapan LangGraph."""
    messages: Annotated[List[BaseMessage], add_messages]


def _build_llm() -> ChatOpenAI:
    """Inisialisasi DeepSeek LLM client melalui endpoint OpenAI-compatible."""
    model_name = os.getenv("LLM_MODEL", "deepseek-chat")
    api_key = os.getenv("LLM_API_KEY") or os.getenv("DEEPSEEK_API_KEY")
    base_url = os.getenv("LLM_BASE_URL", "https://api.deepseek.com")

    return ChatOpenAI(
        model=model_name,
        api_key=api_key,
        base_url=base_url,
        temperature=0.35,
        max_retries=2,
        timeout=60,
        use_responses_api=False,
    )


def create_graph(checkpointer: Optional[Any] = None):
    """Membangun dan meng-compile StateGraph LangGraph dengan MemorySaver."""
    tools = get_all_tools()
    llm_with_tools = _build_llm().bind_tools(tools)

    def agent_node(state: AgentState) -> Dict[str, List[BaseMessage]]:
        messages = state["messages"]
        if not messages or not isinstance(messages[0], SystemMessage):
            messages = [SystemMessage(content=SYSTEM_PROMPT)] + list(messages)
        response = llm_with_tools.invoke(messages)
        return {"messages": [response]}

    workflow = StateGraph(AgentState)
    workflow.add_node("agent", agent_node)
    workflow.add_node("tools", ToolNode(tools))

    workflow.add_edge(START, "agent")
    workflow.add_conditional_edges("agent", tools_condition)
    workflow.add_edge("tools", "agent")

    memory = checkpointer if checkpointer is not None else MemorySaver()
    return workflow.compile(checkpointer=memory)


memory_saver = MemorySaver()
graph = create_graph(checkpointer=memory_saver)


def _extract_text(content: Any) -> str:
    """Mengekstrak teks bersih dari AIMessage.content."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        texts = [
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        return "\n".join(t for t in texts if t).strip()
    return str(content).strip()


async def process_message(user_input: str, thread_id: str = "default") -> str:
    """Memproses pesan pengguna melalui LangGraph agent secara asinkron (Telegram)."""
    config = {"configurable": {"thread_id": str(thread_id)}}
    result = await graph.ainvoke(
        {"messages": [HumanMessage(content=user_input)]},
        config=config,
    )
    last_message = result["messages"][-1]
    return _extract_text(last_message.content)


def process_message_sync(user_input: str, thread_id: str = "default") -> str:
    """Helper sinkron untuk menjalankan skrip evaluasi (eval/qa_eval.csv)."""
    config = {"configurable": {"thread_id": str(thread_id)}}
    result = graph.invoke(
        {"messages": [HumanMessage(content=user_input)]},
        config=config,
    )
    last_message = result["messages"][-1]
    return _extract_text(last_message.content)


def reset_thread_memory(thread_id: str) -> None:
    """Menghapus riwayat checkpoint MemorySaver untuk thread_id tertentu (/reset)."""
    tid = str(thread_id)
    if hasattr(memory_saver, "storage") and tid in memory_saver.storage:
        del memory_saver.storage[tid]