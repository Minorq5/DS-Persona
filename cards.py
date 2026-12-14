from pathlib import Path

import discord
from discord import ui

import config

ASSETS = Path(__file__).parent / "assets"
SEP = "—sep—"

B_MAIN, B_META, B_EXTRA, B_STATUS, B_PING = 101, 102, 103, 104, 105


class Card(ui.LayoutView):
    def __init__(self):
        super().__init__(timeout=None)


def asset(rel: str) -> discord.File:
    p = ASSETS / rel
    return discord.File(p, filename=p.name)


def has_asset(rel: str) -> bool:
    return (ASSETS / rel).exists()


def button(label: str, cid: str, style=discord.ButtonStyle.secondary, emoji=None, disabled=False) -> ui.Button:
    return ui.Button(label=label, custom_id=cid, style=style, emoji=emoji, disabled=disabled)


def make_card(accent: int, blocks: list, image: str | None = None, rows: list | None = None,
              media_url: str | None = None) -> Card:
    v = Card()
    c = ui.Container(accent_colour=accent)
    if image:
        c.add_item(ui.MediaGallery(discord.MediaGalleryItem(f"attachment://{image}")))
    for b in blocks:
        if b == SEP:
            c.add_item(ui.Separator(spacing=discord.SeparatorSpacing.small))
        else:
            bid, text = b
            if text:
                c.add_item(ui.TextDisplay(text, id=bid) if bid else ui.TextDisplay(text))
    if media_url:
        c.add_item(ui.MediaGallery(discord.MediaGalleryItem(media_url)))
    for r in rows or []:
        if r:
            c.add_item(ui.ActionRow(*r))
    v.add_item(c)
    return v


def read_blocks(message: discord.Message) -> dict[int, str]:
    out: dict[int, str] = {}

    def walk(items):
        for it in items:
            if isinstance(it, discord.components.TextDisplay):
                if it.id is not None:
                    out[it.id] = it.content
            for attr in ("children", "components"):
                kids = getattr(it, attr, None)
                if kids:
                    walk(kids)

    walk(message.components)
    return out


def image_of(message: discord.Message) -> str | None:
    return message.attachments[0].filename if message.attachments else None


def status_line(kind: str, text: str, by: str | None = None, note: str | None = None) -> str:
    dot = {"pending": "🟡", "ok": "🟢", "no": "🔴", "work": "🟠", "new": "⚪"}.get(kind, "⚪")
    out = f"{dot} **{text}**" + (f" · {by}" if by else "")
    return out + (f"\n-# {note}" if note else "")


def accent_for(kind: str) -> int:
    return {"pending": config.C_PENDING, "ok": config.C_OK, "no": config.C_NO,
            "work": config.C_PENDING, "new": config.C_NEUTRAL}.get(kind, config.C_BRAND)


def rebuild(message: discord.Message, layout: list, accent: int, override: dict | None = None,
            rows: list | None = None) -> Card:
    texts = read_blocks(message)
    texts.update(override or {})
    blocks = []
    for item in layout:
        if item == SEP:
            if blocks and blocks[-1] != SEP:
                blocks.append(SEP)
        elif texts.get(item):
            blocks.append((item, texts[item]))
    while blocks and blocks[-1] == SEP:
        blocks.pop()
    return make_card(accent, blocks, image=image_of(message), rows=rows)


async def dm(user: discord.abc.User, view: Card, files: list | None = None) -> bool:
    try:
        await user.send(view=view, files=files or [])
        return True
    except (discord.Forbidden, discord.HTTPException):
        return False
