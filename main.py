import asyncio
import logging
import os

from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand
from aiohttp import web
from dotenv import load_dotenv

import db
from handlers import router
from scheduler import start_scheduler

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

BOT_COMMANDS = [
    BotCommand(command="start", description="Главное меню"),
    BotCommand(command="addhabit", description="Добавить привычку"),
    BotCommand(command="habits", description="Мои привычки"),
    BotCommand(command="removehabit", description="Удалить привычку"),
    BotCommand(command="freeze", description="Заморозить стрик"),
    BotCommand(command="focus", description="Фокус-сессия"),
    BotCommand(command="stats", description="Статистика"),
    BotCommand(command="settime", description="Время напоминаний"),
    BotCommand(command="invite", description="Пригласить друга"),
    BotCommand(command="subscribe", description="Подписка"),
    BotCommand(command="cancel", description="Отменить ввод"),
]


async def start_health_server():
    """Render's free web-service tier requires the app to listen on $PORT.
    This dummy endpoint satisfies that check; the bot itself talks to Telegram via polling."""
    port = int(os.getenv("PORT", 8080))
    app = web.Application()
    app.router.add_get("/", lambda request: web.Response(text="OK"))
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logger.info("Health server listening on port %s", port)


async def connect_with_retry(bot: Bot, attempts: int = 5, delay: float = 3.0):
    for attempt in range(1, attempts + 1):
        try:
            await bot.delete_webhook(drop_pending_updates=True)
            return
        except Exception as e:
            if attempt == attempts:
                raise
            logger.warning("Не удалось подключиться к Telegram (попытка %s/%s): %s", attempt, attempts, e)
            await asyncio.sleep(delay)


async def main():
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise RuntimeError("BOT_TOKEN не найден. Скопируй .env.example в .env и вставь токен от @BotFather")

    db.init_db()

    bot = Bot(token=token)
    dp = Dispatcher()
    dp.include_router(router)

    start_scheduler(bot)
    await start_health_server()

    await connect_with_retry(bot)
    try:
        await bot.set_my_commands(BOT_COMMANDS)
    except Exception as e:
        logger.warning("Не удалось задать список команд: %s", e)
    logger.info("Бот запущен и слушает Telegram")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
