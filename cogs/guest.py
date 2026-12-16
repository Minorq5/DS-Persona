import re
from datetime import datetime, timezone

import discord
from discord import ui
from discord.ext import commands

import config
from access import is_member, is_owner
from cards import (B_EXTRA, B_MAIN, B_META, B_STATUS, SEP, accent_for, asset, button, dm,
                   make_card, rebuild, status_line)
from store import store

LAYOUT = [B_MAIN, SEP, B_EXTRA, SEP, B_META, B_STATUS]


def profile_text(p: dict) -> str:
    return (f"**Имя:** {p.get('name', '—')}\n**Возраст:** {p.get('age', '—')}\n"
            f"**Увлечения:** {p.get('hobby', '—')}\n**Навыки:** {p.get('skills', '—')}")


class GuestModal(ui.Modal, title="Анкета · PERSONA"):
    name = ui.TextInput(label="Имя", max_length=40, placeholder="Как к вам обращаться")
    age = ui.TextInput(label="Возраст", max_length=3, placeholder="Например, 19")
    hobby = ui.TextInput(label="Чем увлекаетесь", style=discord.TextStyle.paragraph, max_length=500,
                         placeholder="Игры, монтаж, музыка, спорт…")
    skills = ui.TextInput(label="Что умеете", style=discord.TextStyle.paragraph, max_length=500,
                          placeholder="Монтаж, дизайн, код, озвучка, сценарии…")

    async def on_submit(self, it: discord.Interaction):
        age = str(self.age.value).strip()
        if not re.fullmatch(r"\d{1,3}", age):
            return await it.response.send_message("Возраст укажите цифрами, например: 19.", ephemeral=True)
        m = it.user
        prof = {"name": str(self.name.value).strip(), "age": age, "hobby": str(self.hobby.value).strip(),
                "skills": str(self.skills.value).strip(), "ts": datetime.now(timezone.utc).isoformat(),
                "status": "pending"}
        store.data["guests"][str(m.id)] = prof
        if m.id not in store.data["pending_guest"]:
            store.data["pending_guest"].append(m.id)
        await store.save()

        review = store.channel(it.guild, "guest_review")
        joined = discord.utils.format_dt(m.joined_at, "R") if getattr(m, "joined_at", None) else "—"
        view = make_card(config.C_PENDING, [
            (B_MAIN, f"## Заявка на вступление\n{m.mention} · `{m}`"), SEP,
            (B_EXTRA, profile_text(prof)), SEP,
            (B_META, f"-# Аккаунт создан {discord.utils.format_dt(m.created_at, 'R')} · на сервере {joined} · ID {m.id}"),
            (B_STATUS, status_line("pending", "На рассмотрении")),
        ], image="guest_application.jpg", rows=[[
            button("Принять", f"persona:gapp:{m.id}:acc", discord.ButtonStyle.success),
            button("Отклонить", f"persona:gapp:{m.id}:dec", discord.ButtonStyle.danger),
        ]])
        if review:
            await review.send(view=view, files=[asset("cards/guest_application.jpg")])
        await it.response.send_message(
            "Анкета отправлена. Владелец рассмотрит её, и ответ придёт в личные сообщения.", ephemeral=True)


class GuestApply(ui.DynamicItem[ui.Button], template=r"persona:guest:apply"):
    def __init__(self):
        super().__init__(ui.Button(label="Заполнить анкету", custom_id="persona:guest:apply"))

    @classmethod
    async def from_custom_id(cls, it, item, match, /):
        return cls()

    async def callback(self, it: discord.Interaction):
        if is_member(it.user):
            return await it.response.send_message("Вы уже прошли приёмную.", ephemeral=True)
        if it.user.id in store.data["pending_guest"]:
            return await it.response.send_message("Ваша анкета уже на рассмотрении. Ответ придёт в личные сообщения.",
                                                  ephemeral=True)
        await it.response.send_modal(GuestModal())


class ReasonModal(ui.Modal, title="Причина отказа"):
    reason = ui.TextInput(label="Причина (увидит человек)", style=discord.TextStyle.paragraph,
                          max_length=400, required=False, placeholder="Можно оставить пустым")

    def __init__(self, on_done):
        super().__init__()
        self.on_done = on_done

    async def on_submit(self, it: discord.Interaction):
        await self.on_done(it, str(self.reason.value).strip())


