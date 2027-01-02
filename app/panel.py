"""Пульт: всё, что умеет сайт управления сервером. Каждая кнопка на сайте вызывает одну функцию do_...

На сайте этот код работает прямо в браузере (см. web.py), а запросы к Discord идут через Cloudflare, где лежит токен."""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import re
import secrets
import sys
import time
import traceback
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import clips  # noqa: E402
import contests as ct  # noqa: E402
import discord_api as da  # noqa: E402
import levels  # noqa: E402
import memory  # noqa: E402
import nicks  # noqa: E402
import posts as ps  # noqa: E402
import schedule  # noqa: E402
import store  # noqa: E402
from builder import FORUM, NEWS, TEXT, Builder  # noqa: E402
from content import ROOT, TEXTS, Doc, Settings, TextError, Texts, card, is_card, uncard  # noqa: E402

VERSION = "1.0"
UI = os.path.join(ROOT, "site")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".png": "image/png", ".ico": "image/x-icon", ".jpg": "image/jpeg"}
REASON = "Control panel"
REASONS = {"spam": "Spam", "insult": "Insults", "cheat": "Cheating", "scam": "Scam", "nsfw": "Adult content", "other": "Rules"}


class Problem(Exception):
    """Понятная человеку причина, почему не получилось."""


def sid(v) -> str:
    """Номер из Discord: только цифры, чтобы в адрес запроса не попало лишнее."""
    v = str(v or "")
    if not re.fullmatch(r"\d{15,21}", v):
        raise Problem("Не понимаю, о чём речь. Обнови окно и попробуй ещё раз.")
    return v


def name_of(u: dict) -> str:
    return u.get("global_name") or u.get("username") or "?"


FILES = ("Your files are too big", "Файлы для бота слишком большие")
WANT = {"🛡️": "mod", "🤝": "helper", "🎥": "creator", "▶️": "youtuber", "🔴": "streamer"}
PUNISH = ("ban", "kick", "mute")
DANGER = sum(1 << b for b in (3, 4, 5, 28, 29))   # администратор, каналы, сервер, роли, вебхуки
HELLO = {   # по-русски, по-английски
    "helper": ("добро пожаловать в команду! 🤝 Теперь у тебя роль Helper. Загляни в {crew}: там написано, кто что делает, и там же можно спросить совета.",
               "welcome to the team! 🤝 You have the Helper role now. Check out {crew}: it says who does what, and you can ask for advice there."),
    "mod": ("добро пожаловать в команду! 🛡️ Теперь у тебя роль Moderator. Сначала прочитай две карточки в {crew}: кто что делает и за что какое наказание. И включи в Discord двухфакторную защиту, чтобы твой аккаунт не украли.",
            "welcome to the team! 🛡️ You have the Moderator role now. First read the two cards in {crew}: who does what, and what each violation gets. Please turn on two-factor authentication in Discord so nobody steals your account."),
    "creator": ("рады тебе! 🎥 Теперь у тебя роль Creator. Кидай видео и стримы по игре в канал с клипами, лучшие можем показать в новостях.",
                "great to have you! 🎥 You have the Creator role now. Drop your videos and streams about the game in the clips channel, we may show the best ones in the news.")}
for _k, _n in (("youtuber", "YouTuber"), ("streamer", "Streamer")):
    HELLO[_k] = tuple(x.replace("Creator", _n) for x in HELLO["creator"])
NOT_NOW = ("спасибо за заявку! Сейчас мы взяли других, но это не навсегда. Играй, общайся, помогай новичкам и попробуй ещё раз через месяц.",
           "thanks for applying! We went with other people this time, but it's not forever. Play, chat, help newcomers and try again in a month.")


