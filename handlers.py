import asyncio
import re

from aiogram import Router, F, Bot
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    ReplyKeyboardMarkup,
    KeyboardButton,
    LabeledPrice,
    PreCheckoutQuery,
)

import db

router = Router()


class Form(StatesGroup):
    waiting_habit_name = State()
    waiting_reminder_time = State()


SUBSCRIPTION_PRICE_STARS = 99
TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
HABIT_TEMPLATES = ["💧 Пить воду", "📖 Читать 10 минут", "🏃 Спорт", "🧘 Медитация"]
CELL_SYMBOLS = {"done": "✅", "frozen": "❄️", "empty": "⬜"}

BTN_ADD = "➕ Добавить привычку"
BTN_LIST = "📋 Мои привычки"
BTN_REMOVE = "🗑 Удалить привычку"
BTN_FREEZE = "❄️ Заморозить стрик"
BTN_FOCUS = "🎯 Фокус 25 мин"
BTN_STATS = "📊 Статистика"
BTN_SETTIME = "⏰ Время напоминаний"
BTN_INVITE = "👥 Пригласить друга"
BTN_SUBSCRIBE = "💎 Подписка"


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_ADD), KeyboardButton(text=BTN_LIST)],
            [KeyboardButton(text=BTN_REMOVE), KeyboardButton(text=BTN_FREEZE)],
            [KeyboardButton(text=BTN_FOCUS), KeyboardButton(text=BTN_STATS)],
            [KeyboardButton(text=BTN_SETTIME), KeyboardButton(text=BTN_INVITE)],
            [KeyboardButton(text=BTN_SUBSCRIBE)],
        ],
        resize_keyboard=True,
    )


def habits_keyboard(user_id: int) -> InlineKeyboardMarkup:
    habits = db.get_habits(user_id)
    rows = [
        [InlineKeyboardButton(
            text=f"✅ {h['name']} (стрик {h['streak']})",
            callback_data=f"done:{h['id']}",
        )]
        for h in habits
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def remove_keyboard(user_id: int) -> InlineKeyboardMarkup:
    habits = db.get_habits(user_id)
    rows = [
        [InlineKeyboardButton(text=f"🗑 {h['name']}", callback_data=f"del:{h['id']}")]
        for h in habits
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def freeze_keyboard(user_id: int) -> InlineKeyboardMarkup:
    habits = db.get_habits(user_id)
    rows = [
        [InlineKeyboardButton(text=f"❄️ {h['name']}", callback_data=f"freeze:{h['id']}")]
        for h in habits
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def templates_keyboard() -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=t, callback_data=f"tmpl:{t}")] for t in HABIT_TEMPLATES]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _try_add_habit(user_id: int, name: str) -> str:
    user = db.get_or_create_user(user_id)
    if not db.is_premium(user) and db.count_habits(user_id) >= db.FREE_HABIT_LIMIT:
        return (
            "На бесплатном тарифе можно вести только 1 привычку.\n"
            "Оформи подписку через /subscribe, чтобы добавлять больше."
        )
    db.add_habit(user_id, name)
    return f"Добавил привычку «{name}». Отмечай выполнение через /habits"


# --- shared flows (called by both slash-commands and menu buttons) ---

async def _addhabit_flow(message: Message, state: FSMContext, name: str | None):
    name = (name or "").strip()
    if not name:
        await state.set_state(Form.waiting_habit_name)
        await message.answer("Напиши название привычки следующим сообщением (или /cancel, чтобы отменить):")
        return
    await state.clear()
    await message.answer(_try_add_habit(message.from_user.id, name))


async def _settime_flow(message: Message, state: FSMContext, hhmm_arg: str | None):
    user = db.get_or_create_user(message.from_user.id)
    if not db.is_premium(user):
        await state.clear()
        await message.answer(
            "Кастомное время напоминаний доступно по подписке (/subscribe).\n"
            "Сейчас напоминания приходят в 09:00 по умолчанию."
        )
        return

    hhmm = (hhmm_arg or "").strip()
    if not hhmm:
        await state.set_state(Form.waiting_reminder_time)
        await message.answer("Напиши время в формате ЧЧ:ММ, например 09:30 (или /cancel):")
        return
    await state.clear()
    if not TIME_RE.match(hhmm):
        await message.answer("Использование: /settime 09:30 (формат ЧЧ:ММ)")
        return
    db.set_reminder_time(message.from_user.id, hhmm)
    await message.answer(f"Готово! Буду напоминать в {hhmm}.")


