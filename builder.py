import asyncio
import logging
from pathlib import Path

import discord

import config
from cards import SEP, B_MAIN, asset, button, has_asset, make_card
from icons import mix, pogon_png
from store import store

log = logging.getLogger("persona.builder")
PO = discord.PermissionOverwrite
ASSETS = Path(__file__).parent / "assets"

CURATOR_PERMS = discord.Permissions(
    view_audit_log=True, manage_messages=True, moderate_members=True, kick_members=True,
    ban_members=True, manage_nicknames=True, move_members=True, mute_members=True,
    deafen_members=True, mention_everyone=True, manage_threads=True,
)


def _read(rel: str) -> bytes | None:
    p = ASSETS / rel
    return p.read_bytes() if p.exists() else None


async def _safe(coro, what: str):
    try:
        return await coro
    except discord.HTTPException as e:
        log.warning("%s: %s", what, e)
        return None


async def ensure_role(guild: discord.Guild, name: str, color: int, perms: discord.Permissions | None = None,
                      icon: bytes | None = None, hoist: bool = True) -> discord.Role:
    role = discord.utils.get(guild.roles, name=name)
    kw = dict(colour=discord.Colour(color), hoist=hoist, mentionable=False)
    if perms is not None:
        kw["permissions"] = perms
    if role is None:
        role = await guild.create_role(name=name, reason="PERSONA: настройка", **kw)
    elif role < guild.me.top_role:
        await _safe(role.edit(**kw), f"edit role {name}")
    if icon and "ROLE_ICONS" in guild.features and role < guild.me.top_role:
        await _safe(role.edit(display_icon=icon), f"icon {name}")
    return role


async def ensure_category(guild, name, overwrites) -> discord.CategoryChannel:
    cat = discord.utils.get(guild.categories, name=name)
    if cat is None:
        cat = await guild.create_category(name, overwrites=overwrites, reason="PERSONA: настройка")
    else:
        await _safe(cat.edit(overwrites=overwrites), f"cat {name}")
    return cat


async def ensure_text(guild, cat, name, overwrites, topic=None) -> discord.TextChannel:
    ch = discord.utils.get(cat.text_channels, name=name)
    if ch is None:
        ch = await guild.create_text_channel(name, category=cat, overwrites=overwrites, topic=topic,
                                             reason="PERSONA: настройка")
    else:
        await _safe(ch.edit(overwrites=overwrites, topic=topic), f"text {name}")
    return ch


async def ensure_voice(guild, cat, name, overwrites) -> discord.VoiceChannel:
    ch = discord.utils.get(cat.voice_channels, name=name)
    if ch is None:
        ch = await guild.create_voice_channel(name, category=cat, overwrites=overwrites,
                                              reason="PERSONA: настройка")
    else:
        await _safe(ch.edit(overwrites=overwrites), f"voice {name}")
    return ch


def _member_roles(guild) -> list[discord.Role]:
    roles = [store.role(guild, "guest"), store.role(guild, "curator")]
    roles += [guild.get_role(rid) for rid in store.all_project_role_ids()]
    return [r for r in roles if r]


async def setup_server_roles(guild: discord.Guild):
    owner = await ensure_role(guild, config.ROLE_OWNER, config.COLOR_OWNER,
                              discord.Permissions(administrator=True), _read("roles/owner.png"))
    curator = await ensure_role(guild, config.ROLE_CURATOR, config.COLOR_CURATOR, CURATOR_PERMS,
                                _read("roles/curator.png"))
    guest = await ensure_role(guild, config.ROLE_GUEST, config.COLOR_GUEST, discord.Permissions.none(),
                              _read("roles/guest.png"))
    access = await ensure_role(guild, config.ROLE_ACCESS, config.COLOR_ACCESS, discord.Permissions.none(),
                               _read("roles/access.png"))
    store.data["roles"].update(owner=owner.id, curator=curator.id, guest=guest.id, access=access.id)
    gowner = guild.owner or await guild.fetch_member(guild.owner_id)
    if gowner and owner not in gowner.roles and owner < guild.me.top_role:
        await _safe(gowner.add_roles(owner, reason="PERSONA: владелец сервера"), "give owner role")


async def order_roles(guild: discord.Guild):
    order = [store.role(guild, "owner"), store.role(guild, "curator")]
    for code in store.data["projects"]:
        roles = store.project_roles(guild, code)
        order += [roles.get(k) for k, _, _ in config.RANKS]
    order.append(store.role(guild, "access"))
    order.append(store.role(guild, "guest"))
    order = [r for r in order if r and r < guild.me.top_role]
    top = guild.me.top_role.position
    positions = {r: max(1, top - 1 - i) for i, r in enumerate(order)}
    await _safe(guild.edit_role_positions(positions=positions, reason="PERSONA: порядок ролей"), "role order")


