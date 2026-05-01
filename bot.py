import asyncio
import datetime
import httpx
import logging

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    CommandHandler,
    filters,
)

# ================= ЛОГИ =================
logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO
)

logger = logging.getLogger(__name__)

# ================= НАСТРОЙКИ =================
BOT_TOKEN = os.getenv("BOT_TOKEN")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_TOKEN")

ADMIN_PASSWORD = "88002223555"
authorized_users = set()
admin_chat_id = None

CHANNEL_ID = "@door404_news"

# ================= СОСТОЯНИЕ =================
user_state = {"mode": "idle"}

current_post = {
    "text": "",
    "status": "idle",
    "deadline": None
}

# ================= КЛАВИАТУРА =================
def get_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔁 Перегенерировать", callback_data="regen")],
        [InlineKeyboardButton("✏️ Редактировать", callback_data="edit")],
        [InlineKeyboardButton("⚙️ Донастройка", callback_data="tune")],
        [InlineKeyboardButton("✅ Опубликовать", callback_data="approve")],
        [InlineKeyboardButton("❌ Отменить", callback_data="reject")]
    ])

# ================= START =================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Привет!\n\n"
        "Доступ:\n"
        "/login пароль\n\n"
        "Создать пост:\n"
        "/post тема\n"
        "/idea (придумать тему и пост автоматически)"
    )

# ================= LOGIN =================
async def handle_login(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global admin_chat_id

    user_id = update.effective_user.id
    text = update.message.text

    logger.info(f"LOGIN attempt {user_id}")

    parts = text.split(maxsplit=1)

    if len(parts) < 2:
        await update.message.reply_text("Используй: /login пароль")
        return

    password = parts[1].strip()

    if password == ADMIN_PASSWORD:
        authorized_users.add(user_id)
        admin_chat_id = user_id

        logger.info(f"LOGIN success {user_id}")
        await update.message.reply_text("✅ Доступ разрешён")
    else:
        logger.warning(f"LOGIN fail {user_id}")
        await update.message.reply_text("❌ Неверный пароль")

# ================= ИИ =================
async def generate_post(custom_prompt=None):
    base_prompt = """
Ты пишешь пост для Telegram.

Стиль:
- живой
- дерзкий
- без воды

Структура:
- сильный хук
- основная мысль
- короткий вывод

Объем: 800–1200 символов
"""

    if custom_prompt:
        base_prompt += f"\n\nТема поста: {custom_prompt}"

    try:
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "inclusionai/ling-2.6-flash:free",
                    "messages": [{"role": "user", "content": base_prompt}],
                },
            )

        data = r.json()
        return data["choices"][0]["message"]["content"]

    except Exception as e:
        logger.error(f"GEN ERROR: {e}")
        return f"Ошибка генерации 😢 ({e})"

# ================= /IDEA =================
async def idea_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    if user_id not in authorized_users:
        await update.message.reply_text("⛔ Нет доступа")
        return

    logger.info(f"/idea from {user_id}")

    prompt = """
Придумай НОВУЮ тему для Telegram-поста, которая:
- подходит стилю канала (дерзкий, живой, без воды)
- не повторяет старые темы
- отражает реальную жизнь, поведение людей, цифровую эпоху

Сначала придумай тему, затем сразу напиши пост.
"""

    await update.message.reply_text("🧠 Придумываю тему и пост...")

    text = await generate_post(prompt)

    current_post["text"] = text
    current_post["status"] = "pending"

    await update.message.reply_text(text, reply_markup=get_keyboard())

# ================= /POST =================
async def post_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    if user_id not in authorized_users:
        await update.message.reply_text("⛔ Нет доступа")
        return

    prompt = " ".join(context.args)

    if not prompt:
        await update.message.reply_text("Напиши так:\n/post тема")
        return

    logger.info(f"/post from {user_id}: {prompt}")

    await update.message.reply_text("⏳ Генерирую пост...")

    text = await generate_post(prompt)

    current_post["text"] = text
    current_post["status"] = "pending"

    await update.message.reply_text(text, reply_markup=get_keyboard())

# ================= BUTTONS =================
async def handle_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    data = query.data

    if user_id not in authorized_users:
        await query.message.reply_text("⛔ Нет доступа")
        return

    if data == "regen":
        current_post["text"] = await generate_post()
        await query.message.edit_text(current_post["text"], reply_markup=get_keyboard())

    elif data == "edit":
        user_state["mode"] = "editing"
        await query.message.reply_text("Пришли новый текст")

    elif data == "tune":
        user_state["mode"] = "tuning"
        await query.message.reply_text("Что изменить?")

    elif data == "approve":
        await context.bot.send_message(chat_id=CHANNEL_ID, text=current_post["text"])
        current_post["status"] = "approved"
        await query.message.reply_text("Опубликовано ✅")

    elif data == "reject":
        current_post["status"] = "rejected"
        await query.message.reply_text("Отменено ❌")

# ================= MESSAGES =================
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    text = update.message.text

    if user_id not in authorized_users:
        return

    if user_state["mode"] == "editing":
        current_post["text"] = text
        user_state["mode"] = "idle"

        await update.message.reply_text("Обновил:")
        await update.message.reply_text(text, reply_markup=get_keyboard())

    elif user_state["mode"] == "tuning":
        new_text = await generate_post(text)
        current_post["text"] = new_text
        user_state["mode"] = "idle"

        await update.message.reply_text("Обновлено:")
        await update.message.reply_text(new_text, reply_markup=get_keyboard())

# ================= MAIN =================
def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("login", handle_login))
    app.add_handler(CommandHandler("post", post_command))
    app.add_handler(CommandHandler("idea", idea_command))
    app.add_handler(CallbackQueryHandler(handle_buttons))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info("Bot started 🚀")

    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
