"""Handler Bot Telegram untuk Desa Wisata Lembah Asri AI Assistant."""

import asyncio
import html
import logging
import os
import re
from typing import List

from dotenv import load_dotenv
from telegram import Update
from telegram.constants import ChatAction, ParseMode
from telegram.error import BadRequest
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from app.graph import process_message, reset_thread_memory

load_dotenv()
logger = logging.getLogger(__name__)

_TABLE_SEP_RE = re.compile(r"^:?-{2,}:?$")


def _convert_markdown_tables(text: str) -> str:
    """Mengubah tabel pipa Markdown (| col | col |) menjadi daftar bullet yang rapi di layar HP."""
    lines = text.split("\n")
    out: List[str] = []
    i = 0

    while i < len(lines):
        stripped = lines[i].strip()
        if stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 2:
            table_lines: List[str] = []
            while i < len(lines):
                s = lines[i].strip()
                if s.startswith("|") and s.endswith("|") and s.count("|") >= 2:
                    table_lines.append(s)
                    i += 1
                else:
                    break

            rows: List[List[str]] = []
            for tl in table_lines:
                cells = [c.strip() for c in tl.strip("|").split("|")]
                if cells and all(_TABLE_SEP_RE.match(c.replace(" ", "")) for c in cells if c != ""):
                    continue
                rows.append(cells)

            if len(rows) >= 2:
                # Baris pertama dianggap header, baris berikutnya menjadi item bullet rapi
                for r in rows[1:]:
                    non_empty = [c for c in r if c]
                    if not non_empty:
                        continue
                    lead = non_empty[0].strip("*")
                    tail = " · ".join(non_empty[1:])
                    if tail:
                        out.append(f"• **{lead}** — {tail}")
                    else:
                        out.append(f"• **{lead}**")
            else:
                out.extend(table_lines)
        else:
            out.append(lines[i])
            i += 1

    return "\n".join(out)


def format_telegram_html(text: str) -> str:
    """Mengonversi output Markdown dari LLM menjadi HTML Telegram yang bersih & estetik."""
    if not text:
        return ""

    cleaned = _convert_markdown_tables(text.strip())

    # 1. Amankan blok kode ```...``` dan inline code `...` agar tidak ikut terformat
    code_blocks: List[str] = []

    def _stash_code_block(match: re.Match) -> str:
        code_content = html.escape(match.group(1).strip("\n"), quote=False)
        idx = len(code_blocks)
        code_blocks.append(f"<pre>{code_content}</pre>")
        return f"\x00CODE{idx}\x00"

    def _stash_inline_code(match: re.Match) -> str:
        code_content = html.escape(match.group(1), quote=False)
        idx = len(code_blocks)
        code_blocks.append(f"<code>{code_content}</code>")
        return f"\x00CODE{idx}\x00"

    cleaned = re.sub(r"```(?:[^\n]*)\n(.*?)```", _stash_code_block, cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"`([^`\n]+)`", _stash_inline_code, cleaned)

    # 2. Escape karakter HTML (<, >, &) supaya simbol seperti ">= 70%" aman
    cleaned = html.escape(cleaned, quote=False)

    # 3. Format elemen per baris (heading, garis pemisah, bullet list, blockquote, sitasi)
    formatted_lines: List[str] = []
    for line in cleaned.split("\n"):
        stripped = line.strip()

        # Garis pemisah horizontal (--- atau ***)
        if re.match(r"^[-*_]{3,}$", stripped):
            formatted_lines.append("───────────────")
            continue

        # Heading Markdown (#, ##, ###) -> huruf tebal
        heading_match = re.match(r"^#{1,6}\s+(.+)$", stripped)
        if heading_match:
            title = heading_match.group(1).replace("**", "")
            formatted_lines.append(f"<b>{title}</b>")
            continue

        # Bullet list (- item atau * item) -> simbol bullet •
        bullet_match = re.match(r"^(\s*)[-*]\s+(.+)$", line)
        if bullet_match:
            indent, item = bullet_match.groups()
            formatted_lines.append(f"{indent}• {item}")
            continue

        # Blockquote (> teks)
        quote_match = re.match(r"^&gt;\s?(.+)$", stripped)
        if quote_match:
            formatted_lines.append(f"<blockquote>{quote_match.group(1)}</blockquote>")
            continue

        formatted_lines.append(line)

    result = "\n".join(formatted_lines)

    # 4. Format inline Markdown -> HTML Telegram
    # Link [label](https://...)
    result = re.sub(
        r"\[([^\]]+)\]\((https?://[^\s)]+)\)",
        r'<a href="\2">\1</a>',
        result,
    )
    # Bold **teks** dan __teks__
    result = re.sub(r"\*\*([^\n]+?)\*\*", r"<b>\1</b>", result)
    result = re.sub(r"__([^\n]+?)__", r"<b>\1</b>", result)
    # Italic *teks* (harus menempel ke kata agar tidak menabrak tanda kali "2 * 3")
    result = re.sub(r"(?<!\*)\*(?!\s)([^*\n]+?)(?<!\s)\*(?!\*)", r"<i>\1</i>", result)
    # Strikethrough ~~teks~~
    result = re.sub(r"~~([^~\n]+?)~~", r"<s>\1</s>", result)

    # Percantik baris Sumber di akhir pesan dengan miring halus
    result = re.sub(
        r"(?m)^(Sumber:\s*.+)$",
        r"<i>\1</i>",
        result,
    )

    # Rapikan nested tag jika ada dan batasi baris kosong berlebih
    result = re.sub(r"<b>\s*<b>(.*?)</b>\s*</b>", r"<b>\1</b>", result)
    result = re.sub(r"\n{3,}", "\n\n", result)

    # 5. Kembalikan placeholder kode
    for idx, block in enumerate(code_blocks):
        result = result.replace(f"\x00CODE{idx}\x00", block)

    return result.strip()


