import asyncio
import logging
import os
import re
import json
from contextlib import suppress
from typing import Dict, Any

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    CallbackQuery,
    Message,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State

# -----------------------------
# 🔧 Настройки (редактируйте под себя)
# -----------------------------
# Токен бота (обязательно)
BOT_TOKEN = os.getenv("BOT_TOKEN", "8413289139:AAEXU1gHrZjUJ9rwLpkouY0rbH5Dpt3bdxA")

# Номер карты для оплаты (обязательно)
CARD_NUMBER = os.getenv("CARD_NUMBER", "2202 2081 9155 6324")

# Username администратора (без @). Пример: my_admin. Нужен для кнопки "написать администратору"
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "dimayupi_fteam")

# Числовой ID администратора (не обязательно, но полезно для пересылки скриншотов)
# Узнать можно, написав любому боту @userinfobot / @getidsbot, либо поймав апдейт.
ADMIN_ID = int(os.getenv("ADMIN_ID", "6172948119"))

# Список товаров по донату. Можно редактировать/расширять.
SERVICES = [
    {"id": "gems30", "name": "💎 30 Кристаллов", "price": "20₽"},
    {"id": "gems80", "name": "💎 80 Кристаллов", "price": "40₽"},
    {"id": "gems170", "name": "💎 170 Кристаллов", "price": "70₽"},
    {"id": "gems360", "name": "💎 360 Кристаллов", "price": "90₽"},
    {"id": "gems950", "name": "💎 950 Кристаллов", "price": "125₽"},
    {"id": "gems2000", "name": "💎 2000 Кристаллов", "price": "180₽"},
    {"id": "gems2500", "name": "💎 2500 Кристаллов", "price": "225₽"},
    {"id": "gems4000", "name": "💎 4000 Кристаллов", "price": "300₽"},
    {"id": "gems10000", "name": "💎 10000 Кристаллов", "price": "385₽"},
    {"id": "gems999999", "name": "💎 999999 Кристаллов", "price": "799₽"},
    {"id": "vip1", "name": "Венс Премиус", "price": "60₽ / мес."},
    {"id": "fighters", "name": "🛡️ Бойцы", "price": ""},
]

# Список редкостей бойцов с ценами и списками
FIGHTERS_RARITIES = [
    {"id": "path", "name": "Награда пути к славе", "price": "10₽", "fighters": ["Нита", "Кольт", "Булл", "Джесси", "Брок", "Динамайк", "Бо", "Тик", "8-Бит", "ЭМЗ"]},
    {"id": "rare", "name": "Редкий", "price": "15₽", "fighters": ["Эль Примо", "Барли", "Поко", "Роза"]},
    {"id": "super_rare", "name": "Сверхредкий", "price": "25₽", "fighters": ["Рико", "Дэррил", "Пенни", "Карл", "Джеки"]},
    {"id": "epic", "name": "Эпический", "price": "40₽", "fighters": ["Пэм", "Биби", "Беа", "Нани", "Пайпер", "Френк"]},
    {"id": "mythic", "name": "Мифический", "price": "50₽", "fighters": ["Мортис", "Макс", "Тара", "Джин", "Мистер П", "Спраут"]},
    {"id": "legendary", "name": "Легендарный", "price": "75₽", "fighters": ["Спайк", "Ворон", "Леон", "Сэнди", "Амбер"]},
    {"id": "chromatic", "name": "Хроматический", "price": "90₽", "fighters": ["Гэйл", "Колетт", "Вольт"]},
]

# Файл, куда будем складывать теги игроков (переживает перезапуск бота)
DATA_FILE = os.getenv("DATA_FILE", "user_tags.json")

# -----------------------------
# 🧱 FSM состояния
# -----------------------------
class OrderStates(StatesGroup):
    choosing_product = State()
    choosing_rarity = State()  # Новое: выбор редкости бойца
    choosing_fighter = State()  # Новое: выбор конкретного бойца
    waiting_for_tag = State()
    confirming = State()

