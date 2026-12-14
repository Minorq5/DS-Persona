import re
from datetime import datetime, timezone

import discord
from discord import app_commands, ui
from discord.ext import commands

import config
from access import in_project, is_lead
from cards import (B_EXTRA, B_MAIN, B_META, B_STATUS, SEP, accent_for, asset, button, dm, make_card,
                   read_blocks, rebuild, status_line)
from cogs.projects import project_autocomplete, resolve_project
from store import store

SUG_LAYOUT = [B_MAIN, SEP, B_META, B_STATUS]
TASK_LAYOUT = [B_MAIN, SEP, B_EXTRA, B_META, B_STATUS]


def sug_buttons(code: str, uid: int) -> list:
    return [[
        button("Принять", f"persona:sug:{code}:{uid}:acc", discord.ButtonStyle.success),
        button("Отклонить", f"persona:sug:{code}:{uid}:dec", discord.ButtonStyle.danger),
        button("На рассмотрении", f"persona:sug:{code}:{uid}:rev", discord.ButtonStyle.secondary),
    ]]


class SuggestionModal(ui.Modal):
    head = ui.TextInput(label="Суть в одной строке", max_length=100,
                        placeholder="Например: серия коротких роликов для TikTok")
    body = ui.TextInput(label="Подробнее", style=discord.TextStyle.paragraph, max_length=1000)
    why = ui.TextInput(label="Что это даст проекту?", style=discord.TextStyle.paragraph, max_length=400,
                       required=False)

    def __init__(self, code: str):
        super().__init__(title=f"Предложение · {store.project(code)['name']}"[:45])
        self.code = code

    async def on_submit(self, it: discord.Interaction):
        p = store.project(self.code)
        ch = store.project_channel(it.guild, self.code, "sug")
        if not ch:
            return await it.response.send_message("Канал предложений не найден.", ephemeral=True)
        n = store.next_id("sug")
        await store.save()
        text = f"## {self.head.value}\n{self.body.value}"
        if str(self.why.value).strip():
            text += f"\n\n**Что это даст:** {self.why.value}"
        now = discord.utils.format_dt(datetime.now(timezone.utc), "d")
        view = make_card(config.C_PENDING, [
            (B_MAIN, text), SEP,
            (B_META, f"-# Предложение №{n} · {it.user.mention} · {p['name']} · {now}"),
            (B_STATUS, status_line("pending", "На рассмотрении")),
        ], image="suggestion.jpg", rows=sug_buttons(self.code, it.user.id))
        await ch.send(view=view, files=[asset("cards/suggestion.jpg")])
        await it.response.send_message("Предложение опубликовано. Руководство поставит статус.", ephemeral=True)


class SuggestNew(ui.DynamicItem[ui.Button], template=r"persona:sugnew:(?P<code>[A-Z0-9_]+)"):
    def __init__(self, code: str):
        super().__init__(ui.Button(label="Предложить", custom_id=f"persona:sugnew:{code}"))
        self.code = code

    @classmethod
    async def from_custom_id(cls, it, item, match, /):
        return cls(match["code"])

    async def callback(self, it: discord.Interaction):
        if not store.project(self.code) or not in_project(it.user, self.code):
            return await it.response.send_message("Предлагать могут участники проекта.", ephemeral=True)
        await it.response.send_modal(SuggestionModal(self.code))


class SuggestStatus(ui.DynamicItem[ui.Button],
                    template=r"persona:sug:(?P<code>[A-Z0-9_]+):(?P<uid>\d+):(?P<act>acc|dec|rev)"):
    def __init__(self, code: str, uid: int, act: str):
        super().__init__(ui.Button(label=act, custom_id=f"persona:sug:{code}:{uid}:{act}"))
        self.code, self.uid, self.act = code, uid, act

    @classmethod
    async def from_custom_id(cls, it, item, match, /):
        return cls(match["code"], int(match["uid"]), match["act"])

    async def callback(self, it: discord.Interaction):
        if not is_lead(it.user, self.code):
            return await it.response.send_message("Статус ставит руководство проекта.", ephemeral=True)
        kind, label = {"acc": ("ok", "Принято"), "dec": ("no", "Отклонено"), "rev": ("pending", "На рассмотрении")}[self.act]
        view = rebuild(it.message, SUG_LAYOUT, accent_for(kind),
                       {B_STATUS: status_line(kind, label, it.user.mention)}, rows=sug_buttons(self.code, self.uid))
        await it.response.edit_message(view=view)
        if self.act in ("acc", "dec"):
            author = it.guild.get_member(self.uid)
            title = read_blocks(it.message).get(B_MAIN, "").split("\n")[0].lstrip("# ").strip()
            p = store.project(self.code)
            if author:
                await dm(author, make_card(accent_for(kind), [(B_MAIN,
                    f"## Предложение {label.lower()}\n**{title}**\n-# {p['name']} · решение: {it.user.display_name}")]))


def task_buttons(code: str, done: bool) -> list:
    if done:
        return [[button("Удалить", f"persona:task:{code}:del", discord.ButtonStyle.secondary)]]
    return [[
        button("Взять в работу", f"persona:task:{code}:take", discord.ButtonStyle.primary),
        button("Готово", f"persona:task:{code}:done", discord.ButtonStyle.success),
        button("Удалить", f"persona:task:{code}:del", discord.ButtonStyle.secondary),
    ]]


