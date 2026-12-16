from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

import builder
from access import is_owner, is_staff
from store import store


class Admin(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild):
        await builder.run_setup(self.bot, guild)
        try:
            self.bot.tree.copy_global_to(guild=guild)
            await self.bot.tree.sync(guild=guild)
        except discord.HTTPException:
            pass

    @app_commands.command(name="setup", description="Собрать или обновить сервер PERSONA целиком")
    @app_commands.default_permissions(administrator=True)
    async def setup_cmd(self, it: discord.Interaction):
        if not is_owner(it.user):
            return await it.response.send_message("Только для владельца.", ephemeral=True)
        await it.response.defer(ephemeral=True, thinking=True)

        async def report(t):
            await it.followup.send(t, ephemeral=True)

        await builder.run_setup(self.bot, it.guild, report)

    def _deny(self, it):
        return not is_staff(it.user)

    @app_commands.command(name="панели", description="Заново отправить и закрепить сообщения бота во всех каналах")
    @app_commands.default_permissions(administrator=True)
    async def panels(self, it: discord.Interaction):
        if not is_owner(it.user):
            return await it.response.send_message("Только для владельца.", ephemeral=True)
        if builder.SETUP_LOCK.locked():
            return await it.response.send_message("Настройка уже идёт, подождите.", ephemeral=True)
        await it.response.defer(ephemeral=True, thinking=True)
        async with builder.SETUP_LOCK:
            await builder.repost_panels(it.guild)
        await it.followup.send("Готово: сообщения бота заново отправлены и закреплены во всех каналах.", ephemeral=True)

    @app_commands.command(name="допуск", description="Создать роль «Допуск» и её раздел с двумя голосовыми")
    @app_commands.default_permissions(administrator=True)
    async def access(self, it: discord.Interaction):
        if not is_owner(it.user):
            return await it.response.send_message("Только для владельца.", ephemeral=True)
        if builder.SETUP_LOCK.locked():
            return await it.response.send_message("Настройка уже идёт, подождите.", ephemeral=True)
        await it.response.defer(ephemeral=True, thinking=True)
        async with builder.SETUP_LOCK:
            done = await builder.setup_access(it.guild)
        await it.followup.send("Готово: " + "; ".join(done) + ".", ephemeral=True)

    @app_commands.command(name="мут", description="Замутить участника")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(минуты="На сколько минут", причина="Причина")
    async def mute(self, it: discord.Interaction, участник: discord.Member, минуты: app_commands.Range[int, 1, 40320],
                   причина: str = "Без причины"):
        if self._deny(it):
            return await it.response.send_message("Недостаточно прав.", ephemeral=True)
        await участник.timeout(timedelta(minutes=минуты), reason=f"{it.user}: {причина}")
        await it.response.send_message(f"{участник.mention} в муте на {минуты} мин. Причина: {причина}", ephemeral=True)

    @app_commands.command(name="размут", description="Снять мут")
    @app_commands.default_permissions(moderate_members=True)
    async def unmute(self, it: discord.Interaction, участник: discord.Member):
        if self._deny(it):
            return await it.response.send_message("Недостаточно прав.", ephemeral=True)
        await участник.timeout(None, reason=f"{it.user}: размут")
        await it.response.send_message(f"Мут с {участник.mention} снят.", ephemeral=True)

    @app_commands.command(name="кик", description="Выгнать с сервера")
    @app_commands.default_permissions(kick_members=True)
    async def kick(self, it: discord.Interaction, участник: discord.Member, причина: str = "Без причины"):
        if self._deny(it) or is_staff(участник):
            return await it.response.send_message("Недостаточно прав.", ephemeral=True)
        await участник.kick(reason=f"{it.user}: {причина}")
        await it.response.send_message(f"{участник} выгнан. Причина: {причина}", ephemeral=True)

    @app_commands.command(name="бан", description="Забанить")
    @app_commands.default_permissions(ban_members=True)
    async def ban(self, it: discord.Interaction, участник: discord.Member, причина: str = "Без причины"):
        if self._deny(it) or is_staff(участник):
            return await it.response.send_message("Недостаточно прав.", ephemeral=True)
        await участник.ban(reason=f"{it.user}: {причина}", delete_message_seconds=0)
        await it.response.send_message(f"{участник} забанен. Причина: {причина}", ephemeral=True)

    @app_commands.command(name="разбан", description="Разбанить по ID")
    @app_commands.default_permissions(ban_members=True)
    async def unban(self, it: discord.Interaction, id_пользователя: str):
        if self._deny(it):
            return await it.response.send_message("Недостаточно прав.", ephemeral=True)
        try:
            await it.guild.unban(discord.Object(int(id_пользователя)), reason=f"{it.user}: разбан")
        except (ValueError, discord.NotFound):
            return await it.response.send_message("Бан с таким ID не найден.", ephemeral=True)
        await it.response.send_message("Разбанен.", ephemeral=True)

    @app_commands.command(name="очистить", description="Удалить последние сообщения в канале")
    @app_commands.default_permissions(manage_messages=True)
    async def purge(self, it: discord.Interaction, количество: app_commands.Range[int, 1, 100]):
        if self._deny(it):
            return await it.response.send_message("Недостаточно прав.", ephemeral=True)
        await it.response.defer(ephemeral=True)
        panels = set(store.data["panels"].values())
        deleted = await it.channel.purge(limit=количество, check=lambda m: m.id not in panels)
        await it.followup.send(f"Удалено сообщений: {len(deleted)}.", ephemeral=True)


async def setup(bot):
    await bot.add_cog(Admin(bot))
