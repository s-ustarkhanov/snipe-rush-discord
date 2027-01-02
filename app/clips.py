"""Клип недели: бот находит самые залайканные клипы, человек выбирает лучший, бот поздравляет и выдаёт роли."""
from __future__ import annotations

import datetime as dt
import re
import urllib.parse

from content import Doc, TextError
from discord_api import ApiError
from nicks import button, find, owe
from posts import Posts, created, utcnow

WEEK = dt.timedelta(days=7)
VIDEO = re.compile(r"\.(mp4|mov|webm|mkv|gif)$", re.I)


def top(p: Posts, now=None, days=7) -> list:
    """[{user, name, votes, lang, channel, id}] по убыванию. Голос: один человек, любая реакция, за себя не считается."""
    now, rows = now or utcnow(), []
    for lang in p.texts.st.langs:
        cid, before = p.state["channels"].get(f"clips.{lang}"), ""
        while cid:
            page = p.api.get(f"/channels/{cid}/messages?limit=100{before}")
            for m in page:
                if now - created(m["id"]) > dt.timedelta(days=days) or m["author"].get("bot") or m.get("type", 0) not in (0, 19):
                    continue
                clip = any(e.get("video") for e in m.get("embeds") or []) or any(VIDEO.search(a.get("filename", "")) for a in m.get("attachments") or [])
                likes = sum(r["count"] for r in m.get("reactions") or [])
                if clip and likes:
                    rows.append({"user": m["author"]["id"], "name": m["author"].get("username", "?"), "votes": likes,
                                 "lang": lang, "channel": cid, "id": m["id"], "text": m.get("content", ""),
                                 "emoji": [_code(r["emoji"]) for r in m["reactions"]]})
            if len(page) < 100 or now - created(page[-1]["id"]) > dt.timedelta(days=days):
                break
            before = "&before=" + page[-1]["id"]
    rows.sort(key=lambda r: -r["votes"])
    for r in rows[:10]:
        people = set()
        for e in r.pop("emoji")[:10]:
            people |= {u["id"] for u in p.api.get(f"/channels/{r['channel']}/messages/{r['id']}/reactions/{e}?limit=100&after=0")
                       if not u.get("bot")}
        r["votes"] = len(people - {r["user"]})
    return sorted((r for r in rows[:10] if r["votes"]), key=lambda r: -r["votes"])


def _code(e) -> str:
    return urllib.parse.quote(f"{e['name']}:{e['id']}" if e.get("id") else e["name"])


def _nick(p: Posts, r: dict) -> str:
    nick = find(p, r["user"], r.get("text", ""))
    return f"ник **{nick['name']}**" if nick else "ника нет"


def listing(p: Posts, rows: list) -> str:
    return "\n".join(f"{i}. 👍 {r['votes']} · <@{r['user']}> · {_nick(p, r)} · {p.url(r['channel'], r)}" for i, r in enumerate(rows[:5], 1))


def weekly(p: Posts, now=None) -> bool:
    """Раз в неделю присылает разработчику лучшие клипы. Сам победителя не объявляет: приз выдаёт человек."""
    now = now or utcnow()
    last = p.state.get("last_clips")
    if last and now - dt.datetime.fromisoformat(last) < WEEK:
        return False
    p.state["last_clips"] = now.isoformat()
    p.b.save()
    rows = top(p, now) if last else []
    if rows:
        p._tell("🎬 Лучшие клипы недели:\n" + listing(p, rows) + "\nНаградить: `клип 1 5000 монет` или `клип 1 VIP`.")
    return bool(rows)


def reward(p: Posts, r: dict, prize: str, prize_en: str) -> tuple:
    """Пост о клипе недели в обеих папках и роли автору. Возвращает (ссылки, выданные роли)."""
    doc, urls = Doc(p.texts._common("clip-week")), []
    for lang in p.langs(doc):
        cid = p.state["channels"].get(f"contests.{lang}")
        if not cid:
            raise TextError("Канал конкурсов не найден.")
        msg = p.texts.message(doc, p.state, None, {"author": (f"<@{r['user']}>", r["name"]), "prize": prize,
                                                   "prize_en": prize_en, "clip": p.url(r["channel"], r)}, lang)
        msg["content"] = (msg.get("content", "") + f" <@{r['user']}>").strip()
        if not find(p, r["user"], r.get("text", "")):
            msg["components"] = msg.get("components", []) + button(lang)
        msg["allowed_mentions"] = dict(roles=msg["allowed_mentions"].get("roles", []), users=[r["user"]])
        urls.append(p.url(cid, p.b.send(cid, msg, salt=r["id"])))
    find(p, r["user"], r.get("text", ""))
    ro, given = p.state["roles"], []
    old = p.state.get("clip_holder")
    if old and old != r["user"] and ro.get("clip"):
        _role(p, "delete", old, ro["clip"])   # роль «клип недели» переходящая
    for key in ["clip"] + (["vip"] if re.search(r"vip|вип", prize, re.I) else []):
        if ro.get(key) and _role(p, "put", r["user"], ro[key]):
            given.append(p.b.live_roles[ro[key]]["name"])
    p.state["clip_holder"] = r["user"]
    owe(p, r["user"], prize, "клип недели")
    p.b.save()
    return " ".join(urls), given


def _role(p: Posts, method: str, user: str, role: str) -> bool:
    try:
        p.api.call(method.upper(), f"/guilds/{p.b.gid}/members/{user}/roles/{role}", None, "Clip of the week")
        return True
    except ApiError:
        return False   # человек вышел или у бота нет прав: команда об этом скажет
