import re
from pathlib import Path

import discord
from discord import app_commands, ui
from discord.ext import commands

import builder
import config
from access import (in_project, is_lead, is_member, is_owner, is_staff, lead_projects, level_in,
                    member_projects, rank_in)
from cards import (B_EXTRA, B_MAIN, B_META, B_PING, B_STATUS, SEP, accent_for, asset, button, dm,
                   has_asset, make_card, rebuild, status_line)
from cogs.guest import ReasonModal, profile_text
from store import store

LAYOUT = [B_MAIN, SEP, B_EXTRA, SEP, B_META, B_STATUS, B_PING]
RANK_CHOICES = [app_commands.Choice(name=n, value=k) for k, n, _ in config.RANKS]


def header_file(code: str) -> str:
    return next((f for f in (f"projects/{code}_preview.jpg", f"projects/{code}.jpg") if has_asset(f)), "cards/news.jpg")


async def project_autocomplete(it: discord.Interaction, current: str):
    cur = current.lower()
    return [app_commands.Choice(name=f"{p['name']} — {p.get('title', '')}"[:100], value=code)
            for code, p in store.data["projects"].items()
            if cur in code.lower() or cur in p["name"].lower()][:25]


def resolve_project(it: discord.Interaction, given: str | None) -> str | None:
    if given and given in store.data["projects"]:
        return given
    ch = it.channel
    code = store.project_by_category(getattr(ch, "category_id", None))
    if code:
        return code
    leads = lead_projects(it.user) if not is_staff(it.user) else []
    return leads[0] if len(leads) == 1 else None


class ProjectModal(ui.Modal):
    useful = ui.TextInput(label="Чем вы можете быть полезны проекту?", style=discord.TextStyle.paragraph,
                          max_length=600)
    exp = ui.TextInput(label="Ваш опыт и навыки по теме", style=discord.TextStyle.paragraph, max_length=600,
                       placeholder="Монтаж, съёмка, озвучка, сценарии, идеи, продвижение…")
    time = ui.TextInput(label="Сколько времени готовы уделять в неделю?", max_length=60,
                        placeholder="Например: 5–7 часов")
    why = ui.TextInput(label="Почему именно этот проект?", style=discord.TextStyle.paragraph, max_length=400,
                       required=False)

    def __init__(self, code: str):
        super().__init__(title=f"Заявка · {store.project(code)['name']}"[:45])
        self.code = code

    async def on_submit(self, it: discord.Interaction):
        code, m, guild = self.code, it.user, it.guild
        p = store.project(code)
        apps = store.project_channel(guild, code, "apps")
        if not p or not apps:
            return await it.response.send_message("Проект не найден. Сообщите руководству.", ephemeral=True)
        prof = store.data["guests"].get(str(m.id))
        others = ", ".join(store.project(c)["name"] for c in member_projects(m)) or "нет"
        answers = (f"**Чем полезен:** {self.useful.value}\n**Опыт:** {self.exp.value}\n"
                   f"**Время в неделю:** {self.time.value}"
                   + (f"\n**Почему этот проект:** {self.why.value}" if str(self.why.value).strip() else ""))
        guest_block = ("**Анкета гостя**\n" + profile_text(prof)) if prof else "**Анкета гостя**\nНе заполнялась."
        roles = store.project_roles(guild, code)
        ping = " ".join(r.mention for k, r in roles.items() if k in config.LEADS)
        view = make_card(config.C_PENDING, [
            (B_MAIN, f"## Заявка в проект · {p['name']}\n{m.mention} · `{m}`"), SEP,
            (B_EXTRA, answers), SEP,
            (B_META, guest_block + f"\n-# Уже в проектах: {others} · ID {m.id}"),
            (B_STATUS, status_line("pending", "На рассмотрении")),
            (B_PING, f"-# Руководство: {ping}" if ping else ""),
        ], image="project_application.jpg", rows=[[
            button("Принять", f"persona:papp:{code}:{m.id}:acc", discord.ButtonStyle.success),
            button("Отклонить", f"persona:papp:{code}:{m.id}:dec", discord.ButtonStyle.danger),
        ]])
        await apps.send(view=view, files=[asset("cards/project_application.jpg")],
                        allowed_mentions=discord.AllowedMentions(roles=True, users=False))
        store.data["pending_project"][str(m.id)] = code
        await store.save()
        await it.response.send_message(
            f"Заявка в **{p['name']}** отправлена. Решение придёт в личные сообщения.", ephemeral=True)


