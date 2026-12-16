import discord

import config
from store import store


def is_owner(m: discord.Member) -> bool:
    if m.id == m.guild.owner_id or m.guild_permissions.administrator:
        return True
    r = store.role(m.guild, "owner")
    return bool(r and r in m.roles)


def is_curator(m: discord.Member) -> bool:
    r = store.role(m.guild, "curator")
    return bool(r and r in m.roles)


def is_staff(m: discord.Member) -> bool:
    return is_owner(m) or is_curator(m)


def rank_in(m: discord.Member, code: str) -> str | None:
    roles = store.project_roles(m.guild, code)
    best, lvl = None, 0
    for rank, role in roles.items():
        if role in m.roles and config.RANK_LEVEL[rank] > lvl:
            best, lvl = rank, config.RANK_LEVEL[rank]
    return best


def level_in(m: discord.Member, code: str) -> int:
    if is_staff(m):
        return 10
    r = rank_in(m, code)
    return config.RANK_LEVEL[r] if r else 0


def is_lead(m: discord.Member, code: str) -> bool:
    return level_in(m, code) >= config.RANK_LEVEL["cohead"]


def in_project(m: discord.Member, code: str) -> bool:
    return level_in(m, code) > 0


def member_projects(m: discord.Member) -> list[str]:
    return [code for code in store.data["projects"] if rank_in(m, code)]


def lead_projects(m: discord.Member) -> list[str]:
    if is_staff(m):
        return list(store.data["projects"])
    return [code for code in store.data["projects"] if is_lead(m, code)]


def has_access_role(m: discord.Member) -> bool:
    r = store.role(m.guild, "access")
    return bool(r and r in m.roles)


def is_member(m: discord.Member) -> bool:
    if is_staff(m):
        return True
    g = store.role(m.guild, "guest")
    if g and g in m.roles:
        return True
    return bool(member_projects(m))