# -----------------------------
# 💾 Простое хранение тегов и заказов
# -----------------------------
class Store:
    def __init__(self, path: str):
        self.path = path
        self._data: Dict[str, Any] = {}
        self._load()

    def _load(self):
        if os.path.exists(self.path):
            with open(self.path, "r", encoding="utf-8") as f:
                with suppress(Exception):
                    self._data = json.load(f)
        else:
            self._data = {}

    def _save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def set_tag(self, user_id: int, tag: str):
        uid = str(user_id)
        self._data.setdefault(uid, {})
        self._data[uid]["tag"] = tag
        self._save()

    def get_tag(self, user_id: int) -> str | None:
        return self._data.get(str(user_id), {}).get("tag")

store = Store(DATA_FILE)

# -----------------------------
# 🧰 Утилиты
# -----------------------------
TAG_REGEX = re.compile(r"^#[A-Za-z0-9]+$")


def validate_tag(tag: str) -> bool:
    return bool(TAG_REGEX.match(tag.strip()))


def services_keyboard() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for s in SERVICES:
        kb.button(text=f"{s['name']} — {s['price']}", callback_data=f"pick:{s['id']}")
    kb.adjust(1)
    return kb.as_markup()


def rarities_keyboard() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for r in FIGHTERS_RARITIES:
        kb.button(text=f"{r['name']} — {r['price']}", callback_data=f"rarity:{r['id']}")
    kb.button(text="Отмена", callback_data="cancel")
    kb.adjust(1)
    return kb.as_markup()


def fighters_keyboard(rarity_id: str) -> InlineKeyboardMarkup:
    rarity = next((r for r in FIGHTERS_RARITIES if r["id"] == rarity_id), None)
    if not rarity:
        return None
    kb = InlineKeyboardBuilder()
    for fighter in rarity["fighters"]:
        kb.button(text=fighter, callback_data=f"fighter:{rarity_id}:{fighter}")
    kb.button(text="Назад", callback_data="back_to_rarities")
    kb.button(text="Отмена", callback_data="cancel")
    kb.adjust(1)
    return kb.as_markup()


def confirm_keyboard() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="Изменить тэг", callback_data="change_tag")
    kb.button(text="Оплатить", callback_data="pay")
    kb.button(text="Отмена", callback_data="cancel")
    kb.adjust(2, 1)
    return kb.as_markup()


def admin_contact_keyboard() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if ADMIN_USERNAME and ADMIN_USERNAME != "your_username":
        kb.button(
            text="Написать администратору",
            url=f"https://t.me/{ADMIN_USERNAME}",
        )
    if ADMIN_ID:
        kb.button(
            text="Открыть профиль администратора",
            url=f"tg://user?id={ADMIN_ID}",
        )
    return kb.as_markup()

# -----------------------------
# 🚀 Инициализация
# -----------------------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher(storage=MemoryStorage())

# -----------------------------
# 👋 /start и /donate
# -----------------------------
@dp.message(CommandStart())
async def on_start(message: Message, state: FSMContext):
    text = (
        "👋 Приветствуем тебя в нашем боте по покупке игровой валюты WensBrawl!\n\n"
        "🚀 Доступная команда - /donate"
    )
    await state.clear()
    await message.answer(text)