class ProjectSelect(ui.DynamicItem[ui.Select], template=r"persona:papply"):
    def __init__(self):
        super().__init__(ui.Select(custom_id="persona:papply", options=[discord.SelectOption(label="-")]))

    @classmethod
    async def from_custom_id(cls, it, item, match, /):
        return cls()

    async def callback(self, it: discord.Interaction):
        code = (it.data or {}).get("values", [None])[0]
        p = store.project(code) if code else None
        if not p:
            return await it.response.send_message("Проект не найден.", ephemeral=True)
        if not is_member(it.user):
            return await it.response.send_message("Сначала пройдите приёмную.", ephemeral=True)
        if in_project(it.user, code) and not is_staff(it.user):
            return await it.response.send_message(f"Вы уже в проекте **{p['name']}**.", ephemeral=True)
        pending = store.data["pending_project"].get(str(it.user.id))
        if pending:
            pn = (store.project(pending) or {}).get("name", pending)
            return await it.response.send_message(
                f"У вас уже есть заявка на рассмотрении: **{pn}**. Дождитесь решения.", ephemeral=True)
        hf = header_file(code)
        view = make_card(p["color"], [
            (B_MAIN, f"## {p['name']}\n**{p.get('title', '')}**\n\n{p.get('desc', '')}"), SEP,
            (B_META, "-# Анкета займёт пару минут. Ваша анкета гостя прикрепится к заявке автоматически."),
        ], image=Path(hf).name, rows=[[button("Подать заявку", f"persona:papplyform:{code}", discord.ButtonStyle.primary)]])
        await it.response.send_message(view=view, files=[asset(hf)], ephemeral=True)


class ProjectApplyForm(ui.DynamicItem[ui.Button], template=r"persona:papplyform:(?P<code>[A-Z0-9_]+)"):
    def __init__(self, code: str):
        super().__init__(ui.Button(label="Подать заявку", custom_id=f"persona:papplyform:{code}"))
        self.code = code

    @classmethod
    async def from_custom_id(cls, it, item, match, /):
        return cls(match["code"])

    async def callback(self, it: discord.Interaction):
        if not store.project(self.code):
            return await it.response.send_message("Проект не найден.", ephemeral=True)
        if str(it.user.id) in store.data["pending_project"]:
            return await it.response.send_message("Заявка уже отправлена. Дождитесь решения.", ephemeral=True)
        await it.response.send_modal(ProjectModal(self.code))


class ProjectDecision(ui.DynamicItem[ui.Button],
                      template=r"persona:papp:(?P<code>[A-Z0-9_]+):(?P<uid>\d+):(?P<act>acc|dec)"):
    def __init__(self, code: str, uid: int, act: str):
        super().__init__(ui.Button(label=act, custom_id=f"persona:papp:{code}:{uid}:{act}"))
        self.code, self.uid, self.act = code, uid, act

    @classmethod
    async def from_custom_id(cls, it, item, match, /):
        return cls(match["code"], int(match["uid"]), match["act"])

    async def callback(self, it: discord.Interaction):
        if not is_lead(it.user, self.code):
            return await it.response.send_message("Заявки рассматривают Head, Co-Head, куратор и владелец.",
                                                  ephemeral=True)
        guild, p = it.guild, store.project(self.code)
        member = guild.get_member(self.uid)
        if self.act == "acc":
            if member:
                junior = store.project_roles(guild, self.code).get("junior")
                guest = store.role(guild, "guest")
                if junior:
                    await member.add_roles(junior, reason=f"Принят в {p['name']}: {it.user}")
                if guest and guest in member.roles:
                    await member.remove_roles(guest, reason="Принят в проект")
            await self._finish(it, "ok", "Принят · Junior", it.user.mention,
                               None if member else "человек уже вышел с сервера")
            if member:
                chat = store.project_channel(guild, self.code, "chat")
                await dm(member, make_card(p["color"], [(B_MAIN,
                    f"## Вы в команде {p['name']}\nЗаявка принята, вам выдана роль **{p['name']} · Junior**.\n\n"
                    f"Познакомьтесь с командой в {chat.mention if chat else 'чате проекта'}.")]))
        else:
            async def done(mi: discord.Interaction, reason: str):
                await self._finish(mi, "no", "Отклонено", mi.user.mention, f"Причина: {reason}" if reason else None)
                if member:
                    await dm(member, make_card(config.C_NO, [(B_MAIN,
                        f"## Заявка в {p['name']} отклонена"
                        + (f"\n**Причина:** {reason}" if reason else "")
                        + "\n\n-# Вы можете подать заявку повторно позже.")]))
            await it.response.send_modal(ReasonModal(done))

    async def _finish(self, it, kind, text, by, note):
        store.data["pending_project"].pop(str(self.uid), None)
        await store.save()
        view = rebuild(it.message, LAYOUT, accent_for(kind),
                       {B_STATUS: status_line(kind, text, by, note), B_PING: ""})
        await it.response.edit_message(view=view)