def strip_formatting_fallback(text: str) -> str:
    """Fallback teks polos bersih (tanpa tanda **) jika parser HTML ditolak Telegram."""
    plain = _convert_markdown_tables(text or "")
    plain = re.sub(r"\*\*([^\n]+?)\*\*", r"\1", plain)
    plain = re.sub(r"__([^\n]+?)__", r"\1", plain)
    plain = re.sub(r"(?m)^(\s*)[-*]\s+", r"\1• ", plain)
    plain = re.sub(r"(?m)^#{1,6}\s+", "", plain)
    return plain.strip()


async def _reply_aesthetic(update: Update, raw_text: str, is_html_ready: bool = False) -> None:
    """Mengirim balasan HTML rapi tanpa preview link mengganggu, dengan fallback aman."""
    if not update.effective_message:
        return
    html_text = raw_text if is_html_ready else format_telegram_html(raw_text)
    try:
        await update.effective_message.reply_text(
            html_text,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
    except BadRequest as err:
        logger.warning("Gagal kirim HTML Telegram (%s), mengirim fallback teks bersih.", err)
        await update.effective_message.reply_text(
            strip_formatting_fallback(raw_text),
            disable_web_page_preview=True,
        )


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler untuk command /start."""
    welcome_html = (
        "🌿 <b>Selamat Datang di Desa Wisata Lembah Asri!</b>\n"
        "Halo! Saya asisten virtual resmi yang siap membantu rencana kunjungan Anda.\n\n"
        "<b>Layanan yang tersedia:</b>\n"
        "• 🏞️ <b>Info Paket &amp; Aturan</b> — kegiatan, fasilitas, tata tertib &amp; FAQ\n"
        "• 🏡 <b>Cek Homestay Kosong</b> — ketersediaan sesuai tanggal &amp; tamu\n"
        "• 💰 <b>Simulasi Biaya</b> — hitung total menginap + paket wisata\n"
        "• ⛅ <b>Prakiraan Cuaca</b> — cuaca per jam sesuai jadwal kegiatan\n"
        "• 📋 <b>Booking &amp; Pembatalan</b> — reservasi cepat atau cek status\n\n"
        "💡 <i>Contoh pertanyaan (ketuk untuk menyalin):</i>\n"
        "• <code>Tanggal 20-21 Desember ada homestay kosong untuk 5 orang?</code>\n"
        "• <code>Kalau tubing tanggal 21 November cuacanya gimana?</code>\n\n"
        "Silakan ketik pertanyaan Anda, atau gunakan /reset untuk memulai sesi baru."
    )
    await _reply_aesthetic(update, welcome_html, is_html_ready=True)


async def reset_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler untuk command /reset: menghapus memori MemorySaver milik chat_id ini."""
    chat_id = str(update.effective_chat.id if update.effective_chat else "default")
    try:
        reset_thread_memory(chat_id)
        pesan = (
            "🔄 <b>Sesi Percakapan Direset</b>\n"
            "Riwayat percakapan sebelumnya telah dibersihkan. Silakan mulai pertanyaan baru!"
        )
    except Exception as e:
        logger.error("Gagal mereset memori thread %s: %s", chat_id, e, exc_info=True)
        pesan = "⚠️ Mohon maaf, riwayat percakapan gagal direset. Silakan coba lagi."
    await _reply_aesthetic(update, pesan, is_html_ready=True)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler untuk pesan teks masuk, meneruskannya ke LangGraph."""
    if not update.effective_message or not update.effective_message.text:
        return

    chat_id = str(update.effective_chat.id if update.effective_chat else "default")
    user_input = update.effective_message.text

    try:
        if update.effective_chat:
            await update.effective_chat.send_action(action=ChatAction.TYPING)
        response_text = await process_message(user_input=user_input, thread_id=chat_id)
        await _reply_aesthetic(update, response_text)
    except Exception as e:
        logger.error("Error memproses pesan untuk thread %s: %s", chat_id, e, exc_info=True)
        await update.effective_message.reply_text(
            "Mohon maaf, terjadi kendala saat memproses pertanyaan Anda. Silakan coba beberapa saat lagi."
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
    """Runner fungsi untuk menjalankan bot polling secara asinkron hingga aplikasi berhenti."""
    bot_app = create_bot_app()
    await bot_app.initialize()
    await bot_app.start()
    await bot_app.updater.start_polling()
    logger.info("Bot Telegram sedang aktif mendengarkan pesan...")
    try:
        await asyncio.Event().wait()
    finally:
        logger.info("Menghentikan polling Bot Telegram dengan bersih...")
        if bot_app.updater and bot_app.updater.running:
            await bot_app.updater.stop()
        if bot_app.running:
            await bot_app.stop()
        await bot_app.shutdown()
