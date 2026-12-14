from datetime import datetime, timezone

import discord
from discord.ext import commands

import config
from store import store

GREEN, RED, AMBER, GREY, BLUE = config.C_OK, config.C_NO, config.C_PENDING, config.C_NEUTRAL, 0x7FB6FF


def _emb(title: str, color: int, desc: str = "", user: discord.abc.User | None = None) -> discord.Embed:
    e = discord.Embed(title=title, description=desc[:4000], colour=color, timestamp=datetime.now(timezone.utc))
    if user:
        e.set_author(name=f"{user} · {user.id}", icon_url=user.display_avatar.url)
    e.set_footer(text=config.SERVER_NAME)
    return e


class Logs(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def send(self, guild: discord.Guild, embed: discord.Embed):
        ch = store.channel(guild, "logs") if guild else None
        if ch:
            try:
                await ch.send(embed=embed)
            except discord.HTTPException:
                pass

    @commands.Cog.listener()
    async def on_member_join(self, m: discord.Member):
        age = discord.utils.format_dt(m.created_at, "R")
        await self.send(m.guild, _emb(f"{store.e('join')}Зашёл на сервер", GREEN, f"{m.mention}\nАккаунт создан {age}", m))

    @commands.Cog.listener()
    async def on_member_remove(self, m: discord.Member):
        roles = ", ".join(r.mention for r in m.roles[1:]) or "нет"
        await self.send(m.guild, _emb(f"{store.e('leave')}Вышел с сервера", RED, f"{m.mention}\nРоли: {roles}", m))
        uid = str(m.id)
        if m.id in store.data["pending_guest"]:
            store.data["pending_guest"].remove(m.id)
        store.data["pending_project"].pop(uid, None)

    @commands.Cog.listener()
    async def on_member_update(self, b: discord.Member, a: discord.Member):
        added = [r for r in a.roles if r not in b.roles]
        removed = [r for r in b.roles if r not in a.roles]
        if added or removed:
            d = ""
            if added:
                d += "Выданы: " + ", ".join(r.mention for r in added) + "\n"
            if removed:
                d += "Сняты: " + ", ".join(r.mention for r in removed)
            await self.send(a.guild, _emb("Роли изменены", BLUE, f"{a.mention}\n{d}", a))
        if b.nick != a.nick:
            await self.send(a.guild, _emb("Ник изменён", GREY, f"{a.mention}\n`{b.nick or b.name}` → `{a.nick or a.name}`", a))
        if b.timed_out_until != a.timed_out_until:
            if a.timed_out_until:
                await self.send(a.guild, _emb(f"{store.e('mute')}Мут", AMBER,
                                              f"{a.mention} до {discord.utils.format_dt(a.timed_out_until, 'f')}", a))
            else:
                await self.send(a.guild, _emb("Мут снят", GREEN, a.mention, a))

    @commands.Cog.listener()
    async def on_member_ban(self, guild, user):
        await self.send(guild, _emb(f"{store.e('ban')}Бан", RED, f"{user.mention}", user))

    @commands.Cog.listener()
    async def on_member_unban(self, guild, user):
        await self.send(guild, _emb("Разбан", GREEN, f"{user.mention}", user))

    @commands.Cog.listener()
    async def on_message_delete(self, msg: discord.Message):
        if not msg.guild or msg.author.bot:
            return
        files = "\n".join(a.filename for a in msg.attachments)
        d = f"{msg.channel.mention}\n{msg.content or '*без текста*'}" + (f"\nФайлы: {files}" if files else "")
        await self.send(msg.guild, _emb("Сообщение удалено", RED, d, msg.author))

    @commands.Cog.listener()
    async def on_message_edit(self, b: discord.Message, a: discord.Message):
        if not a.guild or a.author.bot or b.content == a.content:
            return
        d = f"{a.channel.mention} · [к сообщению]({a.jump_url})\n**Было:** {b.content[:1500]}\n**Стало:** {a.content[:1500]}"
        await self.send(a.guild, _emb("Сообщение изменено", AMBER, d, a.author))

    @commands.Cog.listener()
    async def on_voice_state_update(self, m: discord.Member, b: discord.VoiceState, a: discord.VoiceState):
        if b.channel == a.channel:
            return
        if not b.channel:
            e = _emb(f"{store.e('voice')}Зашёл в голосовой", GREEN, f"{m.mention} → {a.channel.mention}", m)
        elif not a.channel:
            e = _emb("Вышел из голосового", GREY, f"{m.mention} ← {b.channel.mention}", m)
        else:
            e = _emb("Перешёл в голосовой", BLUE, f"{m.mention}: {b.channel.mention} → {a.channel.mention}", m)
        await self.send(m.guild, e)

    @commands.Cog.listener()
    async def on_guild_channel_create(self, ch):
        await self.send(ch.guild, _emb("Канал создан", GREEN, f"{ch.mention} · `{ch.name}`"))

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, ch):
        await self.send(ch.guild, _emb("Канал удалён", RED, f"`{ch.name}`"))

    @commands.Cog.listener()
    async def on_guild_role_create(self, r: discord.Role):
        await self.send(r.guild, _emb("Роль создана", GREEN, r.mention))

    @commands.Cog.listener()
    async def on_guild_role_delete(self, r: discord.Role):
        await self.send(r.guild, _emb("Роль удалена", RED, f"`{r.name}`"))


async def setup(bot):
    await bot.add_cog(Logs(bot))
