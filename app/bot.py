import html
import logging
import os
import re
from pathlib import Path
from dotenv import load_dotenv
from telegram import Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from app.graph import process_message, reset_thread_memory

load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)
logger = logging.getLogger(__name__)


def format_telegram_html(text: str) -> str:
    """Mengonversi Markdown/HTML dari LLM menjadi HTML Telegram yang aman tanpa merusak tag <b>/<i>/<code>."""
    # 1. Konversi heading Markdown (## Judul) dan **bold** ke placeholder sementara
    text = re.sub(r"^#{1,6}\s+(.+)$", r"[[B]]\1[[/B]]", text, flags=re.MULTILINE)
    text = re.sub(r"\*\*(.+?)\*\*", r"[[B]]\1[[/B]]", text, flags=re.DOTALL)

    # 2. Konversi *italic* dan `inline code` ke placeholder sementara
    text = re.sub(r"(?<!\S)\*(?!\s)(.+?)(?<!\s)\*(?!\S)", r"[[I]]\1[[/I]]", text)
    text = re.sub(r"`([^`\n]+)`", r"[[CODE]]\1[[/CODE]]", text)

    # 3. Amankan tag HTML resmi yang sudah ditulis langsung oleh LLM (<b>, <strong>, <i>, <em>, <code>)
    text = re.sub(r"<(b|strong)>(.*?)</\1>", r"[[B]]\2[[/B]]", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<(i|em)>(.*?)</\1>", r"[[I]]\2[[/I]]", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<code>(.*?)</code>", r"[[CODE]]\1[[/CODE]]", text, flags=re.DOTALL | re.IGNORECASE)

    # 4. Escape karakter HTML berbahaya (&, <, >) seperti "< 3 hari" agar tidak ditolak parser Telegram
    text = html.escape(text, quote=False)

    # 5. Kembalikan placeholder menjadi tag HTML resmi Telegram
    text = (
        text.replace("[[B]]", "<b>")
        .replace("[[/B]]", "</b>")
        .replace("[[I]]", "<i>")
        .replace("[[/I]]", "</i>")
        .replace("[[CODE]]", "<code>")
        .replace("[[/CODE]]", "</code>")
    )

    return text.strip()


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler untuk command /start."""
    welcome_text = (
        "Halo Kak! Selamat datang di layanan informasi <b>Desa Wisata Lembah Asri</b> 🌿\n\n"
        "Saya siap bantu Kakak untuk:\n"
        "• Cek info paket wisata, homestay & fasilitas\n"
        "• Cek perkiraan cuaca terkini di Lembah Asri\n"
        "• Hitung estimasi biaya kunjungan\n"
        "• Bantu proses reservasi / booking homestay\n\n"
        "Ada rencana liburan ke Lembah Asri kapan nih Kak? Silakan langsung tanya saja ya! "
        "(Ketik /reset kalau mau mulai obrolan dari awal)."
    )
    if update.effective_message:
        await update.effective_message.reply_text(welcome_text, parse_mode=ParseMode.HTML)


async def reset_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler untuk command /reset (mereset sesi/thread percakapan di MemorySaver)."""
    chat_id = str(update.effective_chat.id if update.effective_chat else "default")
    reset_thread_memory(chat_id)
    if update.effective_message:
        await update.effective_message.reply_text(
            f"Oke Kak, obrolan kita sudah di-reset dari awal ya (ID Sesi: <code>{chat_id}</code>). "
            "Ada yang bisa saya bantu lagi?",
            parse_mode=ParseMode.HTML,
        )


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler untuk pesan teks masuk, meneruskannya ke LangGraph."""
    if not update.effective_message or not update.effective_message.text:
        return

    chat_id = str(update.effective_chat.id if update.effective_chat else "default")
    user_input = update.effective_message.text

    try:
        raw_response = await process_message(user_input=user_input, thread_id=chat_id)
        formatted_response = format_telegram_html(raw_response)

        try:
            await update.effective_message.reply_text(
                formatted_response,
                parse_mode=ParseMode.HTML,
            )
        except BadRequest as html_err:
            logger.warning(f"Gagal parse HTML Telegram, fallback ke plain text: {html_err}")
            clean_plain = re.sub(r"</?(b|strong|i|em|code|pre)>", "", raw_response, flags=re.IGNORECASE)
            await update.effective_message.reply_text(clean_plain)

    except Exception as e:
        logger.error(f"Error memproses pesan untuk thread {chat_id}: {e}", exc_info=True)
        await update.effective_message.reply_text(
            "Maaf ya Kak, sistem lagi agak terkendala sebentar. Boleh coba kirim ulang pesannya beberapa saat lagi?"
        )


def create_bot_app():
    """Factory function untuk inisialisasi aplikasi python-telegram-bot."""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token or token == "YOUR_TELEGRAM_BOT_TOKEN_HERE":
        raise ValueError("TELEGRAM_BOT_TOKEN belum diset di file .env")

    app = ApplicationBuilder().token(token).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("reset", reset_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    return app


async def run_bot() -> None:
    """Runner fungsi untuk menjalankan bot polling secara asinkron."""
    bot_app = create_bot_app()
    await bot_app.initialize()
    await bot_app.start()
    await bot_app.updater.start_polling()
    logger.info("Bot Telegram sedang aktif mendengarkan pesan...")