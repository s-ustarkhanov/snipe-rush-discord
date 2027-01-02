"""Ники в Roblox: игрок пишет свой ник в канал, бот проверяет его и сообщает разработчику, кому какой приз выдать."""
from __future__ import annotations

import datetime as dt
import json
import re
import urllib.request

from discord_api import ApiError
from levels import key
from posts import Posts, utcnow

OK, NO = "%E2%9C%85", "%E2%9D%93"   # ✅ и ❓
MISS = {"en": "I can't find that Roblox username. Send just the username, without @ or other words.",
        "ru": "Не нашёл такой ник в Roblox. Напиши только ник, без @ и других слов."}
TAKEN = {"en": "That username is already linked to another person here. If it's your account, press the button and prove it in a minute.",
         "ru": "Этот ник уже записан за другим человеком. Если аккаунт твой, нажми кнопку и докажи это за минуту."}
ASK = {"en": "press the button and add your Roblox username: that's where rewards go.",
       "ru": "нажми кнопку и укажи свой ник в Roblox: на него приходят награды."}


def _lang(p: Posts, uid: str) -> str:
    """Кто выбрал только русский, с тем бот говорит по-русски, со всеми остальными по-английски."""
    try:
        has = p.api.get(f"/guilds/{p.b.gid}/members/{uid}")["roles"]
    except ApiError:
        return "en"   # человек уже вышел
    ro = p.state["roles"]
    return "ru" if ro.get("lang-ru") in has and ro.get("lang-en") not in has else "en"


def roblox_user(name: str) -> dict | None:
    """{id, name} с Roblox или None, если такого ника нет. Сеть подвела: OSError, попробуем в другой раз."""
    req = urllib.request.Request("https://users.roblox.com/v1/usernames/users", method="POST",
                                 data=json.dumps({"usernames": [name], "excludeBannedUsers": True}).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "server-setup"})
    with urllib.request.urlopen(req, timeout=15) as r:
        found = json.loads(r.read())["data"]
    return {"id": found[0]["id"], "name": found[0]["name"]} if found else None


def holder(p: Posts, nick: dict) -> str | None:
    """Чей это ник сейчас: один аккаунт Roblox записан только за одним человеком."""
    return next((k for k, v in p.state.get("nicks", {}).items() if v["id"] == nick["id"]), None)


def take(p: Posts, k: str, nick: dict):
    """Записывает ник за человеком. У прежнего хозяина он пропадает, и ждущие призы уходят новому нику человека."""
    nicks = p.state.setdefault("nicks", {})
    for old in [x for x, v in nicks.items() if x != k and v["id"] == nick["id"]]:
        del nicks[old]
    # u и l: человека можно искать по нику (cloudflare/seek.js). off: он это отключил, и новый ник ничего не меняет.
    was = nicks.get(k, {})
    how = {"off": 1} if was.get("off") else next(({"u": x["u"], "l": x.get("l", "en")} for x in (nick, was) if x.get("u")), {})
    nicks[k] = {"id": nick["id"], "name": nick["name"], **how}
    for row in p.state.get("owed", {}).pop(k, []):
        _say(p, row, nick)


NICK = re.compile(r"(?<![а-яёa-z])(?:ник|nick(?:name)?|username)\W{1,20}?@?(\w{3,20})(?!\w)", re.A | re.I)


def find(p: Posts, uid: str, text: str = "") -> dict | None:
    """Ник человека: из подписи к клипу («Ник: Vasya») или тот, что он написал раньше."""
    nicks, k, g = p.state.setdefault("nicks", {}), key(p, uid), NICK.search(text)
    if g and g[1].lower() != nicks.get(k, {}).get("name", "").lower():
        try:
            nick = roblox_user(g[1])
        except (OSError, ValueError, KeyError):
            nick = None   # Roblox не ответил: останется прежний ник
        if nick and holder(p, nick) in (None, k):   # чужой ник из подписи не берём
            take(p, k, nick)
            p.b.save()
    return nicks.get(k)


def command(nick: str, prize: str, why: str) -> str:
    """Готовая команда для чата игры (скрипт game/SnipeRushRewards). Пусто, если в призе нет ни VIP, ни монет."""
    out = ["vip"] if re.search(r"vip|вип", prize, re.I) else []
    coins = re.search(r"\d[\d ]*(?=\s*(?:монет|coin))|^\s*\d[\d ]*\s*$", prize, re.I)
    if coins:
        out.append(re.sub(r"\D", "", coins[0]))
    if not out:
        return ""
    tag = " tag Clip of the Week" if why.startswith("клип недели") else " tag Winner" if why and why != "подарок" else ""
    return f"/give {nick} {' '.join(out)}{tag}"


def _say(p: Posts, owed: dict, nick: dict):
    cmd = command(nick["name"], owed["prize"], owed["why"])
    p._tell(f"🎁 Выдай приз в игре: ник **{nick['name']}** (id {nick['id']}), {owed['prize']}. За что: {owed['why']}."
            + (f"\nКоманда для чата игры:\n```\n{cmd}\n```" if cmd else ""), "prizes")


def owe(p: Posts, uid: str, prize: str, why: str) -> bool:
    """Запоминает приз. Ник уже известен: сразу говорит разработчику, кому выдать."""
    k, row = key(p, uid), {"prize": prize, "why": why}
    nick = p.state.setdefault("nicks", {}).get(k)
    if nick:
        _say(p, row, nick)
    else:
        p.state.setdefault("owed", {}).setdefault(k, []).append(row)
    p.b.save()
    return bool(nick)