async def setup_base_channels(guild: discord.Guild):
    ev = guild.default_role
    members = _member_roles(guild)
    curator = store.role(guild, "curator")

    admin_ow = {ev: PO(view_channel=False)}
    admin = await ensure_category(guild, config.CAT_ADMIN, admin_ow)
    gr = await ensure_text(guild, admin, config.CH_GUEST_REVIEW, admin_ow, "Анкеты из приёмной. Решение — кнопками.")
    logs = await ensure_text(guild, admin, config.CH_LOGS, admin_ow, "Полный журнал сервера.")
    data = await ensure_text(guild, admin, config.CH_DATA, admin_ow, "Служебный канал бота. Ничего не удаляйте.")

    rec_ow = {ev: PO(view_channel=True, send_messages=False, add_reactions=False, read_message_history=True,
                     create_public_threads=False, create_private_threads=False)}
    for r in members + [x for x in [store.role(guild, "access")] if x]:
        rec_ow[r] = PO(view_channel=False)
    reception = await ensure_category(guild, config.CAT_RECEPTION, rec_ow)
    gapply = await ensure_text(guild, reception, config.CH_GUEST_APPLY, rec_ow,
                               "Анкета на вступление. Нажмите кнопку под сообщением.")

    gen_ow = {ev: PO(view_channel=False)}
    for r in members:
        gen_ow[r] = PO(view_channel=True, send_messages=True, read_message_history=True, connect=True, speak=True,
                       stream=True, use_voice_activation=True)
    general = await ensure_category(guild, config.CAT_GENERAL, gen_ow)
    ann_ow = dict(gen_ow)
    papply_ow = dict(gen_ow)
    for r in members:
        ann_ow[r] = PO(view_channel=True, send_messages=r == curator, add_reactions=True, read_message_history=True)
        papply_ow[r] = PO(view_channel=True, send_messages=False, add_reactions=False, read_message_history=True)
    ann = await ensure_text(guild, general, config.CH_ANN, ann_ow, "Главное о сервере и проектах.")
    papply = await ensure_text(guild, general, config.CH_PAPPLY, papply_ow, "Выберите проект в меню и заполните анкету.")
    vc1 = await ensure_voice(guild, general, config.VC_GENERAL, gen_ow)
    vc2 = await ensure_voice(guild, general, config.VC_MEETING, gen_ow)

    acc_role = store.role(guild, "access")
    acc_ow = {ev: PO(view_channel=False)}
    for r in [acc_role, curator]:
        if r:
            acc_ow[r] = PO(view_channel=True, connect=True, speak=True, stream=True, use_voice_activation=True,
                           send_messages=True, read_message_history=True)
    access_cat = await ensure_category(guild, config.CAT_ACCESS, acc_ow)
    acc_vcs = [await ensure_voice(guild, access_cat, name, acc_ow) for name in config.VC_ACCESS]

    store.data["channels"].update(
        access_cat=access_cat.id, access_vc1=acc_vcs[0].id, access_vc2=acc_vcs[1].id,
        admin_cat=admin.id, guest_review=gr.id, logs=logs.id, data=data.id,
        reception_cat=reception.id, guest_apply=gapply.id,
        general_cat=general.id, ann=ann.id, papply=papply.id, vc_general=vc1.id, vc_meeting=vc2.id,
    )
    await _safe(reception.edit(position=0), "pos reception")
    await _safe(general.edit(position=1), "pos general")
    await _safe(admin.edit(position=len(guild.categories) + 5), "pos admin")


async def ensure_data_channel(guild: discord.Guild) -> discord.TextChannel:
    ev = guild.default_role
    ow = {ev: PO(view_channel=False)}
    admin = discord.utils.get(guild.categories, name=config.CAT_ADMIN)
    if admin is None:
        admin = await guild.create_category(config.CAT_ADMIN, overwrites=ow, reason="PERSONA: настройка")
    ch = discord.utils.get(admin.text_channels, name=config.CH_DATA)
    if ch is None:
        ch = await guild.create_text_channel(config.CH_DATA, category=admin, overwrites=ow)
    return ch