class TaskAction(ui.DynamicItem[ui.Button], template=r"persona:task:(?P<code>[A-Z0-9_]+):(?P<act>take|done|del)"):
    def __init__(self, code: str, act: str):
        super().__init__(ui.Button(label=act, custom_id=f"persona:task:{code}:{act}"))
        self.code, self.act = code, act

    @classmethod
    async def from_custom_id(cls, it, item, match, /):
        return cls(match["code"], match["act"])

    async def callback(self, it: discord.Interaction):
        u, code = it.user, self.code
        if not in_project(u, code):
            return await it.response.send_message("Только для участников проекта.", ephemeral=True)
        blocks = read_blocks(it.message)
        assignee = re.search(r"<@!?(\d+)>", blocks.get(B_EXTRA, ""))
        assignee_id = int(assignee.group(1)) if assignee else None
        lead = is_lead(u, code)

        if self.act == "del":
            if not lead:
                return await it.response.send_message("Удалять задачи может руководство.", ephemeral=True)
            await it.response.defer()
            return await it.message.delete()

        if self.act == "take":
            if assignee_id and assignee_id != u.id and not lead:
                return await it.response.send_message("У задачи уже есть исполнитель.", ephemeral=True)
            new_assignee = u.id if not assignee_id or assignee_id == u.id or not lead else assignee_id
            view = rebuild(it.message, TASK_LAYOUT, config.C_PENDING, {
                B_EXTRA: f"**Исполнитель:** <@{new_assignee}>",
                B_STATUS: status_line("work", "В работе")}, rows=task_buttons(code, False))
            return await it.response.edit_message(view=view)

        if self.act == "done":
            if not lead and assignee_id != u.id:
                return await it.response.send_message("Отметить готовность может исполнитель или руководство.",
                                                      ephemeral=True)
            view = rebuild(it.message, TASK_LAYOUT, config.C_OK, {
                B_STATUS: status_line("ok", "Готово", u.mention)}, rows=task_buttons(code, True))
            await it.response.edit_message(view=view)


class Work(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="задача", description="Поставить задачу в канал #задачи проекта")
    @app_commands.describe(название="Коротко, что сделать", описание="Подробности", исполнитель="Кому (необязательно)",
                           срок="Например: до пятницы", проект="Проект (если команда не в канале проекта)")
    @app_commands.autocomplete(проект=project_autocomplete)
    async def task(self, it: discord.Interaction, название: str, описание: str,
                   исполнитель: discord.Member | None = None, срок: str | None = None, проект: str | None = None):
        code = resolve_project(it, проект)
        if not code:
            return await it.response.send_message("Укажите проект.", ephemeral=True)
        if not is_lead(it.user, code):
            return await it.response.send_message("Задачи ставит руководство проекта.", ephemeral=True)
        ch = store.project_channel(it.guild, code, "tasks")
        if not ch:
            return await it.response.send_message("Канал #задачи не найден — запустите /setup.", ephemeral=True)
        n = store.next_id("task")
        await store.save()
        view = make_card(config.C_NEUTRAL, [
            (B_MAIN, f"## {название}\n{описание}"), SEP,
            (B_EXTRA, f"**Исполнитель:** {исполнитель.mention if исполнитель else '—'}"),
            (B_META, f"-# Задача №{n} · поставил {it.user.mention} · срок: {срок or 'без срока'}"),
            (B_STATUS, status_line("new", "Новая")),
        ], image="task.jpg", rows=task_buttons(code, False))
        await ch.send(view=view, files=[asset("cards/task.jpg")])
        await it.response.send_message(f"Задача №{n} опубликована в {ch.mention}.", ephemeral=True)
        if исполнитель:
            await dm(исполнитель, make_card(config.C_NEUTRAL, [(B_MAIN,
                f"## Новая задача · {store.project(code)['name']}\n**{название}**\n{описание}\n\n-# Срок: {срок or 'без срока'}")]))

    @app_commands.command(name="новость", description="Опубликовать новость проекта карточкой")
    @app_commands.describe(заголовок="Заголовок", текст="Текст новости", картинка="Картинка (необязательно)",
                           проект="Проект (если команда не в канале проекта)")
    @app_commands.autocomplete(проект=project_autocomplete)
    async def news(self, it: discord.Interaction, заголовок: str, текст: str,
                   картинка: discord.Attachment | None = None, проект: str | None = None):
        code = resolve_project(it, проект)
        if not code:
            return await it.response.send_message("Укажите проект.", ephemeral=True)
        if not is_lead(it.user, code):
            return await it.response.send_message("Новости публикует руководство проекта.", ephemeral=True)
        await it.response.defer(ephemeral=True)
        p = store.project(code)
        ch = store.project_channel(it.guild, code, "news")
        if not ch:
            return await it.followup.send("Канал #новости не найден — запустите /setup.", ephemeral=True)
        files = [asset("cards/news.jpg")]
        media = None
        if картинка and (картинка.content_type or "").startswith("image"):
            f = await картинка.to_file(filename=f"news_{картинка.filename}")
            files.append(f)
            media = f"attachment://{f.filename}"
        now = discord.utils.format_dt(datetime.now(timezone.utc), "D")
        view = make_card(p["color"], [(B_MAIN, f"## {заголовок}\n{текст}"), SEP,
                                      (B_META, f"-# {p['name']} · {it.user.mention} · {now}")],
                         image="news.jpg", media_url=media)
        await ch.send(view=view, files=files)
        await it.followup.send(f"Новость опубликована в {ch.mention}.", ephemeral=True)


async def setup(bot: commands.Bot):
    bot.add_dynamic_items(SuggestNew, SuggestStatus, TaskAction)
    await bot.add_cog(Work(bot))