@dp.message(Command("donate"))
async def donate(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(OrderStates.choosing_product)
    await message.answer(
        "Выбери услугу по донату:", reply_markup=services_keyboard()
    )

# -----------------------------
# 🧾 Выбор товара
# -----------------------------
@dp.callback_query(F.data.startswith("pick:"))
async def pick_product(cb: CallbackQuery, state: FSMContext):
    product_id = cb.data.split(":", 1)[1]
    product = next((s for s in SERVICES if s["id"] == product_id), None)
    if not product:
        await cb.answer("Товар не найден", show_alert=True)
        return

    await state.update_data(product=product)

    if product_id == "fighters":
        # Переходим к выбору редкости для бойцов
        await state.set_state(OrderStates.choosing_rarity)
        await cb.message.edit_text(
            "Выбери редкость бойца:", reply_markup=rarities_keyboard()
        )
        await cb.answer()
        return

    saved_tag = store.get_tag(cb.from_user.id)
    prompt = (
        "Отправь, пожалуйста, свой игровой #тэг (например, <code>#AB12CD3</code>).\n\n"
        "Если ты ошибёшься, тэг можно будет изменить перед оплатой."
    )
    if saved_tag:
        prompt += f"\n\nУ тебя уже сохранён тэг: <b>{saved_tag}</b>. Можешь отправить новый или подтвердить его."

    await cb.message.edit_text(
        (
            f"Ты выбрал(а): <b>{product['name']}</b> — <b>{product['price']}</b>\n\n"
            + prompt
        ),
        reply_markup=None,
    )
    await state.set_state(OrderStates.waiting_for_tag)
    await cb.answer()

# -----------------------------
# 🌟 Выбор редкости бойца
# -----------------------------
@dp.callback_query(OrderStates.choosing_rarity, F.data.startswith("rarity:"))
async def pick_rarity(cb: CallbackQuery, state: FSMContext):
    rarity_id = cb.data.split(":", 1)[1]
    rarity = next((r for r in FIGHTERS_RARITIES if r["id"] == rarity_id), None)
    if not rarity:
        await cb.answer("Редкость не найдена", show_alert=True)
        return

    await state.update_data(rarity=rarity)

    await cb.message.edit_text(
        f"Выбери бойца из редкости <b>{rarity['name']}</b> ({rarity['price']}):",
        reply_markup=fighters_keyboard(rarity_id)
    )
    await state.set_state(OrderStates.choosing_fighter)
    await cb.answer()

@dp.callback_query(OrderStates.choosing_rarity, F.data == "cancel")
@dp.callback_query(OrderStates.choosing_fighter, F.data == "cancel")
async def cancel(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await cb.message.edit_text("Заказ отменён. Можешь начать заново: /donate")
    await cb.answer()

@dp.callback_query(OrderStates.choosing_fighter, F.data == "back_to_rarities")
async def back_to_rarities(cb: CallbackQuery, state: FSMContext):
    await state.set_state(OrderStates.choosing_rarity)
    await cb.message.edit_text(
        "Выбери редкость бойца:", reply_markup=rarities_keyboard()
    )
    await cb.answer()

# -----------------------------
# 🥊 Выбор конкретного бойца
# -----------------------------
@dp.callback_query(OrderStates.choosing_fighter, F.data.startswith("fighter:"))
async def pick_fighter(cb: CallbackQuery, state: FSMContext):
    parts = cb.data.split(":", 2)
    rarity_id = parts[1]
    fighter_name = parts[2]

    data = await state.get_data()
    rarity = data.get("rarity")
    if not rarity or rarity["id"] != rarity_id or fighter_name not in rarity["fighters"]:
        await cb.answer("Боец не найден", show_alert=True)
        return

    # Формируем кастомный product для бойца
    product = {
        "name": f"Боец: {fighter_name} ({rarity['name']})",
        "price": rarity["price"]
    }
    await state.update_data(product=product)

    saved_tag = store.get_tag(cb.from_user.id)
    prompt = (
        "Отправь, пожалуйста, свой игровой #тэг (например, <code>#AB12CD3</code>).\n\n"
        "Если ты ошибёшься, тэг можно будет изменить перед оплатой."
    )
    if saved_tag:
        prompt += f"\n\nУ тебя уже сохранён тэг: <b>{saved_tag}</b>. Можешь отправить новый или подтвердить его."

    await cb.message.edit_text(
        (
            f"Ты выбрал(а): <b>{product['name']}</b> — <b>{product['price']}</b>\n\n"
            + prompt
        ),
        reply_markup=None,
    )
    await state.set_state(OrderStates.waiting_for_tag)
    await cb.answer()

# -----------------------------
# #️⃣ Приём/изменение тега
# -----------------------------
@dp.message(OrderStates.waiting_for_tag, F.text)
async def receive_tag(message: Message, state: FSMContext):
    tag = message.text.strip()
    if not validate_tag(tag):
        await message.reply(
            "Похоже, тэг неверный. Он должен начинаться с <b>#</b> и содержать только латинские буквы и цифры.\n"
            "Пример: <code>#AB12CD3</code>"
        )
        return

    store.set_tag(message.from_user.id, tag)

    data = await state.get_data()
    product = data.get("product")

    summary = (
        "<b>Проверь заказ:</b>\n"
        f"Товар: <b>{product['name']}</b>\n"
        f"Цена: <b>{product['price']}</b>\n"
        f"Тэг игрока: <b>{tag}</b>"
    )
    await state.set_state(OrderStates.confirming)
    await message.reply(summary, reply_markup=confirm_keyboard())


@dp.callback_query(OrderStates.confirming, F.data == "change_tag")
async def change_tag(cb: CallbackQuery, state: FSMContext):
    await state.set_state(OrderStates.waiting_for_tag)
    await cb.message.edit_text(
        "Отправь новый игровой #тэг (например, <code>#AB12CD3</code>).",
        reply_markup=None,
    )
    await cb.answer()

# -----------------------------
# 💳 Оплата
# -----------------------------
@dp.callback_query(OrderStates.confirming, F.data == "pay")
async def pay(cb: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    product = data.get("product")
    tag = store.get_tag(cb.from_user.id) or "—"

    pay_text = (
        "<b>Данные для оплаты</b>\n\n"
        f"Товар: <b>{product['name']}</b>\n"
        f"Цена: <b>{product['price']}</b>\n"
        f"Тэг игрока: <b>{tag}</b>\n\n"
        f"Оплата на карту: <code>{CARD_NUMBER}</code>\n\n"
        "После оплаты отправь, пожалуйста, скрин подтверждения <u>в личные сообщения администратору</u>."
    )

    await cb.message.edit_text(pay_text, reply_markup=admin_contact_keyboard())

    # Дополнительно: разрешим прислать скрин прямо боту — мы перешлём админу.
    extra = (
        "\n\nЛибо можешь отправить скриншот сюда — я перешлю администратору."
        if ADMIN_ID
        else ""
    )
    with suppress(Exception):
        await cb.message.answer(
            "Когда будет готово, просто пришли фото/скриншот переводa этим сообщением." + extra
        )

    await cb.answer("Информация об оплате отправлена")


@dp.callback_query(F.data == "cancel")
async def cancel(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await cb.message.edit_text("Заказ отменён. Можешь начать заново: /donate")
    await cb.answer()

# -----------------------------
# 🖼️ Пересылка скринов админу (опционально)
# -----------------------------
@dp.message(F.photo)
async def forward_screenshot(message: Message, state: FSMContext):
    if not ADMIN_ID:
        await message.reply(
            "Спасибо! Но на этом боте нет пересылки скринов. Пожалуйста, пришли скрин администратору в личные сообщения.",
            reply_markup=admin_contact_keyboard(),
        )
        return

    data = await state.get_data()
    product = data.get("product")
    tag = store.get_tag(message.from_user.id) or "—"

    caption = (
        f"Скрин оплаты от @{message.from_user.username or message.from_user.id}\n"
        f"Товар: {product['name'] if product else '—'}\n"
        f"Цена: {product['price'] if product else '—'}\n"
        f"Тэг: {tag}"
    )

    with suppress(Exception):
        await message.forward(chat_id=ADMIN_ID)
        # Отдельно продублируем с подписью, чтобы админу было удобнее
        photo = message.photo[-1]
        await bot.send_photo(chat_id=ADMIN_ID, photo=photo.file_id, caption=caption)

    await message.reply(
        "Принято! Я отправил скрин администратору. Если нужно — напиши ему напрямую.",
        reply_markup=admin_contact_keyboard(),
    )

# -----------------------------
# 🧯 Фолбэк на любой другой текст в процессе оформления
# -----------------------------
@dp.message()
async def fallback(message: Message):
    if message.text and message.text.strip().startswith("#") and not validate_tag(message.text.strip()):
        await message.reply("Проверь формат тэга. Пример: <code>#AB12CD3</code>")
        return
    await message.reply("Не понял команду. Для оформления доната используй /donate")

# -----------------------------
# ▶️ Точка входа
# -----------------------------
async def main():
    if not BOT_TOKEN or BOT_TOKEN == "PASTE_YOUR_TELEGRAM_BOT_TOKEN_HERE":
        raise RuntimeError("Укажите BOT_TOKEN через переменные окружения или прямо в коде")

    logging.info("Bot starting...")
    await dp.start_polling(bot, close_bot_session=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        print("Bot stopped")
