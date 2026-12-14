import asyncio
import logging
import os

import aiohttp
import discord
from aiohttp import web
from discord.ext import commands

import builder
import config
from store import store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("persona")

EXTENSIONS = ["cogs.guest", "cogs.projects", "cogs.work", "cogs.logs", "cogs.admin"]


class PersonaBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True
        intents.voice_states = True
        intents.moderation = True
        super().__init__(command_prefix=commands.when_mentioned, intents=intents, help_command=None,
                         allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True),
                         activity=discord.CustomActivity(name=config.SERVER_NAME))
        self._synced = False

    async def setup_hook(self):
        for ext in EXTENSIONS:
            await self.load_extension(ext)
        asyncio.create_task(run_web())
        asyncio.create_task(keep_awake())

    def target_guild(self) -> discord.Guild | None:
        if config.GUILD_ID:
            return self.get_guild(config.GUILD_ID)
        return self.guilds[0] if self.guilds else None

    async def on_ready(self):
        log.info("Вошёл как %s (%s)", self.user, self.user.id)
        guild = self.target_guild()
        if not guild:
            log.warning("Бот ещё не добавлен ни на один сервер.")
            return
        data = discord.utils.get(guild.text_channels, name=config.CH_DATA)
        if data:
            await store.attach(data)
        if not self._synced:
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            self._synced = True
            log.info("Команды синхронизированы с %s", guild.name)
        if not data:
            log.info("Сервер ещё не собран — запускаю настройку.")
            await builder.run_setup(self, guild)


async def run_web():
    async def ok(_):
        return web.Response(text=f"{config.SERVER_NAME} bot: online")

    app = web.Application()
    app.router.add_get("/", ok)
    app.router.add_get("/health", ok)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", config.PORT).start()
    log.info("Веб-сервер на порту %s", config.PORT)


async def keep_awake():
    url = os.getenv("RENDER_EXTERNAL_URL") or os.getenv("PUBLIC_URL")
    if not url:
        return
    url = url.rstrip("/") + "/health"
    await asyncio.sleep(60)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
        while True:
            try:
                async with session.get(url) as r:
                    log.info("keep-alive %s -> %s", url, r.status)
            except Exception as e:
                log.warning("keep-alive error: %s", e)
            await asyncio.sleep(600)


if __name__ == "__main__":
    if not config.TOKEN:
        raise SystemExit("Не задан DISCORD_TOKEN (переменная окружения).")
    PersonaBot().run(config.TOKEN, log_handler=None)