def button(lang: str) -> list:
    """Та же кнопка, что в карточке канала: на неё отвечает сайт, cloudflare/nicks.js."""
    return [{"type": 1, "components": [{"type": 2, "style": 3, "custom_id": f"nick:open:{lang}", "emoji": {"name": "🏷️"},
                                        "label": "Указать ник в Roblox" if lang == "ru" else "Add my Roblox username"}]}]


def collect(p: Posts) -> int:
    """Забирает ники, которые игроки указали кнопкой: они лежат в ветке «ники» внутри bot-data."""
    data, n = p.state["channels"].get("bot-data"), 0
    if not data:
        return 0
    room = next((t["id"] for t in p.api.get(f"/guilds/{p.b.gid}/threads/active")["threads"]
                 if t.get("parent_id") == data and t["name"] == "ники"), None)
    while room:
        page = p.api.get(f"/channels/{room}/messages?limit=100&after={p.state.get('nick_note', '0')}")
        for m in sorted(page, key=lambda m: int(m["id"])):
            g = re.fullmatch(r"NICK (\{.*\})", m.get("content", "")) if m["author"].get("bot") else None
            if g:
                x = json.loads(g[1])
                take(p, x["k"], x)
                n += 1
            f = re.fullmatch(r"(ON|OFF|NO) (\{.*\})", m.get("content", "")) if m["author"].get("bot") else None
            if f:   # поиск по нику: включил, отключил, отказал кому-то
                x = json.loads(f[2])
                was = p.state["nicks"].get(x["k"])
                if f[1] == "NO":
                    no = p.state.setdefault("find_no", {}).setdefault(x["k"], [])
                    no += [x["from"]] if x["from"] not in no else []
                elif was:
                    p.state["nicks"][x["k"]] = {"id": was["id"], "name": was["name"], **({"u": x["u"], "l": x["l"]} if f[1] == "ON" else {"off": 1})}
            t = re.fullmatch(r"TRY (\{.*\})", m.get("content", "")) if m["author"].get("bot") else None
            if t:   # Roblox не ответил сайту: проверяем отсюда
                x = json.loads(t[1])
                try:
                    nick = roblox_user(x["name"])
                except (OSError, ValueError, KeyError):
                    p.b.save()
                    return n   # и нам не ответил: вернёмся к записи в следующий раз
                mine = bool(nick) and holder(p, nick) in (None, x["k"])
                if mine:
                    take(p, x["k"], nick)
                    n += 1
                lang = "ru" if x.get("lang") == "ru" else "en"
                text = {"ru": "запомнил твой ник: ", "en": "saved your username: "}[lang] + f"**{nick['name']}** ✅" if mine else (TAKEN if nick else MISS)[lang]
                cid = p.state["channels"].get("nick")
                if cid in p.b.live:
                    p.api.post(f"/channels/{cid}/messages", {"content": f"<@{x['u']}> {text}", "allowed_mentions": {"users": [x["u"]]},
                                                             **({} if mine else {"components": button(lang)})})
            p.state["nick_note"] = m["id"]
        if page:
            p.b.save()
        if len(page) < 100:
            break
    return n


def run(p: Posts, now=None) -> int:
    p.state.setdefault("nicks", {})
    cid = p.state["channels"].get("nick")
    n = collect(p)
    if cid not in p.b.live:
        return 0
    page = p.api.get(f"/channels/{cid}/messages?limit=100&after={p.state.get('nick_seen', '0')}")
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
            k = key(p, m["author"]["id"])
            mine = bool(nick) and holder(p, nick) in (None, k)
            p.api.put(f"/channels/{cid}/messages/{m['id']}/reactions/{OK if mine else NO}/@me")
            if mine:
                take(p, k, nick)
                n += 1
            else:
                p.api.post(f"/channels/{cid}/messages", {
                    "content": (TAKEN if nick else MISS)[_lang(p, m["author"]["id"])], "message_reference": {"message_id": m["id"], "fail_if_not_exists": False},
                    "components": button(_lang(p, m["author"]["id"])), "allowed_mentions": {"parse": [], "replied_user": True}})
        p.state["nick_seen"] = m["id"]
        p.b.save()
    remind(p, cid, now or utcnow())
    return n


def remind(p: Posts, cid: str, now):
    """Кто зашёл больше получаса назад и не написал ник: один раз зовём всех таких одним сообщением."""
    old = str((int((now - dt.timedelta(minutes=30)).timestamp() * 1000) - 1420070400000) << 22)
    late, last = [], p.state.get("join_after", "0")
    for m in p.api.get(f"/channels/{cid}/messages?limit=100"):
        if m.get("type") == 7 and int(p.state.get("join_after", "0")) < int(m["id"]) <= int(old):
            last = max(last, m["id"], key=int)
            uid = m["author"]["id"]
            if not m["author"].get("bot") and key(p, uid) not in p.state["nicks"] and uid not in late:
                late.append(uid)
    if last != p.state.get("join_after", "0"):
        p.state["join_after"] = last
        p.b.save()
        if late and not p.state.get("intent_told"):
            by = {}
            for u in late[:50]:
                by.setdefault(_lang(p, u), []).append(u)
            for lang, users in by.items():
                p.api.post(f"/channels/{cid}/messages", {"content": " ".join(f"<@{u}>" for u in users) + " " + ASK[lang], "components": button(lang),
                                                         "allowed_mentions": {"users": users}})