class Panel:
    def __init__(self, sleep=time.sleep):
        self.api = self.gid = self.me = self.guild = None
        self.sleep, self.cache, self.lastmsg = sleep, {}, {}
        self.last = {"at": None, "result": "ещё не проверял"}
        self.token = None

    # ------------------------------------------------------------ вход

    def make_api(self, token: str):
        return da.Api(token)

    def connect(self, token: str | None = None) -> bool:
        token = token or self.token or os.environ.get("DISCORD_TOKEN")
        if not token:
            return False
        api = self.make_api(token)
        me = api.get("/users/@me")
        if not me.get("bot"):
            raise Problem("Это токен обычного аккаунта. Discord за такое блокирует, нужен токен бота.")
        guilds = api.get("/users/@me/guilds")
        if not guilds:
            raise Problem("Бот ещё не добавлен ни на один сервер.")
        known = store.read("current").get("guild")
        gid = known if any(g["id"] == known for g in guilds) else guilds[0]["id"]
        store.write("current", {"guild": gid})
        self.api, self.me, self.gid, self.token = api, me, gid, token
        self.guild = api.get(f"/guilds/{gid}")
        self.cache.clear()
        try:
            memory.peek(api, gid, me["id"])
        except da.Unclear:
            pass   # подтянется при первой проверке
        return True

    def need(self):
        if not self.api:
            raise Problem("Сначала подключи бота.")

    def fresh(self, key: str, seconds: float, load):
        """Ответ Discord, который можно не спрашивать заново несколько секунд."""
        at, v = self.cache.get(key, (0, None))
        if time.monotonic() - at > seconds or v is None:
            v = load()
            self.cache[key] = (time.monotonic(), v)
        return v

    def channels(self, seconds=20) -> list:
        return self.fresh("channels", seconds, lambda: self.api.get(f"/guilds/{self.gid}/channels"))

    def roles(self, seconds=60) -> list:
        return self.fresh("roles", seconds, lambda: self.api.get(f"/guilds/{self.gid}/roles"))

    def keys(self) -> dict:
        """{ключ канала: id} из общей памяти бота."""
        return store.read(self.gid).get("channels", {})

    def posts(self) -> ps.Posts:
        b = Builder(self.api, self.gid, Settings(), say=lambda *a: None)
        b.check_texts()
        b.load()
        return ps.Posts(b)

    def shared(self, wait=45):
        return memory.Shared(self.api, self.gid, self.me["id"], wait=wait, need=True, sleep=self.sleep)

    # ------------------------------------------------------------ автоматика

    def tick(self):
        try:
            with self.shared(wait=0):
                p = self.posts()
                result = p.tick()
        except store.Busy:
            return
        except store.Missing:
            result = "жду общую память бота"
        except (da.ApiError, da.Unclear, TextError) as e:
            result = "ошибка: " + da.explain(e)
        except Exception as e:
            store.log(traceback.format_exc())
            result = f"сбой: {type(e).__name__}"
        self.last = {"at": ps.utcnow().isoformat(), "result": result}
        return self.last

    # ------------------------------------------------------------ общее

    def do_status(self, a):
        out = {"version": VERSION, "connected": bool(self.api), "last": self.last}
        if not self.api:
            try:
                self.connect()
            except (da.ApiError, da.Unclear, Problem) as e:
                out["problem"] = da.explain(e)
        if self.api:
            g = self.fresh("guild", 60, lambda: self.api.get(f"/guilds/{self.gid}?with_counts=true"))
            out.update(connected=True, guild={"id": self.gid, "name": g["name"], "icon": g.get("icon"),
                                              "owner": g["owner_id"], "members": g.get("approximate_member_count"),
                                              "online": g.get("approximate_presence_count"), "boosts": g.get("premium_subscription_count") or 0},
                       bot={"id": self.me["id"], "name": self.me["username"], "avatar": self.me.get("avatar")},
                       keys=self.keys())
        return out

    def do_token(self, a):
        token = da.clean_token(str(a.get("token", "")))
        if not da.looks_like_token(token):
            raise Problem("Это не похоже на токен бота. Нужна длинная строка с двумя точками со страницы Bot.")
        self.connect(token)
        return self.do_status(a)

    def do_tick(self, a):
        """Автоматика бота, пока пульт открыт: ники, команды, новые жалобы, посты по расписанию."""
        self.need()
        return self.tick() or self.last

    def do_names(self, a):
        """Каналы и роли, чтобы показывать названия вместо номеров."""
        self.need()
        return {"channels": [{k: c.get(k) for k in ("id", "name", "type", "parent_id", "position", "topic", "rate_limit_per_user")}
                             | {"locked": self._locked(c), "hidden": self._hidden(c)}
                             for c in self.channels(0 if a.get("now") else 20)],
                "roles": [{k: r.get(k) for k in ("id", "name", "color", "position", "managed", "hoist", "mentionable")}
                          for r in self.roles(0 if a.get("now") else 60)], "keys": self.keys()}

    def _bit(self, c, bit):
        return any(o["id"] == self.gid and int(o["deny"]) >> bit & 1 for o in c.get("permission_overwrites", []))

    def _locked(self, c):
        return self._bit(c, 11)

    def _hidden(self, c):
        return self._bit(c, 10)

    # ------------------------------------------------------------ обращения, баги, идеи

    def _staff(self, uid: str) -> bool:
        if uid in (self.me["id"], self.guild["owner_id"]):
            return True

        def load():
            try:
                return self.api.get(f"/guilds/{self.gid}/members/{uid}")["roles"]
            except da.ApiError:
                return []
        mine = store.read(self.gid).get("roles", {})
        return bool({mine.get(k) for k in ("dev", "admin", "headmod", "mod", "helper")} & set(self.fresh("m" + uid, 300, load)))

    def _threads(self, kind: str, closed: bool) -> list:
        k = self.keys()
        parents = {k[x]: x[-2:] for x in (f"{kind}.en", f"{kind}.ru") if k.get(x)}
        if closed:
            rows = []
            for p in parents:
                how = "private" if kind in ("help", "team") else "public"
                rows += self.api.get(f"/channels/{p}/threads/archived/{how}?limit=50")["threads"]
        else:
            rows = self.fresh("active", 8, lambda: self.api.get(f"/guilds/{self.gid}/threads/active"))["threads"]
        return [dict(t, lang=parents[t["parent_id"]]) for t in rows if t.get("parent_id") in parents]

    def _form(self, m: dict) -> bool:
        return m["author"]["id"] == self.me["id"] and bool(m.get("embeds")) and (m.get("content") or "").startswith("<@")

    def _asker(self, t: dict) -> str | None:
        """Кто написал: ветку с анкетой открывает бот, а человек назван в первом сообщении."""
        if t.get("owner_id") != self.me["id"]:
            return t.get("owner_id")
        def load():
            first = next((m for m in self.api.get(f"/channels/{t['id']}/messages?after={t['id']}&limit=10") if self._form(m)), None)
            return first and re.match(r"<@!?(\d+)>", first["content"])[1] or ""
        return self.fresh("ask" + t["id"], 86400, load) or None

    def _last(self, t: dict) -> dict:
        """Последнее слово в теме: кто и что. Помнит ответ, пока в теме не появилось новое."""
        mark = t.get("last_message_id") or t["id"]
        if self.lastmsg.get(t["id"], (None,))[0] != mark:
            rows = [m for m in self.api.get(f"/channels/{t['id']}/messages?limit=10") if m.get("type", 0) in (0, 19)]
            m = rows[0] if rows else None
            # Анкету публикует бот, но слова в ней игрока: пока никто не ответил, обращение ждёт.
            form = next((x for x in reversed(rows) if self._form(x)), None)
            if form and all(x["author"]["id"] == self.me["id"] and (x is form or not x.get("content") or x["content"].startswith(FILES)) for x in rows):
                text = re.sub(r"\*\*.+?\*\*\n", "", form["embeds"][0].get("description") or "").replace("\n\n", " · ")
                self.lastmsg[t["id"]] = (mark, {"author": t["name"].rpartition(" · ")[2], "text": text[:200], "files": 0, "staff": False})
                return self.lastmsg[t["id"]][1]
            self.lastmsg[t["id"]] = (mark, m and {"author": name_of(m["author"]), "text": m.get("content", "")[:200],
                                                  "files": len(m.get("attachments") or []), "staff": self._staff(m["author"]["id"])})
        return self.lastmsg[t["id"]][1] or {}

    def do_threads(self, a):
        self.need()
        kind = a.get("kind") if a.get("kind") in ("help", "team", "bugs", "ideas") else "help"
        rows = self._threads(kind, bool(a.get("closed")))
        tags = {t["id"]: t for c in self.channels() for t in c.get("available_tags") or []}
        rows.sort(key=lambda t: -int(t.get("last_message_id") or t["id"]))
        out = []
        self.api.warm([f"/channels/{t['id']}/messages?limit=10" for t in rows[:60]
                       if self.lastmsg.get(t["id"], (None,))[0] != (t.get("last_message_id") or t["id"])])
        for t in rows[:60]:
            last = self._last(t)
            out.append({"id": t["id"], "name": t["name"], "lang": t["lang"], "last": last, "count": t.get("message_count", 0),
                        "at": ps.created(t.get("last_message_id") or t["id"]).isoformat(), "owner": self._asker(t) if kind in ("help", "team") else t.get("owner_id"),
                        "want": next((k for i, k in WANT.items() if t["name"].startswith(i)), None) if kind == "team" else None,
                        "waiting": bool(last) and not last["staff"] and not a.get("closed"),
                        "tags": [tags[i]["name"] for i in t.get("applied_tags", []) if i in tags]})
        out.sort(key=lambda t: not t["waiting"])
        return {"threads": out, "total": len(rows)}

    def _message(self, m: dict) -> dict:
        u = m["author"]
        ref = m.get("referenced_message") or {}
        if is_card(m):   # постоянные тексты каналов: показываем как пост
            c = uncard(m)
            m = dict(m, embeds=[{"title": c["title"], "description": c["text"], "color": c["color"], "image": c["image"] and {"url": c["image"]}}],
                     components=c["rows"])
        if m.get("poll"):
            votes = {x["id"]: x["count"] for x in (m["poll"].get("results") or {}).get("answer_counts", [])}
            m = dict(m, embeds=[{"title": "📊 " + m["poll"]["question"].get("text", ""), "description": "\n".join(
                f"{(x['poll_media'].get('emoji') or {}).get('name') or '•'} {x['poll_media'].get('text', '')}"
                + (f": {votes[x['answer_id']]}" if x.get("answer_id") in votes else "") for x in m["poll"]["answers"])}])
        return {"id": m["id"], "type": m.get("type", 0), "at": ps.created(m["id"]).isoformat(), "text": m.get("content", ""),
                "author": {"id": u["id"], "name": name_of(u), "avatar": u.get("avatar"), "bot": bool(u.get("bot")),
                           "me": u["id"] == self.me["id"]}, "pinned": bool(m.get("pinned")), "edited": bool(m.get("edited_timestamp")),
                "files": [{k: f.get(k) for k in ("url", "filename", "content_type", "width", "height")}
                          for f in m.get("attachments") or []],
                "embeds": [{"title": e.get("title"), "text": e.get("description"), "color": e.get("color"), "url": e.get("url"),
                            "image": (e.get("image") or e.get("thumbnail") or {}).get("url"), "footer": (e.get("footer") or {}).get("text")}
                           for e in m.get("embeds") or []],
                "buttons": [{"label": b.get("label"), "url": b.get("url")} for r in m.get("components") or []
                            for b in r.get("components") or []],
                "reply": ref and {"name": name_of(ref["author"]), "text": ref.get("content", "")[:120]} or None,
                "reactions": [{"emoji": r["emoji"]["name"], "count": r["count"], "me": r.get("me")} for r in m.get("reactions") or []],
                "mentions": {u["id"]: name_of(u) for u in m.get("mentions") or []}}

    def do_messages(self, a):
        self.need()
        before = f"&before={sid(a['before'])}" if a.get("before") else ""
        rows = self.api.get(f"/channels/{sid(a.get('channel'))}/messages?limit=50{before}")
        return {"messages": [self._message(m) for m in reversed(rows)], "more": len(rows) == 50}

    def do_send(self, a):
        """Сообщение от имени бота."""
        self.need()
        text, raw = str(a.get("text", "")).strip(), self._image(a)
        if not text and not raw:
            raise Problem("Напиши текст.")
        if len(text) > 2000:
            raise Problem("Сообщение длиннее 2000 знаков, раздели его на два.")
        body = {"content": text, "allowed_mentions": {"parse": ["users"], "replied_user": True}}
        if a.get("reply"):
            body["message_reference"] = {"message_id": sid(a["reply"]), "fail_if_not_exists": False}
        if raw:
            kind = "png" if raw[:4] == b"\x89PNG" else "jpg"
            body.update(attachments=[{"id": "0", "filename": "image." + kind}],
                        _blobs=[("image." + kind, raw, "image/png" if kind == "png" else "image/jpeg")])
        m = self.api.post(f"/channels/{sid(a.get('channel'))}/messages", body)
        self.cache.pop("active", None)
        return {"id": m["id"]}

    def do_edit(self, a):
        """Поправить текст своего сообщения или поста, не трогая картинку и кнопки."""
        self.need()
        path = f"/channels/{sid(a.get('channel'))}/messages/{sid(a.get('id'))}"
        m = self.api.get(path)
        if m["author"]["id"] != self.me["id"]:
            raise Problem("Чужие сообщения Discord править не даёт, только свои.")
        if is_card(m):
            c, blobs = uncard(m), []
            if c["image"]:
                raw = da.download(c["image"])
                blobs = [("image.png", raw, "image/png") if raw[:4] == b"\x89PNG" else ("image.jpg", raw, "image/jpeg")]
            body = card(str(a.get("title", "")).strip()[:256], str(a.get("text", "")).strip(), c["color"], blobs and blobs[0][0] or None, c["rows"])
            if blobs:
                body.update(attachments=[{"id": "0", "filename": blobs[0][0]}], _blobs=blobs)
            self.api.patch(path, body)
        elif "title" in a:
            embeds = m.get("embeds") or []
            e = next((e for e in embeds if e.get("title")), None)
            if not e:
                raise Problem("В этом сообщении нет поста.")
            e.update(title=str(a["title"]).strip()[:256], description=str(a.get("text", "")).strip()[:4096])
            keep, blobs = [], []
            for x in embeds:
                y = {k: x[k] for k in ("title", "description", "color", "url") if x.get(k) is not None}
                if x.get("footer"):
                    y["footer"] = {"text": x["footer"]["text"]}
                if x.get("image"):   # картинку прикладываем заново, иначе пост может остаться без неё
                    raw = da.download(x["image"]["url"])
                    name, kind = ("image.png", "image/png") if raw[:4] == b"\x89PNG" else ("image.jpg", "image/jpeg")
                    blobs = [(name, raw, kind)]
                    y["image"] = {"url": "attachment://" + name}
                keep.append(y)
            body = {"embeds": keep}
            if blobs:
                body.update(attachments=[{"id": "0", "filename": blobs[0][0]}], _blobs=blobs)
            self.api.patch(path, body)
        else:
            self.api.patch(path, {"content": str(a.get("text", "")).strip()[:2000]})
        return {}

    def do_delete(self, a):
        self.need()
        self.api.call("DELETE", f"/channels/{sid(a.get('channel'))}/messages/{sid(a.get('id'))}", reason=REASON)
        return {}

    def do_pin(self, a):
        self.need()
        self.api.call("PUT" if a.get("on") else "DELETE", f"/channels/{sid(a.get('channel'))}/messages/pins/{sid(a.get('id'))}",
                      reason=REASON)
        return {}

    def do_react(self, a):
        self.need()
        e = urllib.parse.quote(str(a.get("emoji", ""))[:20])
        self.api.call("PUT" if a.get("on", True) else "DELETE",
                      f"/channels/{sid(a.get('channel'))}/messages/{sid(a.get('id'))}/reactions/{e}/@me")
        return {}

    def do_close(self, a):
        """Вопрос решён: тема уходит в закрытые. Открыть заново можно всегда."""
        self.need()
        done = bool(a.get("done"))
        self.api.patch(f"/channels/{sid(a.get('id'))}", {"archived": done, "locked": done}, REASON)
        self.cache.pop("active", None)
        return {}

    def do_decide(self, a):
        """Ответ на заявку в команду: принять с ролью или отказать. Пишет человеку в его ветку и закрывает её."""
        self.need()
        t = self.api.get(f"/channels/{sid(a.get('id'))}")
        k = self.keys()
        lang = next((x for x in ("ru", "en") if t.get("parent_id") == k.get(f"team.{x}")), None)
        uid = lang and self._asker(t)
        if not uid:
            raise Problem("Это не заявка в команду.")
        role = a.get("role")
        if role and role not in HELLO:
            raise Problem("Такой роли в команде нет.")
        if role:
            rid = store.read(self.gid).get("roles", {}).get(role)
            if not rid:
                raise Problem("На сервере нет этой роли.")
            door = store.read(self.gid).get("roles", {}).get(f"crew-{lang}")   # пускает в закрытую папку команды своего языка
            try:
                for r in [rid] + ([door] if door and role in ("mod", "helper") else []):
                    self.api.put(f"/guilds/{self.gid}/members/{uid}/roles/{r}", None, "Accepted to the team")
            except da.ApiError as e:
                if e.status == 404:
                    raise Problem("Этот человек уже ушёл с сервера.") from None
                raise
            self.cache.pop("m" + uid, None)
        own = str(a.get("text") or "").strip()[:1500]
        say = own or (HELLO[role] if role else NOT_NOW)[lang == "en"].replace("{crew}", f"<#{k.get('crew.' + lang)}>")
        self.api.post(f"/channels/{t['id']}/messages", {"content": f"<@{uid}> {say}", "allowed_mentions": {"users": [uid]}})
        self.api.patch(f"/channels/{t['id']}", {"archived": True, "locked": True}, REASON)
        self.cache.pop("active", None)
        return {}

    def do_tags(self, a):
        """Метки темы в багах и идеях."""
        self.need()
        t = self.api.get(f"/channels/{sid(a.get('id'))}")
        parent = next((c for c in self.channels() if c["id"] == t["parent_id"]), {})
        tags = parent.get("available_tags") or []
        if "set" in a:
            ids = [x["id"] for x in tags if x["name"] in a["set"]][:5]
            self.api.patch(f"/channels/{t['id']}", {"applied_tags": ids}, REASON)
            self.cache.pop("active", None)
            return {}
        return {"tags": [{"name": x["name"], "emoji": x.get("emoji_name"), "on": x["id"] in t.get("applied_tags", [])} for x in tags]}

    # ------------------------------------------------------------ обзор

    def do_overview(self, a):
        self.need()
        out, k = {}, self.keys()
        self.api.warm([f"/guilds/{self.gid}/threads/active", f"/guilds/{self.gid}/channels"]
                      + [f"/channels/{k[x]}/messages?limit=15" for x in ("chat.en", "chat.ru", "clips.en", "clips.ru") if k.get(x)]
                      + [f"/channels/{k[x]}/messages?limit={n}" for x, n in (("modlog", 50), ("bot-data", 100)) if k.get(x)])
        for kind in ("help", "team", "bugs", "ideas"):
            rows = self.do_threads({"kind": kind})["threads"]
            out[kind] = {"open": len(rows), "waiting": [t for t in rows if t["waiting"]][:6]}
        recent = []
        for key in ("chat.en", "chat.ru", "clips.en", "clips.ru"):
            if k.get(key):
                rows = self.fresh("r" + key, 20, lambda c=k[key]: self.api.get(f"/channels/{c}/messages?limit=15"))
                recent += [dict(self._message(m), channel=k[key]) for m in rows if not m["author"].get("bot")]
        recent.sort(key=lambda m: -int(m["id"]))
        out["recent"] = recent[:12]
        blocked = []
        if k.get("modlog"):
            since = ps.utcnow() - dt.timedelta(days=7)
            for m in self.fresh("modlog", 30, lambda: self.api.get(f"/channels/{k['modlog']}/messages?limit=50")):
                if ps.created(m["id"]) > since and m.get("type") == 24:
                    f = {x["name"]: x["value"] for e in m.get("embeds") or [] for x in e.get("fields") or []}
                    blocked.append({"at": ps.created(m["id"]).isoformat(), "name": name_of(m["author"]), "user": m["author"]["id"],
                                    "text": " ".join(e.get("description") or "" for e in m.get("embeds") or [])[:200],
                                    "rule": f.get("rule_name", "")})
        out["blocked"] = blocked[:10]
        q = self.do_queue({})["items"]
        out["queue"] = [x for x in q if not x["draft"]][:4]
        out["earned"] = len(store.read(self.gid).get("earned", []))
        c = next((c for c in store.read(self.gid).get("contests", []) if not c.get("done")), None)
        out["contest"] = c and {"name": c["name"], "end": c["end"], "prize": c["prize"]}
        return out

    # ------------------------------------------------------------ посты

    def _image(self, a) -> bytes | None:
        v = a.get("image")
        if not v:
            return None
        if re.fullmatch(r"ready:[\w-]+\.(jpg|png)", v):   # из готовых картинок игры
            with open(os.path.join(TEXTS, "images", v[6:]), "rb") as f:
                return f.read()
        raw = base64.b64decode(v.partition(",")[2])
        if raw[:4] != b"\x89PNG" and raw[:2] != b"\xff\xd8" or len(raw) > 8_000_000:
            raise Problem("Картинка должна быть png или jpg и не больше 8 МБ.")
        return raw

    def _item(self, a) -> dict:
        x = a.get("item") or {}
        text = lambda l: {k: str((x.get(l) or {}).get(k, "")) for k in ("title", "text")}   # noqa: E731
        return {"channel": x.get("channel"), "ping": x.get("ping", "no"), "play": bool(x.get("play")),
                "repeat": x.get("repeat") or None, "en": text("en"), "ru": text("ru"), "poll": x.get("poll") or None}

    def do_publish(self, a):
        self.need()
        item, raw = self._item(a), self._image(a)
        with self.shared():
            p = self.posts()
            if a.get("at"):
                at = dt.datetime.fromisoformat(a["at"])
                if at.tzinfo is None or at <= ps.utcnow():
                    raise Problem("Это время уже прошло, выбери другое.")
                schedule.add(p, p.state["channels"]["bot-data"], item, at, raw)
                return {"queued": True}
            if a.get("draft"):
                schedule.add(p, p.state["channels"]["bot-data"], dict(item, draft=True), dt.datetime(2100, 1, 1, tzinfo=dt.timezone.utc), raw)
                return {"draft": True}
            return {"urls": schedule.publish(p, item, raw).split()}

    def do_queue(self, a):
        self.need()
        cid = self.keys().get("bot-data")
        if not cid:
            return {"items": []}
        return {"items": [{"id": r["id"], "at": r["at"].isoformat(), "image": r["image"], "draft": bool(r["item"].get("draft")),
                           **{k: r["item"].get(k) for k in ("channel", "ping", "play", "repeat", "en", "ru", "poll")}}
                          for r in schedule.listing(self.api, cid, self.me["id"])]}

    def do_queue_image(self, a):
        """Картинка из очереди, чтобы пост можно было поправить."""
        r = next((r for r in schedule.listing(self.api, self.keys()["bot-data"], self.me["id"]) if r["id"] == sid(a.get("id"))), None)
        if not r or not r["image"]:
            return {"image": None}
        raw = da.download(r["image"])
        return {"image": f"data:image/{'png' if raw[:4] == bytes([137]) + b'PNG' else 'jpeg'};base64," + base64.b64encode(raw).decode()}

    def do_unqueue(self, a):
        self.need()
        if not schedule.take(self.api, self.keys()["bot-data"], sid(a.get("id"))):
            raise Problem("Этот пост уже вышел или удалён.")
        return {}

    def do_recent(self, a):
        """Посты бота в новостях, обновлениях и конкурсах."""
        self.need()
        k, out = self.keys(), []
        self.api.warm([f"/channels/{k[x]}/messages?limit=10" for x in (
            "news.en", "news.ru", "updates.en", "updates.ru", "contests.en", "contests.ru") if k.get(x)])
        for key in ("news.en", "news.ru", "updates.en", "updates.ru", "contests.en", "contests.ru"):
            if k.get(key):
                for m in self.api.get(f"/channels/{k[key]}/messages?limit=10"):
                    if m["author"]["id"] == self.me["id"] and m.get("type", 0) == 0 and (m.get("embeds") or m.get("content") or m.get("poll")):
                        out.append(dict(self._message(m), channel=k[key], key=key))
        out.sort(key=lambda m: -int(m["id"]))
        return {"posts": out[:30]}

    def do_templates(self, a):
        st = Settings()
        texts = Texts(st)
        state = store.read(self.gid) if self.gid else {}
        out, paths = [], [os.path.join(st.dir, top, f) for top in ("ready", "posts") if os.path.isdir(os.path.join(st.dir, top))
                          for f in sorted(os.listdir(os.path.join(st.dir, top)))]   # ready: объявления не из плана
        for path in paths:
            d = Doc(path)
            if "POLL" in d.sections:
                (q, body), two = d.sections["POLL"], lambda x: (x.split(" · ") * 2)[:2]
                lines = [x.strip() for x in body.splitlines() if x.strip()]
                hours = int(lines.pop(0).split(":")[1]) if lines[0].startswith("hours:") else 168
                out.append({"name": "Опрос: " + two(q)[0], "channel": "news", "image": None, "play": False,
                            "ru": {"title": two(q)[0], "text": ""}, "en": {"title": two(q)[1], "text": ""},
                            "poll": {"hours": hours, "answers": [dict(zip(("ru", "en"), two(x.partition(" ")[2])), emoji=x.partition(" ")[0])
                                                                  for x in lines]}})
                continue
            one = lambda l: dict(zip(("title", "text"), d.sections.get(l, ("", ""))))   # noqa: E731
            out.append({"name": texts.fill(d.sections["RU"][0], state, plain=True), "image": d.meta.get("image"), "play": d.meta.get("buttons") == "play",
                        "channel": d.meta.get("channel", "news"), "en": one("EN"), "ru": one("RU")})
        images = sorted(f for f in os.listdir(os.path.join(TEXTS, "images")) if re.fullmatch(r"[\w-]+\.(jpg|png)", f))
        return {"templates": out, "images": images}

    # ------------------------------------------------------------ план

    def do_plan(self, a):
        self.need()
        with self.shared():
            p = self.posts()
            if a.get("do") == "launch":
                if p.launch:
                    raise Problem("Первый пост уже вышел.")
                p.start()
            elif a.get("do") in ("pause", "resume"):
                p.state["paused"] = a["do"] == "pause"
                p.b.save()
            elif a.get("do") == "next":
                left = [d for d, _, done in p.plan()[1:] if not done]
                if not p.launch or not left:
                    raise Problem("Публиковать по плану пока нечего.")
                p.publish(left[0])
            rows = []
            for d, when, done in p.plan():
                sec = d.sections["POLL" if "POLL" in d.sections else "RU"]
                rows.append({"title": p.texts.fill(sec[0], p.state, plain=True), "done": done, "poll": "POLL" in d.sections,
                             "at": when.isoformat() if when else None, "day": d.meta.get("day")})
            return {"rows": rows, "launch": p.state.get("launch"), "paused": bool(p.state.get("paused"))}

    # ------------------------------------------------------------ клипы, конкурсы, роли за активность

    def do_clips(self, a):
        self.need()
        with self.shared():
            p = self.posts()
            days = a.get("days") if a.get("days") in (7, 30) else 7
            rows = []
            for r in clips.top(p, days=days):
                m = self.api.get(f"/channels/{r['channel']}/messages/{r['id']}")
                nick = nicks.find(p, r["user"], r["text"])
                rows.append(dict(self._message(m), votes=r["votes"], channel=r["channel"], nick=nick and nick["name"]))
            return {"clips": rows}

    def do_reward(self, a):
        self.need()
        prize = str(a.get("prize", "")).strip()
        if not 2 <= len(prize) <= 200:
            raise Problem("Напиши приз, например: VIP и 5000 монет.")
        with self.shared():
            p = self.posts()
            r = next((r for r in clips.top(p, days=30) if r["id"] == sid(a.get("id"))), None)
            if not r:
                raise Problem("Этот клип удалён или за него никто не голосовал.")
            url, given = clips.reward(p, r, prize, str(a.get("prize_en") or "").strip() or prize)
            return {"urls": url.split(), "roles": given}

    def do_contest(self, a):
        self.need()
        with self.shared():
            p, now = self.posts(), ps.utcnow()
            c, do = ct.running(p), a.get("do")
            if do == "start":
                docs = ct.templates(p)
                i, days, prize, en = int(a.get("n", 0)), int(a.get("days", 7)), str(a.get("prize", "")).strip(), str(a.get("prize_en", "")).strip()
                if not 0 <= i < len(docs) or not 1 <= days <= 30 or not 2 <= len(prize) <= 100 or len(en) > 100:
                    raise Problem("Проверь приз (до 100 знаков) и срок (от 1 до 30 дней).")
                end, extra = ct.prepare(p, docs[i], days, prize, en or prize, now)
                return {"urls": ct.start(p, docs[i], end, extra, now).split()}
            if do == "cancel" and c:
                c["done"] = True
                p.b.save()
                c = None
            if do == "finish" and c:
                rows, want = ct.tally(p, c), a.get("winners")
                if c["kind"] == "giveaway":
                    win = ct.draw(p, rows, max(1, min(10, int(want or 1))))
                else:
                    by = {r["thread"]: r for r in rows}
                    win = [by[str(x)] for x in (want or [])[:3] if str(x) in by]
                if not win:
                    raise Problem("Выбери победителя.")
                url, given = ct.finish(p, c, win)
                return {"urls": url.split(), "winners": [w["name"] for w in win], "role": given}
            out = {"templates": [{"name": p.texts.fill(d.sections["RU"][0], p.state, plain=True), "kind": d.meta.get("kind", "vote")}
                                 for d in ct.templates(p)], "running": None}
            if c:
                rows = ct.tally(p, c)
                out["running"] = {"name": c["name"], "prize": c["prize"], "end": c["end"], "kind": c["kind"],
                                  "over": now >= dt.datetime.fromisoformat(c["end"]),
                                  "rows": [{k: r[k] for k in ("name", "votes", "thread")} for r in rows[:20]], "count": len(rows)}
            return out

    def do_earned(self, a):
        self.need()
        with self.shared():
            p = self.posts()
            if a.get("do") == "give":
                levels.give(p, [int(x) for x in a.get("nums") or []] or None)
            elif a.get("do") == "none":
                p.state["earned"] = []
                p.b.save()
            rows = []
            for r in p.state.get("earned", []):
                u = self._user(r["user"])
                rows.append({"user": r["user"], "name": u["name"], "avatar": u["avatar"], "points": r["points"],
                             "role": p.b.live_roles.get(p.state["roles"].get(r["role"]), {}).get("name", "?")})
            return {"rows": rows}

    def do_prizes(self, a):
        """Кому что выдать в игре: сообщения бота из канала prizes."""
        self.need()
        cid = self.keys().get("prizes")
        rows = self.api.get(f"/channels/{cid}/messages?limit=50") if cid else []
        return {"rows": [dict(self._message(m), channel=cid, done=any(r["emoji"]["name"] == "✅" for r in m.get("reactions") or []))
                         for m in rows if m["author"]["id"] == self.me["id"] and m.get("content", "").find("🎁") >= 0]}

    # ------------------------------------------------------------ люди

    def _user(self, uid: str) -> dict:
        def load():
            try:
                u = self.api.get(f"/users/{uid}")
            except da.ApiError:
                u = {"id": uid, "username": "?"}
            return {"id": uid, "name": name_of(u), "avatar": u.get("avatar")}
        return self.fresh("u" + uid, 3600, load)

    def _member(self, m: dict) -> dict:
        u, until = m["user"], m.get("communication_disabled_until")
        return {"id": u["id"], "name": m.get("nick") or name_of(u), "login": u.get("username"), "avatar": u.get("avatar"), "bot": bool(u.get("bot")),
                "roles": m.get("roles", []), "joined": m.get("joined_at"), "created": ps.created(u["id"]).isoformat(),
                "muted": until if until and dt.datetime.fromisoformat(until) > ps.utcnow() else None,
                "owner": u["id"] == self.guild["owner_id"]}

    def do_people(self, a):
        self.need()
        q = str(a.get("q", "")).strip()[:100]
        if q:
            rows = self.api.get(f"/guilds/{self.gid}/members/search?limit=50&query={urllib.parse.quote(q)}")
            return {"people": self._named(rows), "list": True}
        try:
            rows = self.api.get(f"/guilds/{self.gid}/members?limit=200")
        except da.ApiError as e:
            if e.status in (403, 400):
                return {"people": [], "list": False}   # выключен Server Members Intent
            raise
        rows.sort(key=lambda m: m.get("joined_at") or "", reverse=True)
        return {"people": self._named(rows), "list": True}

    def _named(self, rows):
        """Люди вместе с ником в Roblox, если он известен."""
        known = store.read(self.gid).get("nicks", {})
        prints = self.api.fingerprints([m["user"]["id"] for m in rows]) if known else []
        return [dict(self._member(m), nick=known.get(k)) for m, k in zip(rows, prints or [None] * len(rows))]

    def do_nick(self, a):
        """Записать ник в Roblox за человека."""
        self.need()
        uid, nick = sid(a.get("id")), str(a.get("nick", "")).strip().lstrip("@")
        found = nicks.roblox_user(nick) if re.fullmatch(r"\w{3,20}", nick, re.A) else None
        if not found:
            raise Problem("В Roblox нет такого ника, проверь буквы.")
        with self.shared():
            p = self.posts()
            k = levels.key(p, uid)
            if nicks.holder(p, found) not in (None, k):
                raise Problem("Этот ник уже записан за другим игроком. Пусть хозяин аккаунта нажмёт «Указать ник» в Discord: бот проверит, чей он.")
            nicks.take(p, k, found)
            p.b.save()
        return self.do_person(a)

    def do_people_on(self, a):
        """Разрешить боту видеть список участников: этого просит сам человек кнопкой."""
        self.need()
        now = self.api.get("/applications/@me").get("flags", 0)
        if not now & (1 << 14 | 1 << 15):
            self.api.patch("/applications/@me", {"flags": now | 1 << 15})
        return {}

    def do_person(self, a):
        self.need()
        uid = sid(a.get("id"))
        try:
            m = self._member(self.api.get(f"/guilds/{self.gid}/members/{uid}"))
            n = store.read(self.gid).get("nicks", {}).get(self.api.fingerprint(uid))
            return {"person": dict(m, nick=n and n["name"], roblox=n and n["id"])}
        except da.ApiError as e:
            if e.status != 404:
                raise
            return {"person": dict(self._user(uid), gone=True)}

    def _touchable(self, uid: str):
        if uid == self.guild["owner_id"]:
            raise Problem("Это владелец сервера, с ним так нельзя.")
        if uid == self.me["id"]:
            raise Problem("Это сам бот.")

    def do_role(self, a):
        self.need()
        uid, rid = sid(a.get("id")), sid(a.get("role"))
        self.api.call("PUT" if a.get("on") else "DELETE", f"/guilds/{self.gid}/members/{uid}/roles/{rid}", reason=REASON)
        return self.do_person(a)

    def do_gift(self, a):
        """VIP или монеты в игре: бот запишет, кому что выдать, и приготовит команду, как только знает ник."""
        self.need()
        uid, prize, nick = sid(a.get("id")), str(a.get("prize", "")).strip(), str(a.get("nick", "")).strip().lstrip("@")
        if not 2 <= len(prize) <= 100:
            raise Problem("Напиши, что выдать, например: VIP и 5000 монет.")
        with self.shared():
            p = self.posts()
            if nick:
                found = nicks.roblox_user(nick) if re.fullmatch(r"\w{3,20}", nick, re.A) else None
                if not found:
                    raise Problem("В Roblox нет такого ника, проверь буквы.")
                if nicks.holder(p, found) not in (None, levels.key(p, uid)):
                    raise Problem("Этот ник уже записан за другим игроком. Пусть хозяин аккаунта нажмёт «Указать ник» в Discord: бот проверит, чей он.")
                nicks.take(p, levels.key(p, uid), found)
            known = nicks.owe(p, uid, prize, str(a.get("why") or "подарок")[:80])
            n = p.state.get("nicks", {}).get(levels.key(p, uid))
            return {"known": known, "nick": n and n["name"],
                    "command": nicks.command(n["name"], prize, "") if n else None}

    def do_punish(self, a):
        """Тайм-аут, снять тайм-аут, выгнать, заблокировать, разблокировать."""
        self.need()
        uid, do = sid(a.get("id")), a.get("do")
        why = REASONS.get(a.get("why"), "Rules")
        if do != "unban":
            self._touchable(uid)
        base = f"/guilds/{self.gid}"
        if do == "mute":
            minutes = int(a.get("minutes", 60))
            if not 1 <= minutes <= 40320:
                raise Problem("Тайм-аут бывает до 28 дней.")
            until = (ps.utcnow() + dt.timedelta(minutes=minutes)).isoformat()
            self.api.patch(f"{base}/members/{uid}", {"communication_disabled_until": until}, why)
        elif do == "unmute":
            self.api.patch(f"{base}/members/{uid}", {"communication_disabled_until": None}, REASON)
        elif do == "kick":
            self.api.call("DELETE", f"{base}/members/{uid}", reason=why)
        elif do == "ban":
            self.api.put(f"{base}/bans/{uid}", {"delete_message_seconds": 86400 if a.get("clean") else 0}, why)
        elif do == "unban":
            self.api.call("DELETE", f"{base}/bans/{uid}", {}, REASON)
        else:
            raise Problem("Не понимаю, что сделать.")
        self.cache.pop("m" + uid, None)
        return {}

    def do_bans(self, a):
        self.need()
        return {"bans": [{"id": b["user"]["id"], "name": name_of(b["user"]), "avatar": b["user"].get("avatar"), "reason": b.get("reason")}
                         for b in self.api.get(f"/guilds/{self.gid}/bans?limit=200")]}

    # ------------------------------------------------------------ каналы и роли

    def do_channel(self, a):
        self.need()
        do = a.get("do")
        if do == "create":
            name = str(a.get("name", "")).strip()[:100]
            if not name:
                raise Problem("Напиши название канала.")
            body = {"name": name, "type": {"text": 0, "voice": 2, "category": 4, "news": 5, "forum": 15}.get(a.get("type"), 0)}
            if a.get("parent") and body["type"] != 4:
                body["parent_id"] = sid(a["parent"])
            if a.get("hidden"):
                body["permission_overwrites"] = [{"id": self.gid, "type": 0, "allow": "0", "deny": str(1 << 10)}]
            c = self.api.post(f"/guilds/{self.gid}/channels", body, REASON)
            self.cache.pop("channels", None)
            return {"id": c["id"]}
        cid = sid(a.get("id"))
        c = next((c for c in self.channels(0) if c["id"] == cid), None)
        if not c:
            raise Problem("Такого канала уже нет.")
        if do == "delete":
            if cid == self.keys().get("bot-data"):
                raise Problem("В этом канале память бота, удалять его нельзя.")
            if str(a.get("confirm", "")).strip() != c["name"]:
                raise Problem("Название не совпало, канал не удалён.")
            self.api.call("DELETE", f"/channels/{cid}", reason=REASON)
        elif do == "edit":
            body = {}
            if a.get("name") and a["name"].strip() != c["name"]:
                body["name"] = a["name"].strip()[:100]
            if "topic" in a and c["type"] in (TEXT, NEWS, FORUM) and (a["topic"] or "") != (c.get("topic") or ""):
                body["topic"] = str(a["topic"])[:1024]
            if "slow" in a and c["type"] in (TEXT, FORUM):
                body["rate_limit_per_user"] = max(0, min(21600, int(a["slow"])))
            bits = [(11, a["locked"])] if "locked" in a and bool(a["locked"]) != self._locked(c) else []
            bits += [(10, a["hidden"])] if "hidden" in a and bool(a["hidden"]) != self._hidden(c) else []
            if bits:
                over = [dict(o) for o in c.get("permission_overwrites", [])]
                ev = next((o for o in over if o["id"] == self.gid), None)
                if not ev:
                    ev = {"id": self.gid, "type": 0, "allow": "0", "deny": "0"}
                    over.append(ev)
                for bit, on in bits:
                    ev["deny"] = str(int(ev["deny"]) | 1 << bit if on else int(ev["deny"]) & ~(1 << bit))
                    if on:
                        ev["allow"] = str(int(ev["allow"]) & ~(1 << bit))
                body["permission_overwrites"] = [{k: o[k] for k in ("id", "type", "allow", "deny")} for o in over]
            if body:
                self.api.patch(f"/channels/{cid}", body, REASON)
        else:
            raise Problem("Не понимаю, что сделать.")
        self.cache.pop("channels", None)
        return {}

    def do_role_edit(self, a):
        self.need()
        do = a.get("do")
        if do in ("create", "edit"):
            name = str(a.get("name", "")).strip()[:100]
            if not name:
                raise Problem("Напиши название роли.")
            color = int(str(a.get("color", "#000000")).lstrip("#") or "0", 16) & 0xFFFFFF
            body = {"name": name, "color": color, "hoist": bool(a.get("hoist")), "mentionable": bool(a.get("mentionable"))}
            if do == "create":
                self.api.post(f"/guilds/{self.gid}/roles", dict(body, permissions="0"), REASON)
            else:
                self.api.patch(f"/guilds/{self.gid}/roles/{sid(a.get('id'))}", body, REASON)
        elif do == "delete":
            r = next((r for r in self.roles(0) if r["id"] == sid(a.get("id"))), None)
            if not r or str(a.get("confirm", "")).strip() != r["name"]:
                raise Problem("Название не совпало, роль не удалена.")
            self.api.call("DELETE", f"/guilds/{self.gid}/roles/{r['id']}", reason=REASON)
        self.cache.pop("roles", None)
        return {}

    # ------------------------------------------------------------ команда и защита

    def _audit(self, days: float, pages: int = 6) -> tuple:
        """Записи журнала Discord за столько-то дней: он хранит их 45 дней."""
        since, rows, users, before = ps.utcnow() - dt.timedelta(days=days), [], {}, ""
        for _ in range(pages):
            r = self.api.get(f"/guilds/{self.gid}/audit-logs?limit=100{before}")
            got = r.get("audit_log_entries", [])
            users.update({u["id"]: u for u in r.get("users", [])})
            rows += [e for e in got if ps.created(e["id"]) > since]
            if len(got) < 100 or ps.created(got[-1]["id"]) <= since:
                break
            before = "&before=" + got[-1]["id"]
        return rows, users

    def _written(self, uid: str, days: float):
        """Сколько сообщений человек написал за это время. None: Discord ещё считает."""
        since = int((ps.utcnow() - dt.timedelta(days=days)).timestamp() * 1000 - 1420070400000) << 22
        try:
            r = self.api.get(f"/guilds/{self.gid}/messages/search?author_id={uid}&min_id={since}&limit=1")
        except da.ApiError:
            return None
        return r.get("total_results") if isinstance(r, dict) else None

    def do_team(self, a):
        """Что делала команда: наказания, удаления, роли. Кто, кого, когда и почему."""
        self.need()
        days = 30 if str(a.get("days")) == "30" else 7
        entries, users = self.fresh(f"audit{days}", 30, lambda: self._audit(days))
        mine, names = store.read(self.gid).get("roles", {}), {c["id"]: c["name"] for c in self.channels()}
        crew = {mine[k]: k for k in ("dev", "admin", "headmod", "mod", "helper") if mine.get(k)}
        sides = {mine[f"crew-{x}"]: x for x in ("ru", "en") if mine.get(f"crew-{x}")}
        rows = []
        for e in entries:
            act, opt, ch = e["action_type"], e.get("options") or {}, {c["key"]: c for c in e.get("changes") or []}
            do = {20: "kick", 22: "ban", 23: "unban", 72: "delete", 73: "delete", 74: "pin", 26: "move", 27: "out"}.get(act)
            extra = {}
            if act == 24:
                c = ch.get("communication_disabled_until")
                if c:
                    until = c.get("new_value")
                    do, extra = ("mute", {"until": until}) if until else ("unmute", {})
                elif "nick" in ch:
                    do = "nick"
                else:
                    do = "voice"
            elif act == 25:
                do = "role"
                extra = {"add": [r["name"] for r in (ch.get("$add") or {}).get("new_value") or []],
                         "drop": [r["name"] for r in (ch.get("$remove") or {}).get("new_value") or []]}
            elif act in (10, 11, 12, 13, 14, 15, 30, 31, 32, 1, 40, 41, 42, 50, 51, 52, 60, 61, 62, 140, 141, 142):
                do = "server"
                extra = {"action": act, "what": next((c.get("new_value") or c.get("old_value") for c in e.get("changes") or [] if c["key"] == "name"), "")}
            if not do or not e.get("user_id"):
                continue
            if do in ("role", "nick") and e["user_id"] == e.get("target_id"):   # сам себе выбрал язык или игру
                continue
            t = users.get(e.get("target_id"))
            rows.append({"id": e["id"], "at": ps.created(e["id"]).isoformat(), "who": e["user_id"], "do": do, "count": int(opt.get("count") or 1),
                         "target": e.get("target_id") if do != "server" else None, "name": name_of(t) if t else "", "reason": e.get("reason"),
                         "channel": names.get(opt.get("channel_id")), **extra})
        ids = {r["who"] for r in rows} | set(store.read(self.gid).get("crew", [])) | {self.guild["owner_id"]}
        try:
            ids |= {m["user"]["id"] for m in self.fresh("people", 60, lambda: self.api.get(f"/guilds/{self.gid}/members?limit=1000")) if crew.keys() & set(m["roles"])}
            full = True
        except da.ApiError:
            full = False   # список участников боту не открыт: видно тех, кто уже что-то делал, и принятых через сайт
        people = []
        for uid in ids:
            own = [r for r in rows if r["who"] == uid]
            try:
                m = self.fresh("mm" + uid, 120, lambda u=uid: self.api.get(f"/guilds/{self.gid}/members/{u}"))
            except da.ApiError:
                m = {"user": users.get(uid) or {"id": uid, "username": "?"}, "roles": [], "gone": True}
            bot, role = bool(m["user"].get("bot")), next((k for r, k in crew.items() if r in m["roles"]), None)
            if bot and uid != self.me["id"]:
                continue
            n = {k: sum(r["count"] for r in own if r["do"] == k) for k in ("ban", "kick", "mute", "delete", "role")}
            people.append({"id": uid, "name": name_of(m["user"]), "avatar": m["user"].get("avatar"), "rank": role, "langs": [x for r, x in sides.items() if r in m["roles"]], "me": uid == self.me["id"], "gone": bool(m.get("gone")),
                           "owner": uid == self.guild["owner_id"], **n, "bare": sum(1 for r in own if r["do"] in PUNISH and not r["reason"]),
                           "last": own[0]["at"] if own else None, "wrote": None if bot else self.fresh(f"wrote{days}{uid}", 300, lambda u=uid: self._written(u, days) or 0)})
        people.sort(key=lambda p: (p["me"], not p["owner"], -(p["ban"] + p["kick"] + p["mute"] + p["delete"])))
        return {"people": people, "rows": rows[:400], "full": full, "days": days}

    def do_crew_say(self, a):
        """Сообщение команде от бота: русской и английской администрации, каждой на своём языке."""
        self.need()
        k, roles, out = self.keys(), store.read(self.gid).get("roles", {}), 0
        texts = {x: str(a.get(x) or "").strip()[:1800] for x in ("ru", "en")}
        if not any(texts.values()):
            raise Problem("Напиши хотя бы один текст.")
        for lang, text in texts.items():
            cid, rid = k.get(f"crew.{lang}"), roles.get(f"crew-{lang}")
            if text and cid:
                call = bool(a.get("call") and rid)
                self.api.post(f"/channels/{cid}/messages", {"content": (f"<@&{rid}> " if call else "") + text,
                                                           "allowed_mentions": {"roles": [rid]} if call else {"parse": []}})
                out += 1
        return {"sent": out}

    # ------------------------------------------------------------ события Discord

    def do_events(self, a):
        """Общие игры: Discord показывает их наверху списка каналов и напоминает тем, кто нажал «Интересно»."""
        self.need()
        base, do = f"/guilds/{self.gid}/scheduled-events", a.get("do")
        if do == "delete":
            self.api.call("DELETE", f"{base}/{sid(a.get('id'))}", reason=REASON)
        elif do == "create":
            at = dt.datetime.fromisoformat(str(a.get("at")))
            if at.tzinfo is None or at <= ps.utcnow() + dt.timedelta(minutes=5):
                raise Problem("Выбери время хотя бы на несколько минут позже, чем сейчас.")
            raw, made, at = self._image(a), 0, at.astimezone(dt.timezone.utc)
            for lang in ("en", "ru"):
                d = a.get(lang) or {}
                name, cid = str(d.get("title") or "").strip()[:100], self.keys().get(f"lounge.{lang}")
                if not name or not cid:
                    continue
                body = {"name": name, "description": str(d.get("text") or "").strip()[:1000] or None, "privacy_level": 2, "entity_type": 2,
                        "channel_id": cid, "scheduled_start_time": at.isoformat()}
                if raw:
                    body["image"] = f"data:image/{'png' if raw[:1] == bytes([137]) else 'jpeg'};base64," + base64.b64encode(raw).decode()
                if a.get("weekly"):
                    body["recurrence_rule"] = {"start": at.isoformat(), "frequency": 2, "interval": 1, "by_weekday": [at.weekday()]}
                self.api.post(base, body, REASON)
                made += 1
            if not made:
                raise Problem("Напиши название события.")
        rows = self.api.get(base + "?with_user_count=true")
        rows.sort(key=lambda e: e["scheduled_start_time"])
        return {"rows": [{"id": e["id"], "name": e["name"], "text": e.get("description") or "", "at": e["scheduled_start_time"], "weekly": bool(e.get("recurrence_rule")),
                          "count": e.get("user_count", 0), "channel": e.get("channel_id"), "live": e.get("status") == 2} for e in rows]}

    def do_said(self, a):
        """Последние сообщения человека по всему серверу: понять, за что его наказали."""
        self.need()
        try:
            r = self.api.get(f"/guilds/{self.gid}/messages/search?author_id={sid(a.get('id'))}&limit=25&sort_by=timestamp&sort_order=desc")
        except da.ApiError as e:
            raise Problem("Discord не дал поискать сообщения. Попробуй через минуту. " + da.explain(e)) from None
        if "messages" not in r:
            raise Problem("Discord ещё готовит поиск. Попробуй через минуту.")
        names = {c["id"]: c["name"] for c in self.channels()} | {t["id"]: t["name"] for t in (r.get("threads") or [])
                                                                 + self.fresh("active", 8, lambda: self.api.get(f"/guilds/{self.gid}/threads/active"))["threads"]}
        return {"total": r.get("total_results", 0), "rows": [{"at": ps.created(m["id"]).isoformat(), "text": m.get("content", "")[:500], "files": len(m.get("attachments") or []),
                "channel": names.get(m["channel_id"], "")} for g in r["messages"] for m in g[:1]]}

    def do_shield(self, a):
        """Защита сервера: что включено, кто недавно зашёл и что остановил фильтр."""
        self.need()
        g = self.api.get(f"/guilds/{self.gid}")
        rules = self.fresh("rules", 60, lambda: self.api.get(f"/guilds/{self.gid}/auto-moderation/rules"))
        now, inc = ps.utcnow(), g.get("incidents_data") or {}

        def on(k):
            v = inc.get(k)
            return v if v and dt.datetime.fromisoformat(v.replace("Z", "+00:00")) > now else None
        joins = []
        if g.get("system_channel_id"):
            for m in self.fresh("joins", 20, lambda: self.api.get(f"/channels/{g['system_channel_id']}/messages?limit=100")):
                if m.get("type") == 7:
                    at, born = ps.created(m["id"]), ps.created(m["author"]["id"])
                    joins.append({"id": m["author"]["id"], "name": name_of(m["author"]), "at": at.isoformat(), "days": (at - born).days})
        mine = store.read(self.gid).get("roles", {})
        strong = [r["name"] for r in self.roles(0) if int(r["permissions"]) & DANGER and not r.get("managed") and r["id"] != self.gid
                  and r["id"] not in (mine.get("dev"),)]
        return {"level": g.get("verification_level", 0), "mfa": bool(g.get("mfa_level")), "pictures": g.get("explicit_content_filter") == 2,
                "rules": [r["name"] for r in rules if r.get("enabled")], "closed": on("invites_disabled_until"), "dms": on("dms_disabled_until"),
                "joins": joins[:40], "strong": strong, "blocked": self.do_overview({})["blocked"]}

    def do_gate(self, a):
        """Закрыть вход новым людям и личные сообщения между участниками на время, или открыть обратно."""
        self.need()
        hours = float(a.get("hours") or 0)
        if not 0 <= hours <= 24:
            raise Problem("Закрыть можно не больше чем на сутки.")
        until = (ps.utcnow() + dt.timedelta(hours=hours)).isoformat() if hours else None
        self.api.put(f"/guilds/{self.gid}/incident-actions", {"invites_disabled_until": until, "dms_disabled_until": until})
        return {"until": until}

    def do_log(self, a):
        """Журнал: кто и что менял на сервере."""
        self.need()
        r = self.api.get(f"/guilds/{self.gid}/audit-logs?limit=50")
        users = {u["id"]: name_of(u) for u in r.get("users", [])}
        return {"rows": [{"at": ps.created(e["id"]).isoformat(), "who": users.get(e.get("user_id"), "?"), "action": e["action_type"],
                          "target": users.get(e.get("target_id")) or next((c.get("new_value") or c.get("old_value") for c in e.get("changes") or []
                                                                          if c["key"] == "name"), ""),
                          "reason": e.get("reason")} for e in r.get("audit_log_entries", [])]}


