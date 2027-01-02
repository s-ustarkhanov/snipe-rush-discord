"""Конкурсы: запуск, подсчёт голосов и итоги. Победителя всегда подтверждает человек."""
from __future__ import annotations

import datetime as dt
import os
import random
import urllib.parse

from content import Doc, TextError
from discord_api import ApiError
from nicks import button, owe
from levels import key
from posts import Posts, created, utcnow

VOTE, JOIN = "👍", "🎉"


def templates(p: Posts) -> list:
    d = os.path.join(p.texts.st.dir, "contests")
    return [Doc(os.path.join(d, f)) for f in sorted(os.listdir(d)) if f.endswith(".txt")] if os.path.isdir(d) else []


def running(p: Posts) -> dict | None:
    return next((c for c in p.state.get("contests", []) if not c.get("done")), None)


def _extra(p: Posts, end: dt.datetime, prize_ru: str, prize_en: str) -> dict:
    local = end.astimezone(p.texts.st.tz).strftime("%d.%m.%Y %H:%M")
    return {"deadline": (f"<t:{int(end.timestamp())}:F>", local), "prize": prize_ru, "prize_en": prize_en}


def prepare(p: Posts, doc: Doc, days: int, prize_ru: str, prize_en: str, now=None):
    now = now or utcnow()
    end = (now + dt.timedelta(days=days)).replace(minute=0, second=0, microsecond=0)
    return end, _extra(p, end, prize_ru, prize_en)


def start(p: Posts, doc: Doc, end: dt.datetime, extra: dict, now=None) -> str:
    now = now or utcnow()
    if running(p):
        raise TextError("Один конкурс уже идёт. Сначала подведи его итоги.")
    kind = doc.meta.get("kind", "vote")
    chans = p.state["channels"]
    if any(not chans.get(f"{k}.{x}") for k in ("contests", "entries") for x in p.texts.st.langs):
        raise TextError("Каналы конкурсов не найдены. Сначала нужна настройка сервера.")
    posts = []
    for lang in p.langs(doc):
        cid = chans[f"contests.{lang}"]
        m = p.b.send(cid, p.texts.message(doc, p.state, now, extra, lang), salt=now.isoformat())
        posts.append({"lang": lang, "channel": cid, "post": m["id"]})
    p.state.setdefault("contests", []).append({
        "posts": posts, "name": p.texts.fill(doc.sections["RU"][0], p.state, plain=True, extra=extra),
        "name_en": p.texts.fill(doc.sections.get("EN", doc.sections["RU"])[0], p.state, plain=True, extra=extra, lang="en"),
        "kind": kind, "start": now.isoformat(), "end": end.isoformat(), "prize": extra["prize"],
        "prize_en": extra["prize_en"]})
    p.b.save()
    if kind == "giveaway":
        for x in posts:
            p.api.put(f"/channels/{x['channel']}/messages/{x['post']}/reactions/{urllib.parse.quote(JOIN)}/@me")
    return " ".join(p.url(x["channel"], {"id": x["post"]}) for x in posts)


def _reactors(p: Posts, cid: str, mid: str, emoji: str) -> list:
    out, after = [], "0"
    while True:
        page = p.api.get(f"/channels/{cid}/messages/{mid}/reactions/{urllib.parse.quote(emoji)}?limit=100&after={after}")
        out += [u for u in page if not u.get("bot")]
        if len(page) < 100:
            return out
        after = page[-1]["id"]


def _entries(p: Posts, c: dict) -> list:
    """Темы форума «работы», созданные пока шёл конкурс, вместе с уснувшими."""
    forums = [p.state["channels"][f"entries.{x}"] for x in p.texts.st.langs]
    threads = [t for t in p.api.get(f"/guilds/{p.b.gid}/threads/active")["threads"] if t.get("parent_id") in forums]
    for forum in forums:
        before = ""
        while True:
            r = p.api.get(f"/channels/{forum}/threads/archived/public?limit=100{before}")
            threads += r["threads"]
            if not r.get("has_more") or not r["threads"]:
                break
            before = "&before=" + urllib.parse.quote(r["threads"][-1]["thread_metadata"]["archive_timestamp"])
    a, z = (dt.datetime.fromisoformat(c[k]) for k in ("start", "end"))
    return list({t["id"]: t for t in threads if a <= created(t["id"]) <= z}.values())