async def _show_habits(message: Message, state: FSMContext):
    await state.clear()
    db.get_or_create_user(message.from_user.id)
    habits = db.get_habits(message.from_user.id)
    if not habits:
        await message.answer("У тебя пока нет привычек. Добавь через /addhabit")
        return
    await message.answer(
        "Твои привычки — нажми, чтобы отметить выполнение сегодня:",
        reply_markup=habits_keyboard(message.from_user.id),
    )


async def _show_removehabit(message: Message, state: FSMContext):
    await state.clear()
    habits = db.get_habits(message.from_user.id)
    if not habits:
        await message.answer("У тебя нет привычек для удаления.")
        return
    await message.answer("Выбери привычку для удаления:", reply_markup=remove_keyboard(message.from_user.id))


async def _show_freeze(message: Message, state: FSMContext):
    await state.clear()
    user = db.get_or_create_user(message.from_user.id)
    if not db.is_premium(user):
        await message.answer(
            "Заморозка стрика доступна по подписке (/subscribe).\n"
            "Раз в 7 дней можно пропустить день без потери прогресса."
        )
        return
    if not db.can_freeze(user):
        await message.answer("Заморозку уже использовали недавно — она доступна раз в 7 дней.")
        return
    habits = db.get_habits(message.from_user.id)
    if not habits:
        await message.answer("У тебя нет привычек, которые можно заморозить.")
        return
    await message.answer(
        "Какую привычку заморозить на сегодня?",
        reply_markup=freeze_keyboard(message.from_user.id),
    )


async def _start_focus(message: Message, bot: Bot, state: FSMContext, minutes: int):
    await state.clear()
    await message.answer(f"Фокус-сессия на {minutes} мин запущена. Отвлекаться нельзя! 🎯")

    async def notify_later():
        await asyncio.sleep(minutes * 60)
        await bot.send_message(message.chat.id, f"⏰ Время вышло! {minutes} мин фокуса завершены. Отличная работа!")

    asyncio.create_task(notify_later())


async def _show_stats(message: Message, state: FSMContext):
    await state.clear()
    user = db.get_or_create_user(message.from_user.id)
    if not db.is_premium(user):
        await message.answer(
            "Подробная статистика доступна по подписке.\n"
            "Оформи через /subscribe — это откроет полную аналитику и безлимит привычек."
        )
        return

    calendar = db.get_week_calendar(message.from_user.id)
    if not calendar:
        await message.answer("Пока нет данных. Добавь привычки через /addhabit")
        return

    lines = ["📊 Твоя неделя (7 дней назад → сегодня):"]
    for h in calendar:
        row = "".join(CELL_SYMBOLS[c] for c in h["cells"])
        lines.append(f"{h['name']} — стрик {h['streak']}\n{row}")
    await message.answer("\n\n".join(lines))


async def _show_invite(message: Message, bot: Bot, state: FSMContext):
    await state.clear()
    db.get_or_create_user(message.from_user.id)
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start={message.from_user.id}"
    await message.answer(
        f"Зови друзей — и каждый из вас получит +{db.REFERRAL_BONUS_DAYS} дня пробного периода:\n{link}"
    )


async def _show_subscribe(message: Message, bot: Bot, state: FSMContext):
    await state.clear()
    await bot.send_invoice(
        chat_id=message.chat.id,
        title="Подписка на месяц",
        description="Безлимит привычек, полная статистика, заморозка стрика и кастомное время напоминаний на 30 дней.",
        payload=f"subscription:{message.from_user.id}",
        currency="XTR",
        prices=[LabeledPrice(label="Подписка на 30 дней", amount=SUBSCRIPTION_PRICE_STARS)],
    )


# --- /start & /help ---

