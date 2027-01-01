"""Посты по расписанию, сводка для разработчика и автопубликация через Планировщик Windows."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
import urllib.request
from xml.sax.saxutils import escape

import store
from builder import Builder
from content import ROOT, Doc, TextError

GAP = dt.timedelta(hours=20)      # не чаще одного поста за это время, даже если компьютер долго был выключен
DISCORD_EPOCH = 1420070400000
MILESTONES = [n * 10 ** p for p in range(3, 10) for n in (1, 5)]   # 1000, 5000, 10 000, 50 000 и так далее


def roblox_visits(link: str) -> int | None:
    """Настоящее число посещений с Roblox. Не вышло узнать: None, и поста просто не будет."""
    m = re.search(r"/games/(\d+)", link)
    if not m:
        return None

    def get(url):
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "server-setup"}), timeout=15) as r:
            return json.loads(r.read())
    try:
        uid = int(get(f"https://apis.roblox.com/universes/v1/places/{m[1]}/universe")["universeId"])
        return int(get(f"https://games.roblox.com/v1/games?universeIds={uid}")["data"][0]["visits"])
    except Exception:
        return None


def utcnow():
    return dt.datetime.now(dt.timezone.utc)


def created(snowflake: str) -> dt.datetime:
    return dt.datetime.fromtimestamp(((int(snowflake) >> 22) + DISCORD_EPOCH) / 1000, dt.timezone.utc)


class Posts:
    def __init__(self, b: Builder):
        self.b, self.state, self.texts, self.api = b, b.state, b.texts, b.api
        self.docs = self.texts.posts()

    @property
    def launch(self):
        v = self.state.get("launch")
        return dt.datetime.fromisoformat(v) if v else None

    def plan(self):
        """[(Doc, когда, опубликован)]; первый пост без даты, его публикует человек."""
        out = []
        for i, d in enumerate(self.docs):
            when = self.launch if i == 0 else (self.texts.post_time(d, self.launch) if self.launch else None)
            out.append((d, when, d.name in self.state["posts"]))
        return out

    def publish(self, doc: Doc, now=None, again=False) -> str:
        """Публикует пост в папке каждого языка, на котором он написан, и возвращает ссылки."""
        if doc.meta.get("needs_link", "").lower() == "yes" and not self.texts.st.link:
            raise TextError("В settings.ini не заполнена ссылка на игру: game_link. Без неё пост публиковать рано.")
        chan = doc.meta.get("channel", "news")
        if chan not in ("news", "updates", "contests", "chat", "lfg", "clips", "art"):
            raise TextError(f"В файле {doc.name}.txt строка channel: может быть news или updates")
        now = now or utcnow()
        urls = []
        for lang in self.langs(doc):
            cid = self.state["channels"].get(f"{chan}.{lang}")
            if not cid:
                raise TextError("Канал для поста не найден. Сначала нужна настройка сервера.")
            msg = self.texts.message(doc, self.state, now, lang=lang)
            found = None if again else self.b.find_own(cid, self.texts.title(msg))   # если память потерялась
            m = found or self.b.send(cid, msg, salt=now.isoformat() if again else "")
            if not found:
                self.state["last_post"] = now.isoformat()
            urls.append(self.url(cid, m))
        if not again:
            self.state["posts"][doc.name] = {"id": m["id"], "at": now.isoformat()}
        self.b.save()
        return " ".join(urls)

    def url(self, cid, m) -> str:
        return f"https://discord.com/channels/{self.b.gid}/{cid}/{m['id']}"

    def langs(self, doc: Doc) -> list:
        return [x for x in self.texts.st.langs if "POLL" in doc.sections or x.upper() in doc.sections]

    def start(self, now=None) -> str:
        now = now or utcnow()
        url = self.publish(self.docs[0], now)
        self.state["launch"] = self.state.get("launch") or now.isoformat()
        self.state.setdefault("last_digest", now.isoformat())
        self.b.save()
        return url

    def due(self, now=None):
        now = now or utcnow()
        if not self.launch or self.state.get("paused"):
            return None
        last = self.state.get("last_post")
        if last and now - dt.datetime.fromisoformat(last) < GAP:
            return None
        return next((d for d, when, done in self.plan()[1:] if not done and when <= now), None)

    # ------------------------------------------------------------ для разработчика

    def _threads(self):
        ch = self.state["channels"]
        by_parent = {ch[f"{k}.{x}"]: k for k in ("bugs", "ideas", "help") for x in self.texts.st.langs if ch.get(f"{k}.{x}")}
        out = {"bugs": [], "ideas": [], "help": []}
        for t in self.api.get(f"/guilds/{self.b.gid}/threads/active")["threads"]:
            if t.get("parent_id") in by_parent:
                out[by_parent[t["parent_id"]]].append(t)
        return out

    def _tell(self, text, where="staff"):
        cid = self.state["channels"].get(where) or self.state["channels"].get("staff")
        owner = self.b.guild["owner_id"]
        if cid:
            self.api.post(f"/channels/{cid}/messages", {"content": f"<@{owner}> {text}"[:2000],
                                                        "allowed_mentions": {"users": [owner]}})

    def watch(self, threads):
        """Новые личные обращения: сразу зовёт владельца."""
        seen = set(self.state.get("seen", []))
        new = [t for t in threads["help"] if t["id"] not in seen]
        if new:
            self._tell("🛟 Новые обращения: " + ", ".join(f"<#{t['id']}>" for t in new[:15]))
        self.state["seen"] = [t["id"] for t in threads["help"]]
        self.b.save()
        return len(new)

    def digest(self, threads, now=None, force=False) -> str | None:
        """Раз в неделю: что нового в багах и идеях. Если нового нет, молчит."""
        now = now or utcnow()
        last = self.state.get("last_digest")
        since = dt.datetime.fromisoformat(last) if last else now - dt.timedelta(days=7)
        if not force and (not last or now - since < dt.timedelta(days=7)):
            return None
        if force:
            since = now - dt.timedelta(days=7)
        parts = []
        for k, title in (("bugs", "🐞 Новые баги"), ("ideas", "💡 Новые идеи"), ("help", "🛟 Открытые обращения")):
            ts = [t for t in threads[k] if k == "help" or created(t["id"]) > since]
            if ts:
                ts.sort(key=lambda t: -(t.get("message_count") or 0))
                more = f" и ещё {len(ts) - 8}" if len(ts) > 8 else ""
                parts.append(f"**{title}: {len(ts)}**\n" + "\n".join(f"<#{t['id']}>" for t in ts[:8]) + more)
        text = "📋 Сводка за неделю\n" + "\n".join(parts) if parts else None
        if not force:
            if text:
                self._tell(text)
            self.state["last_digest"] = now.isoformat()
            self.b.save()
        return text

    def milestone(self, now=None) -> int | None:
        """Круглое число посещений: один честный пост, когда игра его перешла."""
        now = now or utcnow()
        path = self.texts._common("milestone")
        if not self.launch or not os.path.exists(path):
            return None
        checked = self.state.get("visits_checked")
        if checked and now - dt.datetime.fromisoformat(checked) < dt.timedelta(minutes=55):
            return None   # Roblox спрашиваем не чаще раза в час
        self.state["visits_checked"] = now.isoformat()
        self.b.save()
        visits = roblox_visits(self.texts.st.link)
        if visits is None:
            return None
        top = max((m for m in MILESTONES if m <= visits), default=0)
        old = self.state.get("milestone")
        if old is None or top <= old:
            if old is None:   # первый раз только запоминаем, чтобы не поздравлять задним числом
                self.state["milestone"] = top
                self.b.save()
            return None
        n = f"{top:,}".replace(",", " ")
        for lang in self.texts.st.langs:
            msg = self.texts.message(Doc(path), self.state, now, {"visits": n, "visits_en": f"{top:,}"}, lang)
            self.b.send(self.state["channels"][f"news.{lang}"], msg)
        self.state["milestone"] = top
        self.state["last_post"] = now.isoformat()
        self.b.save()
        return top

    def contest_over(self, now=None) -> bool:
        """Срок конкурса вышел: один раз зовёт владельца подвести итоги."""
        now = now or utcnow()
        for c in self.state.get("contests", []):
            if not c.get("done") and not c.get("told") and dt.datetime.fromisoformat(c["end"]) <= now:
                self._tell(f"🏆 Конкурс «{c['name']}» закончился. Напиши мне здесь `итоги`, посчитаю голоса.")
                c["told"] = True
                self.b.save()
                return True
        return False

    def tick(self, now=None) -> str:
        """Один запуск автопубликации: команды, обращения, сводка и не больше одного поста."""
        from commands import Commands   # здесь, чтобы не импортировать по кругу
        done = []
        n = Commands(self).run(now)
        if n:
            done.append(f"команд: {n}")
        import schedule
        n = schedule.run(self, now)
        if n:
            done.append(f"вышло запланированных постов: {n}")
        threads = self._threads()
        n = self.watch(threads)
        if n:
            done.append(f"новых обращений: {n}")
        if self.digest(threads, now):
            done.append("сводка отправлена")
        if self.contest_over(now):
            done.append("конкурс закончился")
        import clips
        import levels
        import nicks
        n = nicks.run(self)
        if n:
            done.append(f"новых ников: {n}")
        if clips.weekly(self, now):
            done.append("лучшие клипы недели отправлены")
        n = levels.run(self, now)
        if n:
            done.append(f"новых ролей за активность: {n}")
        top = self.milestone(now)
        if top:
            done.append(f"пост о {top} посещений")
        d = self.due(now)
        if d:
            self.publish(d, now)
            done.append(f"опубликован пост {d.name}")
        return ", ".join(done) or "нового нет"


# ---------------------------------------------------------------- Планировщик Windows

TASK = "DiscordServerPosts"


def task_xml(python: str, script: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Discord: посты по расписанию и сводка</Description></RegistrationInfo>
  <Triggers><TimeTrigger>
    <Repetition><Interval>PT10M</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition>
    <StartBoundary>2026-01-01T00:05:00</StartBoundary><Enabled>true</Enabled>
  </TimeTrigger></Triggers>
  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <Enabled>true</Enabled>
    <ExecutionTimeLimit>PT10M</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author"><Exec>
    <Command>{escape(python)}</Command>
    <Arguments>-X utf8 "{escape(script)}" tick</Arguments>
    <WorkingDirectory>{escape(ROOT)}</WorkingDirectory>
  </Exec></Actions>
</Task>
"""


