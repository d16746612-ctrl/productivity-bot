from datetime import datetime

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler

import db

STREAK_RISK_HOUR = 20  # UTC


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


async def send_streak_risk_warnings(bot: Bot):
    grouped = db.get_users_with_unfinished_habits()
    for user_id, habits in grouped.items():
        lines = [f"🔥 «{name}» — стрик {streak} дней под угрозой!" for name, streak in habits]
        text = (
            "⚠️ Скоро конец дня, а эти привычки ещё не отмечены:\n"
            + "\n".join(lines)
            + "\n\nОтметь через /habits, чтобы не потерять прогресс (или используй /freeze)."
        )
        try:
            await bot.send_message(user_id, text)
        except Exception:
            continue


def start_scheduler(bot: Bot) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(send_reminders, "cron", second=0, args=[bot])
    scheduler.add_job(send_streak_risk_warnings, "cron", hour=STREAK_RISK_HOUR, minute=0, args=[bot])
    scheduler.start()
    return scheduler