@router.message(Command("start"))
async def cmd_start(message: Message, command: CommandObject, bot: Bot, state: FSMContext):
    await state.clear()
    is_new = not db.user_exists(message.from_user.id)
    db.get_or_create_user(message.from_user.id)

    bonus_note = ""
    if is_new and command.args:
        ref_id_raw = command.args.strip()
        if ref_id_raw.isdigit():
            ref_id = int(ref_id_raw)
            if ref_id != message.from_user.id and db.user_exists(ref_id):
                db.add_trial_bonus_days(message.from_user.id, db.REFERRAL_BONUS_DAYS)
                db.add_trial_bonus_days(ref_id, db.REFERRAL_BONUS_DAYS)
                bonus_note = f"\n🎁 Ты пришёл по приглашению — держи +{db.REFERRAL_BONUS_DAYS} дня пробного периода!"
                try:
                    await bot.send_message(
                        ref_id,
                        f"🎉 Твой друг присоединился по твоей ссылке! +{db.REFERRAL_BONUS_DAYS} дня пробного периода тебе.",
                    )
                except Exception:
                    pass

    await message.answer(
        "Привет! Я помогу тебе держать привычки и фокус под контролем.\n\n"
        f"У тебя {db.TRIAL_DAYS} дней бесплатного пробного периода со всеми функциями."
        f"{bonus_note}\n\n"
        "Пользуйся меню внизу экрана — команды тоже работают, если так привычнее.\n"
        "/cancel — отменить текущий ввод",
        reply_markup=main_menu_keyboard(),
    )

    if is_new:
        await message.answer(
            "Хочешь быстро начать? Выбери привычку из списка, или добавь свою через "
            f"«{BTN_ADD}»:",
            reply_markup=templates_keyboard(),
        )


@router.message(Command("help"))
async def cmd_help(message: Message, command: CommandObject, bot: Bot, state: FSMContext):
    await cmd_start(message, command, bot, state)


# --- add habit ---

@router.message(Command("addhabit"))
async def cmd_addhabit(message: Message, command: CommandObject, state: FSMContext):
    await _addhabit_flow(message, state, command.args)


@router.message(F.text == BTN_ADD)
async def btn_addhabit(message: Message, state: FSMContext):
    await _addhabit_flow(message, state, None)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    if await state.get_state() is None:
        await message.answer("Нечего отменять.")
        return
    await state.clear()
    await message.answer("Отменено.")