def tally(p: Posts, c: dict) -> list:
    """[{user, name, votes, thread}] по убыванию; для розыгрыша: все участники без порядка."""
    if c["kind"] == "giveaway":
        users = {u["id"]: u for x in c["posts"] for u in _reactors(p, x["channel"], x["post"], JOIN)}.values()
        return [{"user": u["id"], "name": u.get("global_name") or u.get("username", "?"), "votes": 0, "thread": None}
                for u in users if u["id"] != p.b.guild["owner_id"]]
    best = {}
    for t in _entries(p, c):
        try:
            m = p.api.get(f"/channels/{t['id']}/messages/{t['id']}")
        except ApiError as e:
            if e.status == 404:   # автор удалил работу
                continue
            raise
        author = m["author"]["id"]
        # Голос за себя не считается, и у каждого в зачёт идёт одна лучшая работа.
        votes = len({u["id"] for u in _reactors(p, t["id"], t["id"], VOTE)} - {author})
        row = {"user": author, "name": f"{m['author'].get('username', '?')}: {t['name']}", "votes": votes,
               "thread": t["id"]}
        if author not in best or votes > best[author]["votes"]:
            best[author] = row
    return sorted(best.values(), key=lambda r: -r["votes"])


def draw(p: Posts, rows: list, n: int) -> list:
    """Случайные победители среди тех, кто ещё на сервере."""
    rows, out = list(rows), []
    random.SystemRandom().shuffle(rows)
    for r in rows:
        if len(out) == n:
            break
        try:
            p.api.get(f"/guilds/{p.b.gid}/members/{r['user']}")
            out.append(r)
        except ApiError as e:
            if e.status != 404:
                raise
    return out


def finish(p: Posts, c: dict, winners: list) -> tuple:
    """Публикует итоги и выдаёт первому роль. Возвращает (ссылка, выдана ли роль)."""
    medals = ["🥇", "🥈", "🥉"]

    def lines(word):
        out = []
        for i, w in enumerate(winners):
            mark = medals[i] if c["kind"] == "vote" and i < 3 else "🎉"
            out.append(f"{mark} <@{w['user']}>" + (f" · <#{w['thread']}> · {w['votes']} {word}" if w["thread"] else ""))
        return "\n".join(out)

    plain = "\n".join(w["name"] for w in winners)
    doc = Doc(p.texts._common("contest-results"))
    ids, urls = [w["user"] for w in winners][:20], []
    for x in c["posts"]:
        msg = p.texts.message(doc, p.state, None, {
            "contest": c["name"], "contest_en": c["name_en"], "winners": (lines(VOTE), plain),
            "prize": c["prize"], "prize_en": c["prize_en"]}, x["lang"])
        msg["content"] = (msg.get("content", "") + " " + " ".join(f"<@{i}>" for i in ids)).strip()
        msg["allowed_mentions"] = dict(roles=msg["allowed_mentions"].get("roles", []), users=ids)
        if any(key(p, i) not in p.state.get("nicks", {}) for i in ids):
            msg["components"] = msg.get("components", []) + button(x["lang"])
        urls.append(p.url(x["channel"], p.b.send(x["channel"], msg, salt=x["post"])))
    c["done"] = True
    p.b.save()
    for i, w in enumerate(winners, 1):
        owe(p, w["user"], c["prize"], f"{c['name']}, место {i}" if c["kind"] == "vote" else c["name"])
    role, given = p.state["roles"].get("winner"), False
    if role and winners:
        try:
            p.api.put(f"/guilds/{p.b.gid}/members/{winners[0]['user']}/roles/{role}")
            given = True
        except ApiError:
            pass   # после снятия «Администратора» бот роли не выдаёт, это скажет меню
    return " ".join(urls), given