def project_overwrites(guild: discord.Guild, code: str) -> dict:
    ev = guild.default_role
    curator = store.role(guild, "curator")
    ranks = store.project_roles(guild, code)
    full = dict(view_channel=True, send_messages=True, read_message_history=True, connect=True, speak=True,
                stream=True, use_voice_activation=True, attach_files=True, embed_links=True)
    cat = {ev: PO(view_channel=False)}
    if curator:
        cat[curator] = PO(**full)
    for r in ranks.values():
        cat[r] = PO(**full)

    def variant(**per_rank):
        ow = dict(cat)
        for rank, kw in per_rank.items():
            if rank == "curator":
                if curator:
                    ow[curator] = PO(**{**full, **kw})
            elif rank in ranks:
                ow[ranks[rank]] = PO(**{**full, **kw})
        return ow

    ro = dict(send_messages=False, create_public_threads=False, create_private_threads=False)
    hidden = dict(view_channel=False)
    return {
        "cat": cat,
        "news": variant(senior=ro, junior=ro),
        "chat": cat,
        "sug": variant(head=ro, cohead=ro, senior=ro, junior=ro, curator=ro),
        "tasks": variant(head=ro, cohead=ro, senior=ro, junior=ro, curator=ro),
        "disc": variant(cohead=hidden, senior=hidden, junior=hidden),
        "apps": variant(head=ro, cohead=ro, senior=hidden, junior=hidden, curator=ro),
        "voice": cat,
    }


async def setup_project(guild: discord.Guild, p: dict):
    code = p["code"]
    proj = store.data["projects"].setdefault(code, {})
    proj.update({k: p[k] for k in ("code", "name", "title", "color", "desc") if k in p})
    proj.setdefault("roles", {})
    proj.setdefault("ch", {})

    for rank, rname, _ in config.RANKS:
        icon = _read(f"roles/{code}_{rank}.png") or pogon_png(proj["color"], rank)
        rgb = mix(proj["color"], config.RANK_SHADE[rank])
        color = (rgb[0] << 16) | (rgb[1] << 8) | rgb[2]
        role = await ensure_role(guild, f"{proj['name']} · {rname}", color, discord.Permissions.none(), icon)
        proj["roles"][rank] = role.id

    ow = project_overwrites(guild, code)
    cat = await ensure_category(guild, proj["name"], ow["cat"])
    proj["cat"] = cat.id
    topics = {
        "news": "Новости проекта. Пишет руководство.",
        "chat": "Общение команды проекта.",
        "sug": "Предложения — через кнопку «Предложить».",
        "tasks": "Задачи проекта. Ставит руководство командой /задача.",
        "disc": "Закрытое обсуждение: Head и куратор.",
        "apps": "Заявки кандидатов в проект.",
    }
    for key, name, kind in config.PROJECT_CHANNELS:
        if kind == "voice":
            ch = await ensure_voice(guild, cat, name, ow[key])
        else:
            ch = await ensure_text(guild, cat, name, ow[key], topics.get(key))
        proj["ch"][key] = ch.id


async def _post_panel(key: str, channel: discord.abc.Messageable, view, files: list, pin=True, refresh=False):
    mid = store.data["panels"].get(key)
    if mid:
        try:
            msg = await channel.fetch_message(mid)
            if refresh:
                await msg.edit(view=view)
            return msg
        except discord.NotFound:
            pass
        except discord.HTTPException as e:
            log.warning("panel %s: %s", key, e)
            return None
    msg = await channel.send(view=view, files=files)
    store.data["panels"][key] = msg.id
    if pin:
        await _safe(msg.pin(), f"pin {key}")
        await asyncio.sleep(1)
        await drop_pin_notices(channel)
    return msg


async def drop_pin_notices(channel):
    try:
        async for m in channel.history(limit=10):
            if m.type == discord.MessageType.pins_add:
                await _safe(m.delete(), "pin notice")
    except discord.HTTPException:
        pass


async def repost_panels(guild: discord.Guild):
    for key, mid in list(store.data["panels"].items()):
        ch = _panel_channel(guild, key)
        if ch:
            try:
                old = await ch.fetch_message(mid)
                await old.delete()
            except discord.HTTPException:
                pass
    store.data["panels"] = {}
    await post_panels(guild)
    await store.save()


def _panel_channel(guild, key):
    if ":" in key:
        code, part = key.split(":", 1)
        return store.project_channel(guild, code, part)
    return store.channel(guild, key)


def papply_view(guild) -> discord.ui.LayoutView:
    opts = [discord.SelectOption(label=p["name"], value=code, description=p.get("title", "")[:100])
            for code, p in store.data["projects"].items()][:25]
    select = discord.ui.Select(custom_id="persona:papply", placeholder="Выберите проект",
                               options=opts or [discord.SelectOption(label="Проектов пока нет", value="none")],
                               disabled=not opts)
    return make_card(config.C_BRAND, [
        (B_MAIN, "## Заявка в проект\n"
                 "Выберите проект в меню ниже: бот покажет описание и короткую анкету. "
                 "Ваша анкета из приёмной прикрепится к заявке автоматически.\n\n"
                 "-# Решение придёт в личные сообщения."),
    ], image="project_apply.jpg", rows=[[select]])


