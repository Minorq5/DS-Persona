import asyncio
import io
import json

import discord

import config


def _empty() -> dict:
    return {
        "roles": {},
        "channels": {},
        "projects": {},
        "guests": {},
        "pending_guest": [],
        "pending_project": {},
        "panels": {},
        "emoji": {},
        "counters": {"sug": 0, "task": 0},
    }


class Store:
    FILE = "persona_store.json"

    def __init__(self):
        self.data = _empty()
        self._lock = asyncio.Lock()
        self._msg: discord.Message | None = None
        self._channel: discord.TextChannel | None = None

    async def attach(self, channel: discord.TextChannel):
        self._channel = channel
        async for msg in channel.history(limit=50):
            if msg.author.id == channel.guild.me.id and msg.attachments:
                att = next((a for a in msg.attachments if a.filename == self.FILE), None)
                if att:
                    try:
                        loaded = json.loads((await att.read()).decode("utf-8"))
                        base = _empty()
                        base.update(loaded)
                        self.data = base
                        self._msg = msg
                        return
                    except Exception:
                        pass

    async def save(self):
        if not self._channel:
            return
        async with self._lock:
            raw = json.dumps(self.data, ensure_ascii=False, indent=1).encode("utf-8")
            f = discord.File(io.BytesIO(raw), filename=self.FILE)
            try:
                if self._msg:
                    self._msg = await self._msg.edit(content="Данные бота. Не удаляйте это сообщение.", attachments=[f])
                    return
            except discord.HTTPException:
                self._msg = None
            self._msg = await self._channel.send("Данные бота. Не удаляйте это сообщение.", file=f)

    def role(self, guild: discord.Guild, key: str) -> discord.Role | None:
        rid = self.data["roles"].get(key)
        return guild.get_role(rid) if rid else None

    def channel(self, guild: discord.Guild, key: str):
        cid = self.data["channels"].get(key)
        return guild.get_channel(cid) if cid else None

    def project(self, code: str) -> dict | None:
        return self.data["projects"].get(code)

    def project_roles(self, guild: discord.Guild, code: str) -> dict[str, discord.Role]:
        p = self.project(code) or {}
        out = {}
        for rank, rid in p.get("roles", {}).items():
            r = guild.get_role(rid)
            if r:
                out[rank] = r
        return out

    def all_project_role_ids(self) -> set[int]:
        ids = set()
        for p in self.data["projects"].values():
            ids.update(p.get("roles", {}).values())
        return ids

    def project_by_category(self, category_id: int | None) -> str | None:
        if not category_id:
            return None
        for code, p in self.data["projects"].items():
            if p.get("cat") == category_id:
                return code
        return None

    def project_channel(self, guild: discord.Guild, code: str, key: str):
        p = self.project(code) or {}
        cid = p.get("ch", {}).get(key)
        return guild.get_channel(cid) if cid else None

    def e(self, name: str) -> str:
        v = self.data["emoji"].get(name)
        return f"{v} " if v else ""

    def next_id(self, key: str) -> int:
        self.data["counters"][key] = self.data["counters"].get(key, 0) + 1
        return self.data["counters"][key]


store = Store()