class GuestDecision(ui.DynamicItem[ui.Button], template=r"persona:gapp:(?P<uid>\d+):(?P<act>acc|dec)"):
    def __init__(self, uid: int, act: str):
        super().__init__(ui.Button(label=act, custom_id=f"persona:gapp:{uid}:{act}"))
        self.uid, self.act = uid, act

    @classmethod
    async def from_custom_id(cls, it, item, match, /):
        return cls(int(match["uid"]), match["act"])

    async def callback(self, it: discord.Interaction):
        if not is_owner(it.user):
            return await it.response.send_message("Решение по анкетам принимает только владелец.", ephemeral=True)
        guild = it.guild
        member = guild.get_member(self.uid)
        if self.act == "acc":
            view = make_card(config.C_BRAND, [(B_MAIN, f"### Какую роль выдать?\n{member.mention if member else f'<@{self.uid}>'}\n\n"
                                                       "**Гость** — раздел «Общее»: объявления, заявки в проекты, голосовые.\n"
                                                       "**Допуск** — только раздел «Допуск» с двумя голосовыми каналами.")],
                             rows=[[button("Гость", f"persona:grant:{self.uid}:guest:{it.message.id}", discord.ButtonStyle.success),
                                    button("Допуск", f"persona:grant:{self.uid}:access:{it.message.id}", discord.ButtonStyle.primary)]])
            return await it.response.send_message(view=view, ephemeral=True)
        else:
            async def done(mi: discord.Interaction, reason: str):
                await self._finish(mi, "no", "Отклонено", mi.user.mention, f"Причина: {reason}" if reason else None)
                if member:
                    await dm(member, make_card(config.C_NO, [(B_MAIN,
                        f"## Анкета отклонена\nК сожалению, ваша анкета на сервер {config.SERVER_NAME} не принята."
                        + (f"\n\n**Причина:** {reason}" if reason else "")
                        + "\n\n-# Вы можете заполнить анкету повторно.")]))
            await it.response.send_modal(ReasonModal(done))

    async def _finish(self, it: discord.Interaction, kind: str, text: str, by: str, note: str | None):
        await close_application(self.uid, kind)
        view = rebuild(it.message, LAYOUT, accent_for(kind), {B_STATUS: status_line(kind, text, by, note)})
        await it.response.edit_message(view=view)


async def close_application(uid: int, kind: str, role_key: str | None = None):
    if uid in store.data["pending_guest"]:
        store.data["pending_guest"].remove(uid)
    prof = store.data["guests"].get(str(uid))
    if prof:
        prof["status"] = ("accepted" if kind == "ok" else "declined")
        if role_key:
            prof["role"] = role_key
    await store.save()


class GuestGrant(ui.DynamicItem[ui.Button], template=r"persona:grant:(?P<uid>\d+):(?P<role>guest|access):(?P<mid>\d+)"):
    def __init__(self, uid: int, role: str, mid: int):
        super().__init__(ui.Button(label=role, custom_id=f"persona:grant:{uid}:{role}:{mid}"))
        self.uid, self.role, self.mid = uid, role, mid

    @classmethod
    async def from_custom_id(cls, it, item, match, /):
        return cls(int(match["uid"]), match["role"], int(match["mid"]))

    async def callback(self, it: discord.Interaction):
        if not is_owner(it.user):
            return await it.response.send_message("Решение по анкетам принимает только владелец.", ephemeral=True)
        guild = it.guild
        member = guild.get_member(self.uid)
        role = store.role(guild, self.role)
        other = store.role(guild, "access" if self.role == "guest" else "guest")
        label = config.ROLE_GUEST if self.role == "guest" else config.ROLE_ACCESS
        if member and role:
            await member.add_roles(role, reason=f"Анкета принята ({label}): {it.user}")
            if other and other in member.roles:
                await member.remove_roles(other, reason="Смена роли по анкете")
        review = store.channel(guild, "guest_review")
        try:
            card = await review.fetch_message(self.mid)
            await card.edit(view=rebuild(card, LAYOUT, config.C_OK, {B_STATUS: status_line(
                "ok", f"Принято · {label}", it.user.mention, None if member else "человек уже вышел с сервера")}))
        except (discord.HTTPException, AttributeError):
            pass
        await close_application(self.uid, "ok", self.role)
        await it.response.edit_message(view=make_card(config.C_OK, [(B_MAIN, f"Выдана роль **{label}**.")]))
        if not member:
            return
        if self.role == "guest":
            papply = store.channel(guild, "papply")
            text = ("Ваша анкета принята. Вам открыт раздел «Общее»: объявления, голосовые каналы и заявки в проекты.\n\n"
                    f"Чтобы попасть в команду проекта, подайте заявку в {papply.mention if papply else '#заявки-на-проект'}.")
        else:
            text = "Ваша анкета принята. Вам выдан **Допуск**: открыт раздел «Допуск» с голосовыми каналами."
        await dm(member, make_card(config.C_OK, [(B_MAIN, f"## Добро пожаловать в {config.SERVER_NAME}\n{text}")]))


class Guest(commands.Cog):
    def __init__(self, bot):
        self.bot = bot


async def setup(bot: commands.Bot):
    bot.add_dynamic_items(GuestApply, GuestDecision, GuestGrant)
    await bot.add_cog(Guest(bot))