@router.callback_query(F.data.startswith("tmpl:"))
async def cb_template(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    name = callback.data.split(":", 1)[1]
    text = _try_add_habit(callback.from_user.id, name)
    await callback.answer()
    await callback.message.answer(text)


# --- habits list / done ---

@router.message(Command("habits"))
async def cmd_habits(message: Message, state: FSMContext):
    await _show_habits(message, state)


@router.message(F.text == BTN_LIST)
async def btn_habits(message: Message, state: FSMContext):
    await _show_habits(message, state)


@router.callback_query(F.data.startswith("done:"))
async def cb_done(callback: CallbackQuery):
    habit_id = int(callback.data.split(":", 1)[1])
    streak, already = db.mark_habit_done(habit_id, callback.from_user.id)
    if streak is None:
        await callback.answer("Привычка не найдена", show_alert=True)
        return
    if already:
        await callback.answer("Уже отмечено сегодня ✅")
    else:
        await callback.answer(f"Отлично! Стрик: {streak} 🔥")
    await callback.message.edit_reply_markup(reply_markup=habits_keyboard(callback.from_user.id))


# --- remove habit ---

@router.message(Command("removehabit"))
async def cmd_removehabit(message: Message, state: FSMContext):
    await _show_removehabit(message, state)


@router.message(F.text == BTN_REMOVE)
async def btn_removehabit(message: Message, state: FSMContext):
    await _show_removehabit(message, state)


@router.callback_query(F.data.startswith("del:"))
async def cb_del(callback: CallbackQuery):
    habit_id = int(callback.data.split(":", 1)[1])
    ok = db.remove_habit(habit_id, callback.from_user.id)
    await callback.answer("Удалено" if ok else "Не найдено")
    await callback.message.edit_reply_markup(reply_markup=remove_keyboard(callback.from_user.id))


# --- freeze streak ---

@router.message(Command("freeze"))
async def cmd_freeze(message: Message, state: FSMContext):
    await _show_freeze(message, state)


@router.message(F.text == BTN_FREEZE)
async def btn_freeze(message: Message, state: FSMContext):
    await _show_freeze(message, state)


@router.callback_query(F.data.startswith("freeze:"))
async def cb_freeze(callback: CallbackQuery):
    habit_id = int(callback.data.split(":", 1)[1])
    status, streak = db.freeze_habit(callback.from_user.id, habit_id)
    if status == "cooldown":
        await callback.answer("Заморозка доступна раз в 7 дней — уже использована.", show_alert=True)
    elif status == "not_found":
        await callback.answer("Привычка не найдена", show_alert=True)
    elif status == "already_done":
        await callback.answer("Она уже отмечена сегодня, замораживать не нужно.")
    else:
        await callback.answer(f"❄️ Стрик заморожен ({streak}). Продолжай завтра!", show_alert=True)
        await callback.message.edit_reply_markup(reply_markup=freeze_keyboard(callback.from_user.id))


# --- focus ---

@router.message(Command("focus"))
async def cmd_focus(message: Message, command: CommandObject, bot: Bot, state: FSMContext):
    minutes = 25
    if command.args:
        try:
            minutes = max(1, min(120, int(command.args.strip())))
        except ValueError:
            await message.answer("Использование: /focus 25")
            return
    await _start_focus(message, bot, state, minutes)


@router.message(F.text == BTN_FOCUS)
async def btn_focus(message: Message, bot: Bot, state: FSMContext):
    await _start_focus(message, bot, state, 25)


# --- stats ---

@router.message(Command("stats"))
async def cmd_stats(message: Message, state: FSMContext):
    await _show_stats(message, state)


@router.message(F.text == BTN_STATS)
async def btn_stats(message: Message, state: FSMContext):
    await _show_stats(message, state)


# --- reminder time ---

@router.message(Command("settime"))
async def cmd_settime(message: Message, command: CommandObject, state: FSMContext):
    await _settime_flow(message, state, command.args)


@router.message(F.text == BTN_SETTIME)
async def btn_settime(message: Message, state: FSMContext):
    await _settime_flow(message, state, None)


# --- invite ---

@router.message(Command("invite"))
async def cmd_invite(message: Message, bot: Bot, state: FSMContext):
    await _show_invite(message, bot, state)


@router.message(F.text == BTN_INVITE)
async def btn_invite(message: Message, bot: Bot, state: FSMContext):
    await _show_invite(message, bot, state)


# --- subscribe / payment ---

@router.message(Command("subscribe"))
async def cmd_subscribe(message: Message, bot: Bot, state: FSMContext):
    await _show_subscribe(message, bot, state)


@router.message(F.text == BTN_SUBSCRIBE)
async def btn_subscribe(message: Message, bot: Bot, state: FSMContext):
    await _show_subscribe(message, bot, state)


@router.pre_checkout_query()
async def process_pre_checkout(pre_checkout_query: PreCheckoutQuery):
    await pre_checkout_query.answer(ok=True)


@router.message(F.successful_payment)
async def process_successful_payment(message: Message):
    new_end = db.extend_subscription(message.from_user.id)
    await message.answer(
        f"Спасибо за подписку! Активна до {new_end.strftime('%d.%m.%Y')}.\n"
        "Теперь доступны безлимит привычек, статистика, заморозка стрика и /settime."
    )


# --- FSM text capture (must stay after all command/button handlers above) ---

@router.message(Form.waiting_habit_name)
async def process_habit_name(message: Message, state: FSMContext):
    await state.clear()
    name = (message.text or "").strip()
    if not name:
        await message.answer("Название не может быть пустым. Попробуй /addhabit ещё раз.")
        return
    await message.answer(_try_add_habit(message.from_user.id, name))


@router.message(Form.waiting_reminder_time)
async def process_reminder_time(message: Message, state: FSMContext):
    await state.clear()
    hhmm = (message.text or "").strip()
    if not TIME_RE.match(hhmm):
        await message.answer("Формат ЧЧ:ММ, например 09:30. Попробуй /settime ещё раз.")
        return
    db.set_reminder_time(message.from_user.id, hhmm)
    await message.answer(f"Готово! Буду напоминать в {hhmm}.")
