"""Ники в Roblox: игрок пишет свой ник в канал, бот проверяет его и сообщает разработчику, кому какой приз выдать."""
from __future__ import annotations

import json
import re
import urllib.request

from levels import _key
from posts import Posts

OK, NO = "%E2%9C%85", "%E2%9D%93"   # ✅ и ❓
MISS = {"ru": "Не нашёл такой ник в Roblox. Напиши только ник, без @ и других слов.",
        "en": "I can't find that Roblox username. Send just the username, without @ or other words."}


def roblox_user(name: str) -> dict | None:
    """{id, name} с Roblox или None, если такого ника нет. Сеть подвела: OSError, попробуем в другой раз."""
    req = urllib.request.Request("https://users.roblox.com/v1/usernames/users", method="POST",
                                 data=json.dumps({"usernames": [name], "excludeBannedUsers": True}).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "server-setup"})
    with urllib.request.urlopen(req, timeout=15) as r:
        found = json.loads(r.read())["data"]
    return {"id": found[0]["id"], "name": found[0]["name"]} if found else None


def _say(p: Posts, owed: dict, nick: dict):
    p._tell(f"🎁 Выдай приз в игре: ник **{nick['name']}** (id {nick['id']}), {owed['prize']}. За что: {owed['why']}.")


def owe(p: Posts, uid: str, prize: str, why: str) -> bool:
    """Запоминает приз. Ник уже известен: сразу говорит разработчику, кому выдать."""
    k, row = _key(p, uid), {"prize": prize, "why": why}
    nick = p.state.setdefault("nicks", {}).get(k)
    if nick:
        _say(p, row, nick)
    else:
        p.state.setdefault("owed", {}).setdefault(k, []).append(row)
    p.b.save()
    return bool(nick)


def run(p: Posts) -> int:
    marks, nicks, n = p.state.setdefault("nick_after", {}), p.state.setdefault("nicks", {}), 0
    for lang in p.texts.st.langs:
        cid = p.state["channels"].get(f"nick.{lang}")
        if cid not in p.b.live:
            continue
        page = p.api.get(f"/channels/{cid}/messages?limit=100&after={marks.get(cid, '0')}")
        for m in sorted(page, key=lambda m: int(m["id"])):
            if not m["author"].get("bot") and m.get("type", 0) in (0, 19):
                if not m.get("content") and not m.get("attachments"):   # Discord скрывает текст от бота
                    if not p.state.get("intent_told"):
                        p.state["intent_told"] = True
                        p._tell("Я не вижу текст сообщений, поэтому не могу прочитать ники. На странице бота в Discord "
                                "Developer Portal, раздел Bot, включи Message Content Intent.")
                    p.b.save()
                    return n
                g = re.fullmatch(r"\W*?@?(\w{3,20})\W*", m["content"].strip(), re.A)
                try:
                    nick = roblox_user(g[1]) if g else None
                except (OSError, ValueError, KeyError):
                    break   # Roblox не ответил: вернёмся к этому сообщению в следующий раз
                p.api.put(f"/channels/{cid}/messages/{m['id']}/reactions/{OK if nick else NO}/@me")
                if nick:
                    k = _key(p, m["author"]["id"])
                    nicks[k], n = nick, n + 1
                    for row in p.state.get("owed", {}).pop(k, []):
                        _say(p, row, nick)
                else:
                    p.api.post(f"/channels/{cid}/messages", {
                        "content": MISS[lang], "message_reference": {"message_id": m["id"], "fail_if_not_exists": False},
                        "allowed_mentions": {"parse": [], "replied_user": True}})
            marks[cid] = m["id"]
            p.b.save()
    return n
