"""Роли за активность: сообщения и клипы дают очки, очки открывают роли. Роли только добавляются."""
from __future__ import annotations

import hashlib

from discord_api import ApiError
from posts import Posts, utcnow

LEVELS = [("lvl1", 30), ("lvl2", 250), ("lvl3", 1000)]   # ключ роли и сколько нужно очков
PLACES = {"chat": 1, "lfg": 1, "clips": 5, "art": 5}      # очков за сообщение; в клипах и арте только за файл или ссылку
CAP = 15                                                   # больше за один обход не начисляем: спам не поможет
HELLO = {"ru": "{user} получает роль **{role}** за активность! Так держать.",
         "en": "{user} just earned the **{role}** role for being active! Keep it up."}


def _key(p: Posts, uid: str) -> str:
    """Память лежит в открытом репозитории, поэтому вместо id хранится отпечаток, который без токена не разгадать."""
    return hashlib.sha256((p.api._token + uid).encode()).hexdigest()[:16]


def run(p: Posts, now=None) -> int:
    marks, points = p.state.setdefault("lvl_after", {}), p.state.setdefault("points", {})
    got, where = {}, {}
    for name, price in PLACES.items():
        for lang in p.texts.st.langs:
            cid = p.state["channels"].get(f"{name}.{lang}")
            if cid not in p.b.live:
                continue
            for _ in range(5):
                page = p.api.get(f"/channels/{cid}/messages?limit=100&after={marks.get(cid, '0')}")
                for m in page:
                    if m["author"].get("bot") or m.get("type", 0) not in (0, 19):
                        continue
                    if price > 1 and not (m.get("attachments") or m.get("embeds")):
                        continue
                    uid = m["author"]["id"]
                    got[uid] = min(CAP, got.get(uid, 0) + price)
                    where[uid] = lang
                if page:
                    marks[cid] = max((m["id"] for m in page), key=int)
                if len(page) < 100:
                    break
    up = 0
    for uid, n in got.items():
        k = _key(p, uid)
        old, new = points.get(k, 0), points.get(k, 0) + n
        points[k] = new
        for role, need in LEVELS:
            rid = p.state["roles"].get(role)
            if not old < need <= new or rid not in p.b.live_roles:
                continue
            try:
                p.api.put(f"/guilds/{p.b.gid}/members/{uid}/roles/{rid}", None, "Activity role")
            except ApiError:
                continue   # человек вышел или у бота нет прав
            up += 1
            if up <= 5:
                p.api.post(f"/channels/{p.state['channels']['chat.' + where[uid]]}/messages", {
                    "content": HELLO[where[uid]].format(user=f"<@{uid}>", role=p.b.live_roles[rid]["name"]),
                    "allowed_mentions": {"users": [uid]}})
    if got:
        p.b.save()
    return up
