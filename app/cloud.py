"""Запуск в GitHub Actions: выполняет задачи из папки tasks, команды из Discord и посты по плану.

Токен берётся из секрета DISCORD_TOKEN. Память лежит в отдельной ветке state, туда же пишется отчёт о каждой задаче."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import traceback

import discord_api as da
import posts as ps
import store
from builder import CATEGORY, CHANNELS, FORUM, ROLES, TAGS, VOICE, Builder
from commands import Commands
from memory import Shared
from content import ROOT, Settings, TextError, fingerprint

TASKS = os.path.join(ROOT, "tasks")
CERT = os.path.join(ROOT, "app", "report-cert.pem")


def report(name: str, data: dict):
    """Репозиторий открытый, поэтому status пишется как есть, а подробный отчёт о задаче шифруется."""
    folder = os.path.join(store.DIR, "reports")
    os.makedirs(folder, exist_ok=True)
    data = dict(data, at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
    text = json.dumps(data, ensure_ascii=False, indent=1)
    if name == "status":
        with open(os.path.join(folder, "status.json"), "w", encoding="utf-8") as f:
            f.write(text)
    else:
        r = subprocess.run(["openssl", "cms", "-encrypt", "-binary", "-aes256", "-outform", "PEM", CERT],
                           input=text.encode(), capture_output=True)
        with open(os.path.join(folder, name + ".pem"), "wb") as f:
            f.write(r.stdout if r.returncode == 0 else b"report was not encrypted and not saved\n")
    print(f"{name}: {data.get('status', data.get('error', 'ok'))}")


def pending() -> list:
    done = set(store.read("tasks_done").get("ids", []))
    files = sorted(f for f in (os.listdir(TASKS) if os.path.isdir(TASKS) else []) if f.endswith(".json"))
    return [f[:-5] for f in files if f[:-5] not in done]


def mark(name: str):
    ids = store.read("tasks_done").get("ids", [])
    store.write("tasks_done", {"ids": ids + [name]})


class Runner:
    def __init__(self, api, gid):
        self.api, self.gid = api, gid

    def builder(self, **k) -> Builder:
        b = Builder(self.api, self.gid, Settings(), say=self.lines.append, **k)
        b.check_texts()
        self.admin = b.load()
        return b

    def run(self, task: dict) -> dict:
        """Шаги по порядку. Первая ошибка останавливает задачу: что уже сделано, видно в отчёте."""
        self.lines, self.saved, results = [], {}, []
        for step in task["steps"]:
            try:
                results.append({"do": step["do"], "ok": True, "result": getattr(self, "do_" + step["do"])(step)})
            except (da.ApiError, da.Unclear, TextError, KeyError, AttributeError) as e:
                text = da.explain(e) if isinstance(e, (da.ApiError, da.Unclear, TextError)) else f"{type(e).__name__}: {e}"
                results.append({"do": step.get("do"), "ok": False, "error": text})
                break
        ok = all(r["ok"] for r in results) and len(results) == len(task["steps"])
        return {"status": "ok" if ok else "error", "steps": results, "log": self.lines}

    def do_setup(self, s):
        b = self.builder(restore=bool(s.get("restore")), new_icon=bool(s.get("new_icon")))
        if not self.admin:
            raise TextError("Боту не хватает права «Администратор».")
        ok = b.run()
        return {"verified": ok, "notes": b.notes, "invite": b.state.get("invite"), "server": b.guild["name"]}

    def do_adopt(self, s):
        """Сервер уже настроен другим запуском: запомнить готовое по id, ничего не создавая и не меняя."""
        b = self.builder()
        bad = [k for k, i in s["channels"].items() if i not in b.live] + [k for k, i in s.get("roles", {}).items() if i not in b.live_roles]
        if bad:
            raise TextError("Нет на сервере: " + ", ".join(bad))
        for k in s.get("forget", []):
            b.state["channels"].pop(k, None)
        for new, old in s.get("messages", {}).items():   # новый ключ сообщения: старый
            if old in b.state["messages"]:
                b.state["messages"][new] = b.state["messages"].pop(old)
        b.state["channels"].update(s["channels"])
        b.state["roles"].update(s.get("roles", {}))
        rules = {r["name"]: r["id"] for r in self.api.get(f"/guilds/{self.gid}/auto-moderation/rules")}
        for key, spec in b.automod_specs():
            if spec["name"] in rules:
                b.state["automod"][key] = {"id": rules[spec["name"]], "hash": fingerprint(spec)}
        b.state["once"].update(safety=True, owner=True, onboarding=2)
        look = b.state.setdefault("look", {})
        for name, live in (("icon.png", b.guild.get("icon")), ("bot.png", b.me.get("avatar")), ("bot-banner.jpg", b.me.get("banner"))):
            if live:
                with open(os.path.join(ROOT, "look", name), "rb") as f:
                    look[name] = {"file": hashlib.sha256(f.read()).hexdigest()[:20], "live": live}
        own = [i for i in self.api.get(f"/guilds/{self.gid}/invites")
               if i.get("inviter", {}).get("id") == b.me["id"] and not i.get("max_age")]
        if own:
            b.state["invite"] = own[0]["code"]
        b.save()
        return {"channels": len(b.state["channels"]), "roles": len(b.state["roles"]), "invite": b.state.get("invite")}

    def do_intent(self, s):
        """Разрешить боту читать текст сообщений (Message Content Intent), нужно для ников и сводок жалоб."""
        now = self.api.get("/applications/@me").get("flags", 0)
        if not now & (1 << 18 | 1 << 19):
            now = self.api.patch("/applications/@me", {"flags": now | 1 << 19}).get("flags", 0)
        st = store.read(self.gid)
        st.pop("intent_told", None)
        store.write(self.gid, st)
        return {"message_content": bool(now & (1 << 18 | 1 << 19))}

    def do_probe(self, s):
        """Примет ли Discord запросы панели прямо из браузера: смотрит только заголовки ответа."""
        import urllib.error
        import urllib.request
        out = {}
        st = self.builder().state
        bd = st["channels"]["bot-data"]
        m = next(m for m in self.api.get(f"/channels/{bd}/messages?limit=20") if m["content"].startswith("STATE"))
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
        for name, method, url, extra in (
                ("get", "GET", f"{da.API}/guilds/{self.gid}", {"Authorization": "Bot " + self.api._token}),
                ("preflight", "OPTIONS", f"{da.API}/guilds/{self.gid}", {
                    "Access-Control-Request-Method": "PATCH",
                    "Access-Control-Request-Headers": "authorization,content-type,x-audit-log-reason"}),
                ("cdn", "GET", m["attachments"][0]["url"], {})):
            req = urllib.request.Request(url, method=method, headers=dict(extra, **{"User-Agent": ua, "Origin": s["origin"]}))
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    out[name] = {"status": r.status, **{k: v for k, v in r.headers.items() if k.lower().startswith("access-control")}}
            except urllib.error.HTTPError as e:
                out[name] = {"status": e.code, "body": e.read()[:300].decode("utf-8", "replace"),
                             **{k: v for k, v in e.headers.items() if k.lower().startswith("access-control")}}
        return out

    def do_arrange(self, s):
        """Привести принятые каналы к папкам: название, папка, описание, права, метки и порядок. Ничего не удаляет.
        keep_names: каналы, которые человек назвал сам."""
        b = self.builder()
        ids, order, done = b.state["channels"], [], []
        for key, name, typ, parent, access, _ in CHANNELS:
            c = b.live.get(ids.get(key))
            if not c:
                continue
            order.append(c["id"])
            lang = key.partition(".")[2]
            body = {} if key in s.get("keep_names", []) or c["name"] == name else {"name": name}
            if parent and c.get("parent_id") != ids.get(parent):
                body["parent_id"] = ids[parent]
            if key not in ("cat-staff", "staff", "crew", "prizes", "modlog", "bot-data"):
                want = b.overwrites(access)
                have = {(o["id"], o["type"], str(o["allow"]), str(o["deny"])) for o in c.get("permission_overwrites", [])}
                if {(o["id"], o["type"], o["allow"], o["deny"]) for o in want} != have:
                    body["permission_overwrites"] = want
                topic = b.texts.fill(b.topics.get(key, ""), b.state, lang=lang or b.st.langs[0])
                if typ not in (CATEGORY, VOICE) and topic and (c.get("topic") or "") != topic:
                    body["topic"] = topic
            if key in TAGS and c["type"] == FORUM:
                old = c.get("available_tags", [])
                if [t["name"] for t in old] != [t[0] for t in TAGS[key]]:
                    body["available_tags"] = [dict({"name": n, "emoji_name": e, "moderated": m},
                                                   **({"id": old[i]["id"]} if i < len(old) else {}))
                                              for i, (n, e, m) in enumerate(TAGS[key])]
            if body:
                self.api.patch(f"/channels/{c['id']}", body, "Language folders")
                done.append(f"{c['name']}: {', '.join(body)}")
        rest = sorted((c for c in b.live.values() if c["id"] not in order), key=lambda c: (c.get("position", 0), int(c["id"])))
        self.api.patch(f"/guilds/{self.gid}/channels", [{"id": i, "position": n} for n, i in
                                                         enumerate(order + [c["id"] for c in rest])], "Language folders")
        for key, name, *_ in ROLES:
            r = b.live_roles.get(b.state["roles"].get(key))
            if r and r["name"] != name and (" · " in r["name"] or re.match("[\U0001F1E6-\U0001F1FF]", r["name"])):   # только наши старые названия
                self.api.patch(f"/guilds/{self.gid}/roles/{r['id']}", {"name": name}, "Language folders")
                done.append(f"{r['name']} → {name}")
        return done

    def do_texts(self, s):
        """Обновить только сообщения бота в каналах, остального не касаться."""
        b = self.builder()
        b.messages()
        return "ok"

    def do_look(self, s):
        """Оформление: картинки, ровные названия каналов, смайлики, стикеры и карточки с текстами."""
        b = self.builder()
        b.look()
        b.names()
        b.pack()
        b.messages()
        return {"notes": b.notes}

    def do_team(self, s):
        """Роли команды, набор, комнаты и защита: создаёт недостающее, обновляет права, тексты и фильтры."""
        b = self.builder()
        b.roles()
        for c in CHANNELS:
            b.channel(c[0])
        b.team()
        b.messages()
        b.automod()
        return {"notes": b.notes, "verified": b.verify()}

    def do_buttons(self, s):
        """Сказать Discord, куда присылать нажатия кнопок. Discord сразу проверяет адрес и отказывает, если там молчат."""
        r = self.api.patch("/applications/@me", {"interactions_endpoint_url": s["url"]})
        return {"url": r.get("interactions_endpoint_url")}

    def do_command(self, s):
        """Та же команда, что и в Discord: обнова, новость, конкурс и остальные."""
        b = self.builder()
        msg = {"id": "0", "author": {"id": b.guild["owner_id"]}, "content": s["text"], "mentions": [{"id": b.me["id"]}]}
        return Commands(ps.Posts(b)).execute(msg, ps.utcnow())

    def do_overview(self, s):
        b = self.builder()
        chans = sorted(b.live.values(), key=lambda c: (c.get("position", 0), c["id"]))
        return {"server": b.guild["name"], "admin": self.admin, "features": b.guild["features"],
                "launch": b.state.get("launch"),
                "channels": [{k: c.get(k) for k in ("id", "name", "type", "parent_id")} for c in chans],
                "roles": [{k: r.get(k) for k in ("id", "name", "managed")} for r in b.live_roles.values()]}

    def do_feedback(self, s):
        """Что писали игроки: обращения, баги, идеи, срабатывания автомодерации и, если попросить, каналы из extra."""
        b = self.builder()
        since = ps.utcnow() - dt.timedelta(days=float(s.get("days", 7)))

        def short(m):
            out = {"id": m["id"], "at": ps.created(m["id"]).isoformat(timespec="minutes"), "user": m["author"]["id"],
                   "name": m["author"].get("username"), "text": m.get("content", "")}
            files = [a.get("filename") for a in m.get("attachments") or []]
            cards = [" ".join([e.get("description") or ""] + [f"{f['name']}: {f['value']}" for f in e.get("fields") or []]).strip()
                     for e in m.get("embeds") or []]
            likes = sum(r.get("count", 0) for r in m.get("reactions") or [] if r["emoji"]["name"] == "👍")
            return dict(out, **{k: v for k, v in (("files", files), ("cards", cards), ("likes", likes)) if v})
        out = {}
        for kind, threads in ps.Posts(b)._threads().items():
            fresh = [t for t in threads if ps.created(t.get("last_message_id") or t["id"]) >= since]
            fresh.sort(key=lambda t: -int(t.get("last_message_id") or t["id"]))
            out[kind] = [{"id": t["id"], "title": t["name"], "messages": [
                short(m) for m in reversed(self.api.get(f"/channels/{t['id']}/messages?limit=50"))]} for t in fresh[:40]]
        extra = [f"{k}.{x}" for k in s.get("extra", []) if k in ("chat", "lfg", "clips", "art") for x in b.st.langs]
        for key in ["modlog"] + extra:
            cid = b.state["channels"].get(key)
            if cid in b.live:
                rows = [m for m in self.api.get(f"/channels/{cid}/messages?limit=100") if ps.created(m["id"]) >= since]
                out[key] = [short(m) for m in reversed(rows) if m["author"]["id"] != b.me["id"]]
        said = [m for k in ("help", "bugs", "ideas") for t in out[k] for m in t["messages"] if m["user"] != b.me["id"]]
        out["text_hidden"] = bool(said) and not any(m["text"] for m in said)   # выключен Message Content Intent
        return out

    def do_api(self, s):
        """Любой запрос к официальному API бота внутри этого сервера. {guild}, {#ключ}, {@ключ}, {имя сохранённого шага}."""
        state = store.read(self.gid)

        def fill(v):
            if isinstance(v, str):
                v = v.replace("{guild}", self.gid)
                v = re.sub(r"\{#([\w.-]+)\}", lambda m: state["channels"][m[1]], v)
                v = re.sub(r"\{@([\w-]+)\}", lambda m: state["roles"][m[1]], v)
                f = re.fullmatch(r"\{file:((?:look|texts/images)/[\w.-]+\.(png|jpe?g))\}", v)
                if f:   # картинка для иконки, эмодзи и других полей, где Discord ждёт её прямо в запросе
                    with open(os.path.join(ROOT, f[1]), "rb") as img:
                        return f"data:image/{'png' if f[2] == 'png' else 'jpeg'};base64," + base64.b64encode(img.read()).decode()
                return re.sub(r"\{\$(\w+)\}", lambda m: self.saved[m[1]], v)
            if isinstance(v, dict):
                return {k: fill(x) for k, x in v.items()}
            return [fill(x) for x in v] if isinstance(v, list) else v
        method, path = s["method"].upper(), fill(s["path"])
        if not path.startswith("/") or ".." in path:
            raise TextError("Неверный адрес запроса")
        if method == "DELETE" and s.get("confirmed") is not True:
            raise TextError("Удаление без подтверждения человека не выполняю")
        body = fill(s.get("body"))
        if method == "POST" and path.endswith("/messages"):
            body.setdefault("allowed_mentions", {"parse": []})
        if s.get("image"):   # файл из texts/images: первая картинка сообщения
            name = os.path.basename(s["image"])
            body["_files"] = [os.path.join(ROOT, "texts", "images", name)]
            body["attachments"] = [{"id": "0", "filename": name}]
            body.setdefault("embeds", [{}])[0]["image"] = {"url": "attachment://" + name}
        r = self.api.call(method, path, body, None if method == "GET" else "Task from the owner")
        if s.get("save") and isinstance(r, dict):
            self.saved[s["save"]] = r["id"]
        text = json.dumps(r, ensure_ascii=False)
        return r if len(text) < 20000 else text[:20000]


def main() -> int:
    token = da.clean_token(os.environ.get("DISCORD_TOKEN", ""))
    if not token:
        report("status", {"status": "нет токена", "need": "секрет DISCORD_TOKEN"})
        return 0
    if not da.looks_like_token(token):
        report("status", {"status": "токен не похож на токен бота"})
        return 0
    api = da.Api(token)
    try:
        me = api.get("/users/@me")
        if not me.get("bot"):
            report("status", {"status": "это токен обычного аккаунта, нужен токен бота"})
            return 0
        guilds = api.get("/users/@me/guilds")
    except (da.ApiError, da.Unclear) as e:
        report("status", {"status": "ошибка", "error": da.explain(e)})
        return 0
    app = api.get("/oauth2/applications/@me")["id"]
    known = store.read("current").get("guild")
    gid = known if any(g["id"] == known for g in guilds) else guilds[0]["id"] if len(guilds) == 1 else None
    base = {"bot": me["username"], "app": app, "servers": len(guilds)}
    if not gid:
        report("status", dict(base, status="бот ещё не на сервере" if not guilds else "бот на нескольких серверах"))
        return 0
    store.write("current", {"guild": gid})
    try:
        # Память общая с программой на компьютере; в открытом репозитории она не остаётся.
        with Shared(api, gid, me["id"], wait=240, keep=False):
            return work(api, gid, base)
    except store.Busy:
        report("status", dict(base, status="работает", last="занято: работает программа на компьютере"))
        return int(bool(pending()))
    except (da.ApiError, da.Unclear) as e:
        report("status", dict(base, status="ошибка", error=da.explain(e)))
        return 1


def work(api, gid: str, base: dict) -> int:
    code = 0
    for name in pending():
        mark(name)   # до выполнения: после сбоя задача не выполнится второй раз сама
        try:
            with open(os.path.join(TASKS, name + ".json"), encoding="utf-8") as f:
                r = Runner(api, gid).run(json.load(f))
        except Exception as e:
            r = {"status": "error", "error": f"{type(e).__name__}: {e}"}
        report(name, r)
        code |= r["status"] != "ok"
    result = "сервер ещё не настроен"
    if store.read(gid).get("channels"):
        try:
            b = Builder(api, gid, Settings())
            b.check_texts()
            b.load()
            result = ps.Posts(b).tick()
        except (da.ApiError, da.Unclear, TextError) as e:
            result = "ошибка: " + da.explain(e)
        except Exception as e:   # память всё равно сохранится, а сбой будет виден в отчёте
            result, code = f"сбой: {type(e).__name__}", 1
            traceback.print_exc()
    report("status", dict(base, status="работает", last=result))
    return int(code)


if __name__ == "__main__":
    sys.exit(main())
