
# app.py
# Telegram "Report" bot that asks for phone number, accepts reports, and forwards them to a channel
# Works with python-telegram-bot v20+ (async API) — includes diagnostics (/test, startup checks)
import os
import logging
from datetime import datetime
from dotenv import load_dotenv

from telegram import (
    Update,
    ReplyKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardRemove,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

# ───────────────── Config ─────────────────
load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")  # required
CHANNEL_ID = os.getenv("CHANNEL_ID")  # "@Xabarlar" or -100...
if not BOT_TOKEN:
    raise SystemExit("Please set BOT_TOKEN in your environment or .env file")
if not CHANNEL_ID:
    raise SystemExit("Please set CHANNEL_ID in your environment or .env file")

# ───────────────── Logging ─────────────────
logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("report-bot")

# Mask token for logs
def _mask_token(tok: str) -> str:
    if not tok: return ""
    if len(tok) <= 12: return "***"
    return tok[:8] + "…" + tok[-6:]

log.info("Starting bot with CHANNEL_ID=%s BOT_TOKEN=%s",
         CHANNEL_ID, _mask_token(BOT_TOKEN))

# ───────────────── Conversation States ─────────────────
ASK_PHONE, WAIT_REPORT = range(2)


# ───────────────── Utilities ─────────────────
async def _check_channel_access(context: ContextTypes.DEFAULT_TYPE) -> str:
    """Return empty string if OK, else human-readable problem."""
    try:
        chat = await context.bot.get_chat(CHANNEL_ID)
        me = await context.bot.get_me()
        m = await context.bot.get_chat_member(chat.id, me.id)
        status = getattr(m, "status", "unknown")
        if status not in ("administrator", "creator"):
            return f"Bot is not admin in the channel (status: {status}). Add as Admin."
        return ""
    except Exception as e:
        return f"get_chat/get_chat_member failed: {e}"


# ───────────────── Handlers ─────────────────
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start the conversation: greet + request phone number."""
    # Quick check & feedback — helps catch channel/admin issues fast
    problem = await _check_channel_access(context)
    if problem:
        await update.message.reply_text(
            "⚠️ Kanalga ulanishda muammo: " + problem +
            "\n\nIltimos, botni kanalga *Admin* sifatida qo'shing va CHANNEL_ID to'g'ri ekanini tekshirib qayta urinib ko'ring.",
            
        )

    kb = [[KeyboardButton("📱 Telefon raqamni yuborish", request_contact=True)]]
    reply_kb = ReplyKeyboardMarkup(kb, resize_keyboard=True, one_time_keyboard=True)

    welcome_text = (
        "Assalomu aleykum, hurmatli o'quvchi Sardor Toshmuhammadovning murojaatlarni qabul qilish "
        "botiga xush kelibsiz, murojaat va shikoyatlaringiz bo'lsa qoldirishingiz mumkin.\n\n"
        "Iltimos, telefon raqamingizni yuboring."
    )
    await update.message.reply_text(welcome_text, reply_markup=reply_kb)
    await update.message.reply_text("ℹ️ Telefon raqamingiz faqat aloqa uchun saqlanadi.")
    context.user_data.clear()
    return ASK_PHONE


async def test_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Manual test: send a test message to the channel to confirm access."""
    try:
        await context.bot.send_message(
            chat_id=CHANNEL_ID,
            text="✅ Test: bot kanalga xabar yubora oldi.",
        )
        await update.message.reply_text("✅ Test xabari kanalga yuborildi.")
    except Exception as e:
        await update.message.reply_text(f"❌ Test yuborilmadi: {e}")


async def receive_contact(update: Update, context: ContextTypes.DEFAULT_TYPE):
    c = update.message.contact
    if c.user_id and update.effective_user and c.user_id != update.effective_user.id:
        await update.message.reply_text(
            "Bu kontakt sizga tegishli emasga o‘xshaydi. Iltimos, o‘zingizning raqamingizni yuboring."
        )
        return ASK_PHONE

    context.user_data["phone"] = c.phone_number
    await update.message.reply_text(
        "✅ Rahmat! Endi murojaatingizni yozib yuboring (matn, rasm yoki ovoz bo'lishi mumkin).",
        reply_markup=ReplyKeyboardRemove(),
    )
    return WAIT_REPORT


async def receive_phone_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    phone_text = (update.message.text or "").strip()
    digits = "".join(ch for ch in phone_text if ch.isdigit() or ch == "+")
    if len(digits) < 7:
        await update.message.reply_text("Telefon raqami noto‘g‘ri ko‘rinyapti. Qayta yuboring yoki tugmadan foydalaning.")
        return ASK_PHONE

    context.user_data["phone"] = phone_text
    await update.message.reply_text(
        "✅ Rahmat! Endi murojaatingizni yozib yuboring (matn, rasm yoki ovoz bo'lishi mumkin).",
        reply_markup=ReplyKeyboardRemove(),
    )
    return WAIT_REPORT


async def receive_report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat

    phone = context.user_data.get("phone", "—")
    full_name = " ".join(filter(None, [user.first_name, user.last_name])) or \
                (user.username and f"@{user.username}") or "—"
    username = f"@{user.username}" if user and user.username else "—"
    dt = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Merge header + user’s report text into one message
    report_text = update.message.text or "(no text)"  # fallback if they only send text
    merged = (
        "📨 Yangi murojaat\n"
        f"👤 Ism: {full_name}\n"
        f"🆔 Username: {username}\n"
        f"📱 Telefon: {phone}\n"
        f"🕒 Vaqt: {dt}\n"
        f"💬 Chat ID: {chat.id}\n\n"
        f"📄 Xabar:\n{report_text}"
    )

    try:
        await context.bot.send_message(chat_id=CHANNEL_ID, text=merged)
    except Exception as e:
        await update.message.reply_text(f"❗ Kanalga yuborishda xatolik: {e}")
        return WAIT_REPORT

    await update.message.reply_text("✅ sizning murojaatingiz qabul qilindi")
    return WAIT_REPORT



async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Bekor qilindi. /start bilan qayta boshlashingiz mumkin.", reply_markup=ReplyKeyboardRemove())
    return ConversationHandler.END


def main():
    app = Application.builder().token(BOT_TOKEN).build()

    conv = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            ASK_PHONE: [
                MessageHandler(filters.CONTACT, receive_contact),
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_phone_text),
            ],
            WAIT_REPORT: [
                MessageHandler(~filters.COMMAND, receive_report),
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )

    app.add_handler(conv)
    app.add_handler(CommandHandler("test", test_cmd))

    log.info("Bot is running...")
    app.run_polling(close_loop=False)


if __name__ == "__main__":
    main()