# ---------------------------------------------------------------- проверочный сервер на своём компьютере

def serve(panel: Panel, port: int = 0):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer   # сайту не нужно, а грузится долго
    key = secrets.token_urlsafe(24)

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def out(self, code, body: bytes, kind="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                             "img-src 'self' data: blob: https://cdn.discordapp.com https://media.discordapp.net "
                             "https://images-ext-1.discordapp.net https://images-ext-2.discordapp.net; "
                             "media-src https://cdn.discordapp.com https://media.discordapp.net; "
                             "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def local(self):
            """Чужой сайт в браузере не сможет прикинуться этой программой."""
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def do_GET(self):
            if not self.local():
                return self.out(403, b"{}")
            path = urllib.parse.urlsplit(self.path).path
            f = "index.html" if path == "/" else path[1:]
            folder = UI
            if f.startswith("images/"):
                folder, f = os.path.join(TEXTS, "images"), f[7:]
            if not re.fullmatch(r"[\w-]+\.(html|js|css|png|ico|jpg)", f) or not os.path.exists(os.path.join(folder, f)):
                return self.out(404, b"{}")
            with open(os.path.join(folder, f), "rb") as x:
                self.out(200, x.read(), TYPES[os.path.splitext(f)[1]])

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            if size > 20_000_000:
                self.close_connection = True
                return self.out(413, b"{}")
            raw = self.rfile.read(size)
            origin = self.headers.get("Origin")
            if not self.local() or not secrets.compare_digest(self.headers.get("X-Key") or "", key) \
                    or origin and origin != f"http://127.0.0.1:{self.server.server_port}":
                return self.out(403, json.dumps({"error": "Открой программу заново с ярлыка."}).encode())
            name = self.path[5:] if self.path.startswith("/api/") else ""
            if name == "ping":
                return self.out(200, json.dumps({"root": ROOT}).encode())
            fn = getattr(panel, "do_" + name, None) if re.fullmatch(r"[a-z_]+", name) else None
            if not fn:
                return self.out(404, b"{}")
            try:
                r, code = fn(json.loads(raw or b"{}")), 200
            except (Problem, TextError, da.ApiError, da.Unclear) as e:
                r, code = {"error": hint(e)}, 400
            except store.Busy:
                r, code = {"error": "Бот сейчас занят другим делом. Попробуй через полминуты."}, 409
            except store.Missing:
                r, code = {"error": "Не вижу память бота на сервере. Напиши Claude, он её восстановит."}, 409
            except Exception:
                store.log(traceback.format_exc())
                r, code = {"error": "В программе сбой, подробности записаны в app/state/log.txt."}, 500
            self.out(code, json.dumps(r, ensure_ascii=False).encode())

    try:
        srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    except OSError:
        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    return srv, key


def hint(e: Exception) -> str:
    if isinstance(e, da.ApiError):
        if e.status == 404:
            return "Этого уже нет на сервере: кто-то удалил раньше."
        if e.code == 50013 or e.status == 403:
            return "Discord не разрешил. Чаще всего роль бота стоит ниже роли этого человека: подними её в настройках сервера."
    return da.explain(e)


def main() -> int:
    panel = Panel()
    srv, key = serve(panel, 47821)
    print(f"http://127.0.0.1:{srv.server_port}/#k={key}")
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
