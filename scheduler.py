import random
from datetime import datetime

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler

import db

NUDGE_HOUR = 17   # UTC — мягкое напоминание
THREAT_HOUR = 20  # UTC — стрик под угрозой
FINAL_HOUR = 22   # UTC — последний шанс на сегодня

NUDGE_HEADERS = [
    "👀 Э-э-эй! Ты сегодня ещё не отмечал привычки.",
    "⏳ Половина дня прошла, а привычки всё ещё ждут.",
    "🤔 Как успехи? Пока что пусто. Исправим?",
]

THREAT_HEADERS = [
    "🔥 Внимание! Скоро вечер, а прогресса за сегодня — ноль.",
    "😤 Я слежу за тобой (в хорошем смысле). Пора действовать!",
    "⚠️ Стрик под угрозой. Серьёзно, самое время отметить привычки.",
]

FINAL_HEADERS = [
    "🚨 ПОСЛЕДНИЙ ШАНС на сегодня!",
    "😭 Через пару часов день закончится, а привычки так и не тронуты...",
    "💀 Если сегодня так и не отметишь — я узнаю. Я всегда узнаю.",
]


def _format_warning(headers_pool, habits):
    header = random.choice(headers_pool)
    lines = []
    for name, streak in habits:
        if streak > 0:
            lines.append(f"🔥 «{name}» — стрик {streak} дней, сгорает!")
        else:
            lines.append(f"🌱 «{name}» — ещё не начата сегодня")
    return header + "\n\n" + "\n".join(lines) + "\n\nОтметь: /habits"


async def _send_stage_warnings(bot: Bot, headers_pool):
    grouped = db.get_users_with_undone_habits()
    for user_id, habits in grouped.items():
        text = _format_warning(headers_pool, habits)
        try:
            await bot.send_message(user_id, text)
        except Exception:
            continue


async def send_reminders(bot: Bot):
    now_hhmm = datetime.utcnow().strftime("%H:%M")
    users = db.get_users_by_reminder_time(now_hhmm)
    for user in users:
        try:
            await bot.send_message(
                user["user_id"],
                "👋 Не забудь отметить сегодняшние привычки — открой /habits",
            )
        except Exception:
            continue


async def send_nudge(bot: Bot):
    await _send_stage_warnings(bot, NUDGE_HEADERS)


async def send_threat(bot: Bot):
    await _send_stage_warnings(bot, THREAT_HEADERS)


async def send_final_call(bot: Bot):
    await _send_stage_warnings(bot, FINAL_HEADERS)


def start_scheduler(bot: Bot) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(send_reminders, "cron", second=0, args=[bot])
    scheduler.add_job(send_nudge, "cron", hour=NUDGE_HOUR, minute=0, args=[bot])
    scheduler.add_job(send_threat, "cron", hour=THREAT_HOUR, minute=0, args=[bot])
    scheduler.add_job(send_final_call, "cron", hour=FINAL_HOUR, minute=0, args=[bot])
    scheduler.start()
    return scheduler