async def post_panels(guild: discord.Guild):
    g = lambda k: store.channel(guild, k)

    v = make_card(config.C_BRAND, [
        (B_MAIN, "## Заявка на вступление\n"
                 "Чтобы попасть на сервер, заполните короткую анкету: имя, возраст, увлечения и навыки. "
                 "Владелец рассмотрит её и откроет вам доступ.\n\n"
                 "-# Ответ придёт в личные сообщения — не закрывайте их для участников сервера."),
    ], image="guest.jpg", rows=[[button("Заполнить анкету", "persona:guest:apply", discord.ButtonStyle.primary)]])
    await _post_panel("guest_apply", g("guest_apply"), v, [asset("panels/guest.jpg")])

    await _post_panel("papply", g("papply"), papply_view(guild), [asset("panels/project_apply.jpg")], refresh=True)
    v = make_card(config.C_BRAND, [(B_MAIN, "## Объявления\nГлавное о сервере и проектах. "
                                            "Включите уведомления для этого канала, чтобы ничего не пропустить.")],
                  image="announcements.jpg")
    await _post_panel("ann", g("ann"), v, [asset("panels/announcements.jpg")])

    v = make_card(config.C_BRAND, [(B_MAIN, "## Заявки гостей\nСюда приходят анкеты из приёмной. "
                                            "«Принять» — выбор роли: «Гость» открывает раздел «Общее», «Допуск» — только раздел «Допуск» "
                                            "с двумя голосовыми каналами.")],
                  image="guest_application.jpg")
    await _post_panel("guest_review", g("guest_review"), v, [asset("cards/guest_application.jpg")])

    for code in store.data["projects"]:
        await post_project_panels(guild, code)


async def post_project_panels(guild: discord.Guild, code: str):
    p = store.project(code)
    ch = lambda k: store.project_channel(guild, code, k)
    color = p["color"]

    header = next((f for f in (f"projects/{code}_preview.jpg", f"projects/{code}.jpg") if has_asset(f)), "cards/news.jpg")
    v = make_card(color, [(B_MAIN, f"## {p['name']}\n**{p.get('title', '')}**\n\n{p.get('desc', '')}")],
                  image=Path(header).name)
    await _post_panel(f"{code}:news", ch("news"), v, [asset(header)])

    v = make_card(color, [(B_MAIN, f"## Предложения · {p['name']}\n"
                                   "Есть идея для проекта? Нажмите «Предложить» — бот оформит её карточкой в этом канале. "
                                   "Руководство рассмотрит предложение и поставит статус.\n\n"
                                   "-# 🟡 На рассмотрении · 🟢 Принято · 🔴 Отклонено")],
                  image="suggestions.jpg",
                  rows=[[button("Предложить", f"persona:sugnew:{code}", discord.ButtonStyle.primary)]])
    await _post_panel(f"{code}:sug", ch("sug"), v, [asset("panels/suggestions.jpg")])

    v = make_card(color, [(B_MAIN, "## Задачи проекта\nЗадачи ставит руководство командой `/задача`. "
                                   "Взять задачу в работу и отметить готовность можно кнопками под карточкой.\n\n"
                                   "-# ⚪ Новая · 🟠 В работе · 🟢 Готово")], image="tasks.jpg")
    await _post_panel(f"{code}:tasks", ch("tasks"), v, [asset("panels/tasks.jpg")])

    v = make_card(color, [(B_MAIN, f"## Заявки · {p['name']}\nСюда приходят анкеты кандидатов вместе с их анкетой гостя. "
                                   "Решают Head, Co-Head и куратор: «Принять» выдаёт роль Junior.")],
                  image="project_application.jpg")
    await _post_panel(f"{code}:apps", ch("apps"), v, [asset("cards/project_application.jpg")])


async def refresh_papply(guild: discord.Guild):
    ch = store.channel(guild, "papply")
    if ch:
        await _post_panel("papply", ch, papply_view(guild), [asset("panels/project_apply.jpg")], refresh=True)


async def apply_branding(bot: discord.Client, guild: discord.Guild):
    kw = {"system_channel": None}
    if (b := _read("brand/server_icon.png")):
        kw["icon"] = b
    if "BANNER" in guild.features and (b := _read("brand/server_banner.jpg")):
        kw["banner"] = b
    if "INVITE_SPLASH" in guild.features and (b := _read("brand/invite_splash.jpg")):
        kw["splash"] = b
    await _safe(guild.edit(reason="PERSONA: оформление", **kw), "guild branding")
    if not store.data.get("avatar_set") and (b := _read("brand/bot_avatar.png")):
        if await _safe(bot.user.edit(avatar=b), "bot avatar") is not None:
            store.data["avatar_set"] = True


