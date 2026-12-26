"""Роли за активность: сообщения и клипы дают очки, очки открывают роли.
Бот сам ничего не выдаёт: пишет разработчику, кто заслужил, и ждёт команду «выдать»."""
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
    new = []
    for uid, n in got.items():
        k = _key(p, uid)
        was, now_ = points.get(k, 0), points.get(k, 0) + n
        points[k] = now_
        for role, need in LEVELS:
            if was < need <= now_ and p.state["roles"].get(role) in p.b.live_roles:
                new.append({"user": uid, "role": role, "points": now_, "lang": where[uid]})
    if new:
        p.state.setdefault("earned", []).extend(new)
    if got:
        p.b.save()
    if new:
        p._tell("🎖️ Заслужили роль за активность:\n" + listing(p) + "\nВыдать всем: `выдать`, выборочно: `выдать 1 3`, никому: `выдать нет`.")
    return len(new)


def listing(p: Posts) -> str:
    return "\n".join(f"{i}. <@{r['user']}>: **{p.b.live_roles[p.state['roles'][r['role']]]['name']}**, очков: {r['points']}"
                     for i, r in enumerate(p.state.get("earned", [])[:20], 1))


def give(p: Posts, nums: list | None) -> list:
    """Выдаёт роли, которые одобрил разработчик: nums по списку, None значит всем. Остальные ждут дальше."""
    rows, done = p.state.get("earned", []), []
    for r in [x for i, x in enumerate(rows, 1) if nums is None or i in nums]:
        rid = p.state["roles"].get(r["role"])
        try:
            p.api.put(f"/guilds/{p.b.gid}/members/{r['user']}/roles/{rid}", None, "Activity role")
        except ApiError:
            pass   # человек вышел или у бота нет прав
        else:
            done.append(r)
            p.api.post(f"/channels/{p.state['channels']['chat.' + r['lang']]}/messages", {
                "content": HELLO[r["lang"]].format(user=f"<@{r['user']}>", role=p.b.live_roles[rid]["name"]),
                "allowed_mentions": {"users": [r["user"]]}})
        rows.remove(r)
        p.b.save()
    return done