class Projects(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        if before.roles == after.roles or not store.data["roles"]:
            return
        pids = store.all_project_role_ids()
        had = any(r.id in pids for r in before.roles)
        has = any(r.id in pids for r in after.roles)
        guest = store.role(after.guild, "guest")
        access = store.role(after.guild, "access")
        if not guest or is_staff(after) or (access and access in after.roles and not has):
            return
        if had and not has and guest not in after.roles:
            await after.add_roles(guest, reason="Больше нет ролей в проектах")
        elif has and guest in after.roles:
            await after.remove_roles(guest, reason="Состоит в проекте")

    team = app_commands.Group(name="состав", description="Состав проекта: назначить или исключить")

    @team.command(name="назначить", description="Выдать роль в проекте: Head, Co-Head, Senior или Junior")
    @app_commands.describe(участник="Кому", ранг="Какая роль", проект="Проект (если команда не в канале проекта)")
    @app_commands.choices(ранг=RANK_CHOICES)
    @app_commands.autocomplete(проект=project_autocomplete)
    async def assign(self, it: discord.Interaction, участник: discord.Member, ранг: app_commands.Choice[str],
                     проект: str | None = None):
        code = resolve_project(it, проект)
        if not code:
            return await it.response.send_message("Укажите проект.", ephemeral=True)
        p, rank = store.project(code), ранг.value
        actor = level_in(it.user, code)
        if actor <= config.RANK_LEVEL[rank]:
            return await it.response.send_message(
                "Нельзя выдать роль своего уровня или выше. Head назначает Co-Head, Senior и Junior, "
                "Co-Head — Senior и Junior.", ephemeral=True)
        if not is_staff(it.user) and level_in(участник, code) >= actor:
            return await it.response.send_message("Нельзя менять роль тому, кто равен вам или выше.", ephemeral=True)
        if not is_member(участник):
            return await it.response.send_message("Человек ещё не прошёл приёмную.", ephemeral=True)
        roles = store.project_roles(it.guild, code)
        remove = [r for k, r in roles.items() if k != rank and r in участник.roles]
        if remove:
            await участник.remove_roles(*remove, reason=f"Смена роли в {p['name']}: {it.user}")
        await участник.add_roles(roles[rank], reason=f"Назначен в {p['name']}: {it.user}")
        store.data["pending_project"].pop(str(участник.id), None)
        await store.save()
        await it.response.send_message(f"{участник.mention} теперь **{p['name']} · {ранг.name}**.", ephemeral=True)
        await dm(участник, make_card(p["color"], [(B_MAIN, f"## {p['name']}\nВам выдана роль **{p['name']} · {ранг.name}**.")]))

    @team.command(name="исключить", description="Убрать человека из проекта")
    @app_commands.autocomplete(проект=project_autocomplete)
    async def kick_from(self, it: discord.Interaction, участник: discord.Member, проект: str | None = None):
        code = resolve_project(it, проект)
        if not code:
            return await it.response.send_message("Укажите проект.", ephemeral=True)
        actor, target = level_in(it.user, code), level_in(участник, code)
        if actor < config.RANK_LEVEL["cohead"] or (target >= actor and not is_staff(it.user)):
            return await it.response.send_message("Недостаточно прав.", ephemeral=True)
        roles = [r for r in store.project_roles(it.guild, code).values() if r in участник.roles]
        if not roles:
            return await it.response.send_message("Этого человека нет в проекте.", ephemeral=True)
        await участник.remove_roles(*roles, reason=f"Исключён: {it.user}")
        await it.response.send_message(f"{участник.mention} исключён из **{store.project(code)['name']}**.",
                                       ephemeral=True)

    @app_commands.command(name="анкета", description="Посмотреть анкету гостя участника")
    async def profile(self, it: discord.Interaction, участник: discord.Member):
        if not (is_staff(it.user) or lead_projects(it.user)):
            return await it.response.send_message("Анкеты видит руководство.", ephemeral=True)
        prof = store.data["guests"].get(str(участник.id))
        projects = ", ".join(f"{store.project(c)['name']} · {config.RANK_NAME[rank_in(участник, c)]}"
                             for c in member_projects(участник)) or "нет"
        body = profile_text(prof) if prof else "Анкета не заполнялась."
        await it.response.send_message(view=make_card(config.C_BRAND, [
            (B_MAIN, f"## Анкета · {участник.display_name}\n{участник.mention}"), SEP, (B_EXTRA, body), SEP,
            (B_META, f"-# Проекты: {projects}")]), ephemeral=True)

    proj = app_commands.Group(name="проект", description="Управление проектами")

    @proj.command(name="создать", description="Создать новый проект: роли, каналы, панели")
    @app_commands.describe(код="Латиница, например NEKTO", название="Как будет написано в Discord",
                           заголовок="Полное название", описание="Коротко о проекте", цвет="HEX, например #FF7AC8")
    async def create(self, it: discord.Interaction, код: str, название: str, заголовок: str, описание: str,
                     цвет: str = "#EDEDEF"):
        if not is_staff(it.user):
            return await it.response.send_message("Создавать проекты могут владелец и куратор.", ephemeral=True)
        code = код.upper().strip()
        if not re.fullmatch(r"[A-Z0-9_]{2,16}", code):
            return await it.response.send_message("Код: латиница и цифры, 2–16 символов.", ephemeral=True)
        if code in store.data["projects"]:
            return await it.response.send_message("Такой проект уже есть.", ephemeral=True)
        try:
            color = int(цвет.strip().lstrip("#"), 16)
        except ValueError:
            return await it.response.send_message("Цвет в формате #RRGGBB.", ephemeral=True)
        await it.response.defer(ephemeral=True, thinking=True)
        data = {"code": code, "name": название.strip().upper(), "title": заголовок.strip(),
                "desc": описание.strip(), "color": color}
        store.data["projects"][code] = data
        await builder.setup_project(it.guild, data)
        await builder.order_roles(it.guild)
        await builder.setup_base_channels(it.guild)
        await builder.post_project_panels(it.guild, code)
        await builder.refresh_papply(it.guild)
        await store.save()
        await it.followup.send(f"Проект **{data['name']}** создан: 4 роли, 7 каналов, панели и заявки готовы.",
                               ephemeral=True)

    @proj.command(name="описание", description="Изменить описание проекта")
    @app_commands.autocomplete(проект=project_autocomplete)
    async def describe(self, it: discord.Interaction, проект: str, описание: str):
        p = store.project(проект)
        if not p or level_in(it.user, проект) < config.RANK_LEVEL["head"]:
            return await it.response.send_message("Описание меняют Head, куратор и владелец.", ephemeral=True)
        p["desc"] = описание.strip()
        await store.save()
        news = store.project_channel(it.guild, проект, "news")
        mid = store.data["panels"].get(f"{проект}:news")
        if news and mid:
            try:
                msg = await news.fetch_message(mid)
                await msg.edit(view=make_card(p["color"], [(B_MAIN, f"## {p['name']}\n**{p.get('title', '')}**\n\n{p['desc']}")],
                                              image=Path(header_file(проект)).name))
            except discord.HTTPException:
                pass
        await it.response.send_message("Описание обновлено.", ephemeral=True)

    @proj.command(name="удалить", description="Удалить проект целиком: роли и каналы")
    @app_commands.autocomplete(проект=project_autocomplete)
    @app_commands.describe(подтверждение="Впишите код проекта ещё раз")
    async def delete(self, it: discord.Interaction, проект: str, подтверждение: str):
        if not is_owner(it.user):
            return await it.response.send_message("Удалить проект может только владелец.", ephemeral=True)
        p = store.project(проект)
        if not p or подтверждение.strip().upper() != проект:
            return await it.response.send_message("Код не совпал — ничего не удалено.", ephemeral=True)
        await it.response.defer(ephemeral=True, thinking=True)
        for cid in list(p.get("ch", {}).values()) + [p.get("cat")]:
            ch = it.guild.get_channel(cid) if cid else None
            if ch:
                await ch.delete(reason=f"Проект удалён: {it.user}")
        for rid in p.get("roles", {}).values():
            r = it.guild.get_role(rid)
            if r:
                await r.delete(reason=f"Проект удалён: {it.user}")
        store.data["projects"].pop(проект, None)
        for k in [k for k in store.data["panels"] if k.startswith(f"{проект}:")]:
            store.data["panels"].pop(k)
        await builder.refresh_papply(it.guild)
        await store.save()
        await it.followup.send(f"Проект **{p['name']}** удалён.", ephemeral=True)

    @proj.command(name="список", description="Все проекты и их состав")
    async def listing(self, it: discord.Interaction):
        lines = []
        for code, p in store.data["projects"].items():
            roles = store.project_roles(it.guild, code)
            counts = " · ".join(f"{config.RANK_NAME[k]}: {len(r.members)}" for k, r in roles.items())
            lines.append(f"**{p['name']}** `{code}` — {p.get('title', '')}\n-# {counts}")
        await it.response.send_message(view=make_card(config.C_BRAND, [
            (B_MAIN, "## Проекты\n" + ("\n\n".join(lines) or "Пока нет проектов."))]), ephemeral=True)


async def setup(bot: commands.Bot):
    bot.add_dynamic_items(ProjectSelect, ProjectApplyForm, ProjectDecision)
    await bot.add_cog(Projects(bot))