async def upload_emoji(guild: discord.Guild):
    folder = ASSETS / "emoji"
    existing = {e.name: e for e in guild.emojis}
    for f in sorted(folder.glob("*.png")):
        name = f"p_{f.stem}"
        e = existing.get(name)
        if e is None:
            e = await _safe(guild.create_custom_emoji(name=name, image=f.read_bytes(), reason="PERSONA"), f"emoji {name}")
        if e:
            store.data["emoji"][f.stem] = str(e)


async def clean_defaults(guild: discord.Guild):
    managed = {c for c in store.data["channels"].values()}
    for p in store.data["projects"].values():
        managed.add(p.get("cat"))
        managed.update(p.get("ch", {}).values())
    names = {n.lower() for n in config.DISCORD_DEFAULT_NAMES}
    for ch in list(guild.channels):
        if ch.id in managed or isinstance(ch, discord.CategoryChannel):
            continue
        if ch.name.lower() in names:
            await _safe(ch.delete(reason="PERSONA: стандартный канал Discord"), f"delete {ch.name}")
    for cat in list(guild.categories):
        if cat.id not in managed and cat.name.lower() in names and not cat.channels:
            await _safe(cat.delete(reason="PERSONA: пустая стандартная категория"), f"delete cat {cat.name}")


async def setup_access(guild: discord.Guild) -> list[str]:
    done = []
    role = await ensure_role(guild, config.ROLE_ACCESS, config.COLOR_ACCESS, discord.Permissions.none(),
                             _read("roles/access.png"))
    store.data["roles"]["access"] = role.id
    done.append(f"роль {role.mention}")
    guest = store.role(guild, "guest")
    if guest and role < guild.me.top_role and guest.position + 1 < guild.me.top_role.position:
        await _safe(role.edit(position=guest.position + 1), "access position")

    ev = guild.default_role
    curator = store.role(guild, "curator")
    ow = {ev: PO(view_channel=False)}
    for r in [role, curator]:
        if r:
            ow[r] = PO(view_channel=True, connect=True, speak=True, stream=True, use_voice_activation=True,
                       send_messages=True, read_message_history=True)
    cat = await ensure_category(guild, config.CAT_ACCESS, ow)
    vcs = [await ensure_voice(guild, cat, name, ow) for name in config.VC_ACCESS]
    store.data["channels"].update(access_cat=cat.id, access_vc1=vcs[0].id, access_vc2=vcs[1].id)
    done.append(f"категория «{cat.name}» и каналы {', '.join(v.mention for v in vcs)}")

    for key in ("reception_cat", "guest_apply"):
        ch = store.channel(guild, key)
        if ch:
            await _safe(ch.set_permissions(role, view_channel=False, reason="PERSONA: допуск"), f"hide {key}")
    done.append("приёмная скрыта для роли")
    await store.save()
    return done


SETUP_LOCK = asyncio.Lock()


async def run_setup(bot: discord.Client, guild: discord.Guild, report=None):
    if SETUP_LOCK.locked():
        if report:
            await _safe(report("Настройка уже идёт, подождите."), "report")
        return
    async with SETUP_LOCK:
        await _run_setup(bot, guild, report)


async def _run_setup(bot: discord.Client, guild: discord.Guild, report=None):
    async def say(t):
        log.info(t)
        if report:
            await _safe(report(t), "report")

    if not guild.me.guild_permissions.administrator:
        await say("Нужны права администратора: выдайте их роли бота.")
        return

    data_ch = await ensure_data_channel(guild)
    await store.attach(data_ch)

    await say("Роли сервера…")
    await setup_server_roles(guild)

    await say("Проекты…")
    if not store.data.get("defaults_done"):
        for p in config.DEFAULT_PROJECTS:
            store.data["projects"].setdefault(p["code"], dict(p))
        store.data["defaults_done"] = True
    for code, p in list(store.data["projects"].items()):
        await setup_project(guild, p)
    await order_roles(guild)

    await say("Категории и каналы…")
    await setup_base_channels(guild)

    await say("Эмодзи и оформление…")
    await upload_emoji(guild)
    await apply_branding(bot, guild)

    await say("Панели и кнопки…")
    await post_panels(guild)
    await clean_defaults(guild)

    await store.save()
    await say("Готово. Сервер PERSONA собран.")