def _schtasks(*args):
    r = subprocess.run(["schtasks", *args], capture_output=True)
    out = r.stdout + r.stderr
    for enc in ("utf-8", "cp866", "cp1251"):
        try:
            return r.returncode, out.decode(enc).strip()
        except UnicodeDecodeError:
            pass
    return r.returncode, out.decode("utf-8", "replace").strip()


def autopilot_on():
    py = sys.executable
    quiet = os.path.join(os.path.dirname(py), "pythonw.exe")   # без мелькающего чёрного окна
    xml = os.path.join(store.DIR, "task.xml")
    os.makedirs(store.DIR, exist_ok=True)
    with open(xml, "w", encoding="utf-16") as f:
        f.write(task_xml(quiet if os.path.exists(quiet) else py, os.path.join(ROOT, "app", "main.py")))
    code, out = _schtasks("/Create", "/TN", TASK, "/XML", xml, "/F")
    if code:
        raise TextError("Планировщик Windows не принял задание: " + out)


def autopilot_off():
    if autopilot_state():
        code, out = _schtasks("/Delete", "/TN", TASK, "/F")
        if code:
            raise TextError("Не получилось убрать задание: " + out)


def autopilot_state() -> bool:
    return sys.platform == "win32" and _schtasks("/Query", "/TN", TASK)[0] == 0


