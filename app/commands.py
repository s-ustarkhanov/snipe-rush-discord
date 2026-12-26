"""Команды боту из закрытого канала команды: «@бот обнова ...». Файлы на компьютере открывать не нужно.

Бот читает только сообщения, где его упомянули: текст остальных Discord ему не отдаёт."""
from __future__ import annotations

import datetime as dt
import os
import re
import urllib.request

import clips
import levels
import contests as ct
from content import TEXTS, Doc, TextError
from discord_api import ApiError, Unclear, explain
from posts import Posts, created, utcnow

CLAIM = "%F0%9F%91%80"   # 👀 ставится до выполнения: даже если память скрипта потеряется, команда не выполнится дважды
MAX_AGE = dt.timedelta(days=14)

HELP = """Напиши мне здесь, начни с упоминания. Проверяю примерно раз в час.

`обнова` и с новой строки, что изменилось: пост в обновления
`новость` и заголовок, с новой строки текст: пост в новости
`скоро` и текст: тизер
Напиши `обнова всем` или `новость всем`, и придёт уведомление каждому на сервере.
Можно прикрепить свою картинку, а английский текст написать ниже после строки `EN`.

`открыть`: первый пост «игра открыта», с него начинается план на месяц
`план`: что и когда выйдет · `пауза` и `продолжить`: остановить план и вернуть
`клип`: лучшие клипы за неделю · `клип 1 VIP и 5000 монет`: наградить
`выдать`: роли за активность тем, кто их заслужил. Сам я никому ничего не выдаю
`конкурс`: список конкурсов и как запустить · `итоги`: посчитать голоса
`сводка`: новые баги, идеи и обращения за неделю"""


def fetch_image(url: str) -> bytes:
    if not re.match(r"^https://(cdn\.discordapp\.com|media\.discordapp\.net)/", url):
        raise TextError("Не могу взять эту картинку. Прикрепи её файлом к сообщению.")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "server-setup"}), timeout=30) as r:
            return r.read(8_000_001)
    except OSError:
        raise TextError("Картинка не скачалась. Попробуй отправить команду ещё раз.") from None


class Commands:
    def __init__(self, p: Posts):
        self.p, self.b, self.api, self.state = p, p.b, p.api, p.state

    # ------------------------------------------------------------ чтение

    def pending(self, cid, now):
        if cid not in self.b.live:
            return []
        after = self.state.get("cmd_after") or self.state["messages"].get("staff", {}).get("id") or "0"
        page = self.api.get(f"/channels/{cid}/messages?limit=100&after={after}")
        me, mine = self.b.me["id"], set(self.b.bot_roles)
        out = []
        for m in sorted(page, key=lambda m: int(m["id"])):
            called = any(u["id"] == me for u in m.get("mentions", [])) or mine & set(m.get("mention_roles", []))
            claimed = any(r.get("me") for r in m.get("reactions") or []) and self.state.get("cmd_claim") != m["id"]
            if called and not claimed and not m["author"].get("bot") and now - created(m["id"]) <= MAX_AGE:
                out.append(m)
        if page and not out:
            self.state["cmd_after"] = max((m["id"] for m in page), key=int)
            self.b.save()
        return out

    def run(self, now=None) -> int:
        now = now or utcnow()
        cid = self.state["channels"].get("staff")
        todo = self.pending(cid, now)
        for m in todo:
            # Сначала запомнить, что берёмся, потом отметка в Discord, потом дело: обрыв связи не потеряет и не удвоит.
            self.state["cmd_claim"] = m["id"]
            self.b.save()
            self.api.put(f"/channels/{cid}/messages/{m['id']}/reactions/{CLAIM}/@me")
            self.state["cmd_after"], self.state["cmd_claim"] = m["id"], None
            self.b.save()
            try:
                text = self.execute(m, now)
            except (TextError, ApiError, Unclear) as e:
                text = "Не получилось: " + explain(e)
            try:
                self.api.post(f"/channels/{cid}/messages", {
                    "content": text[:2000], "message_reference": {"message_id": m["id"], "fail_if_not_exists": False},
                    "allowed_mentions": {"parse": [], "replied_user": True}})
            except (ApiError, Unclear):
                pass   # команда уже выполнена, не хватило только ответа
        return len(todo)

    def allowed(self, uid: str) -> bool:
        if uid == self.b.guild["owner_id"]:
            return True
        dev = self.state["roles"].get("dev")
        return bool(dev) and dev in self.api.get(f"/guilds/{self.b.gid}/members/{uid}")["roles"]

    # ------------------------------------------------------------ выполнение

    def execute(self, m: dict, now) -> str:
        if not self.allowed(m["author"]["id"]):
            return "Командовать мной может только владелец сервера или роль «Разработчик»."
        text = re.sub(r"<@[!&]?\d+>", "", m.get("content", ""), count=1).strip()
        if not text and not m.get("mentions"):
            return "Ты упомянул мою роль, поэтому текста я не вижу. Выбери после @ меня самого, с аватаром."
        word, rest = re.match(r"(\S*)\s*(.*)", text, re.S).groups()
        rest = rest.strip()
        word = word.casefold().replace("ё", "е").strip(".,:!«»\"'`")
        act = {
            "обнова": "update", "обновление": "update", "новость": "news", "скоро": "teaser", "тизер": "teaser",
            "открыть": "launch", "открываем": "launch", "план": "plan", "пауза": "pause", "продолжить": "resume",
            "конкурс": "contest", "итоги": "results", "сводка": "digest", "клип": "clip",
            "клипы": "clip", "выдать": "give"}.get(word)
        if act in ("update", "news", "teaser"):
            return self.own_post(act, rest, m, now)
        return getattr(self, "do_" + act)(rest, now) if act else HELP

    def own_post(self, name, body, m, now):
        ru, _, en = (x.strip() for x in re.split(r"^[ \t]*(EN)[ \t]*:?[ \t]*$", body, maxsplit=1, flags=re.M)) \
            if re.search(r"^[ \t]*EN[ \t]*:?[ \t]*$", body, flags=re.M) else (body, "", "")
        if not ru:
            return "Не вижу текста. Напиши его в том же сообщении с новой строки."
        doc = Doc(os.path.join(TEXTS, "my", name + ".txt"))
        every = re.match(r"(всем|@everyone)\b[ \t:]*\n?", ru, re.I)
        if every:
            ru = ru[every.end():].strip()
            doc.meta["ping"] = "all"
            if not ru:
                return "Не вижу текста. Напиши его в том же сообщении с новой строки."

        titles = {k: v[0] for k, v in doc.sections.items()}

        def section(lang, text):
            title = titles[lang]
            if name == "news":
                head, _, tail = text.partition("\n")
                title, text = ("📢 " + head.strip(), tail.strip()) if tail.strip() else \
                    ("📢 Новости" if lang == "RU" else "📢 News", text)
            return title, text
        doc.sections = {"RU": section("RU", ru)}
        if en:
            doc.sections["EN"] = section("EN", en)
        pics = [a for a in m.get("attachments", []) if re.search(r"\.(png|jpe?g)$", a.get("filename", ""), re.I)]
        if m.get("attachments") and not pics:
            return "Картинку могу взять только png или jpg. Остальное не опубликовал."
        tmp = None
        try:
            if pics:
                raw = fetch_image(pics[0]["url"])
                kind = "png" if raw[:4] == b"\x89PNG" else "jpg" if raw[:2] == b"\xff\xd8" else None
                if not kind or len(raw) > 8_000_000:
                    raise TextError("Картинка должна быть png или jpg и не больше 8 МБ.")
                doc.meta["image"] = f"upload-{m['id']}.{kind}"
                tmp = os.path.join(TEXTS, "images", doc.meta["image"])
                with open(tmp, "wb") as f:
                    f.write(raw)
            return "✅ Опубликовано: " + self.p.publish(doc, now, again=True) + \
                ("" if en or not self.p.texts.st.english else "\nАнглийского текста нет, поэтому в папку ENGLISH не выложил.")
        finally:
            if tmp and os.path.exists(tmp):
                os.remove(tmp)

    def do_launch(self, rest, now):
        if self.p.launch:
            return "Первый пост уже вышел. Что дальше, покажет `план`."
        return "✅ Игра открыта, пост вышел: " + self.p.start(now) + "\nДальше посты пойдут по плану сами."

    def do_plan(self, rest, now):
        rows = []
        for i, (d, when, done) in enumerate(self.p.plan()):
            if done:
                continue
            kind = "POLL" if "POLL" in d.sections else "RU"
            name = self.p.texts.fill(d.sections[kind][0], self.state, plain=True)
            rows.append(f"<t:{int(when.timestamp())}:f> {name}" if when else
                        f"{'по команде `открыть`' if i == 0 else 'день ' + d.meta['day']}: {name}")
        if not rows:
            return "Все посты по плану уже вышли."
        return ("⏸️ План на паузе, вернуть: `продолжить`\n" if self.state.get("paused") else "") + "\n".join(rows)

    def do_pause(self, rest, now):
        self.state["paused"] = True
        self.b.save()
        return "⏸️ Посты по плану остановлены. Вернуть: `продолжить`."

    def do_resume(self, rest, now):
        self.state["paused"] = False
        self.b.save()
        return "▶️ Посты по плану снова выходят."

    def do_digest(self, rest, now):
        return self.p.digest(self.p._threads(), now, force=True) or "За неделю нового нет."

    def do_clip(self, rest, now):
        rows = clips.top(self.p, now)
        if not rows:
            return "За неделю нет клипов с реакциями."
        g = re.match(r"^(\d+)\s+(.{2,200})$", rest, re.S)
        if not g or not 1 <= int(g[1]) <= min(5, len(rows)):
            return clips.listing(self.p, rows) + "\n\nНаградить: номер и приз, например `клип 1 VIP и 5000 монет / VIP and 5000 coins`."
        ru, _, en = (x.strip() for x in g[2].partition("/"))
        url, given = clips.reward(self.p, rows[int(g[1]) - 1], ru, en or ru)
        return f"✅ Клип недели объявлен: {url}\nРоли: {', '.join(given) or 'не выдались, выдай сам'}. Когда игрок напишет свой ник, я скажу, кому выдать приз в игре."

    def do_give(self, rest, now):
        if not self.state.get("earned"):
            return "Сейчас выдавать некому."
        if rest.casefold() == "нет":
            self.state["earned"] = []
            self.b.save()
            return "Хорошо, роли никому не выдал, список очистил."
        nums = [int(x) for x in re.findall(r"\d+", rest)]
        if rest and not nums:
            return levels.listing(self.p) + "\n\nВыдать всем: `выдать`, выборочно: `выдать 1 3`, никому: `выдать нет`."
        done = levels.give(self.p, nums or None)
        return f"✅ Выдал ролей: {len(done)}." if done else "Никому не выдал: таких номеров нет, человек вышел или у меня нет прав."

    def do_contest(self, rest, now):
        c = ct.running(self.p)
        if c:
            end = int(dt.datetime.fromisoformat(c["end"]).timestamp())
            return f"Уже идёт «{c['name']}», до <t:{end}:f>. Подвести итоги: `итоги`."
        docs = ct.templates(self.p)
        g = re.match(r"^(\d+)\s+(\d+)\s+(.{2,200})$", rest, re.S)
        if not g:
            names = "\n".join(f"{i}. {self.p.texts.fill(d.sections['RU'][0], self.state, plain=True)}"
                              for i, d in enumerate(docs, 1))
            return (f"{names}\n\nНапиши номер, сколько дней и приз, например: `конкурс 1 7 5000 монет`. "
                    "Приз бери игровой, выдашь его ты. Приз по-английски можно добавить после знака /.")
        n, days = int(g[1]), int(g[2])
        ru, _, en = (x.strip() for x in g[3].partition("/"))
        if not 1 <= n <= len(docs) or not 1 <= days <= 30 or not 2 <= len(ru) <= 100 or len(en) > 100:
            return f"Номер от 1 до {len(docs)}, дней от 1 до 30, приз до 100 знаков."
        end, extra = ct.prepare(self.p, docs[n - 1], days, ru, en or ru, now)
        return "✅ Конкурс запущен: " + ct.start(self.p, docs[n - 1], end, extra, now)

    def do_results(self, rest, now):
        c = ct.running(self.p)
        if not c:
            return "Сейчас конкурс не идёт. Запустить: `конкурс`."
        rows = ct.tally(self.p, c)
        nums = re.findall(r"\d+", rest)
        if rest.casefold() == "нет":
            c["done"] = True
            self.b.save()
            return "Конкурс закрыт без победителей, поста не будет."
        if not rows:
            return "Участников нет. Закрыть конкурс без поста: `итоги нет`."
        early = "Срок ещё не вышел.\n" if now < dt.datetime.fromisoformat(c["end"]) else ""
        if c["kind"] == "giveaway":
            if len(nums) != 1 or not 1 <= int(nums[0]) <= 10:
                return early + f"Участников: {len(rows)}. Напиши, сколько победителей выбрать, например `итоги 1`."
            win = ct.draw(self.p, rows, int(nums[0]))
            if not win:
                return "Никого из участников на сервере уже нет."
        else:
            top = rows[:10]
            if not nums or len(nums) > 3 or len(set(nums)) != len(nums) or any(not 1 <= int(x) <= len(top) for x in nums):
                return early + "\n".join(f"{i}. 👍 {r['votes']} <#{r['thread']}>" for i, r in enumerate(top, 1)) + \
                    ("\n\nПосмотри работы: голоса могли накрутить. Потом напиши номера победителей по местам, "
                     "до трёх, например `итоги 1 2 3`.")
            win = [top[int(x) - 1] for x in nums]
        url, given = ct.finish(self.p, c, win)
        return f"✅ Итоги вышли: {url}\nКогда победитель напишет свой ник, я скажу, кому выдать приз в игре." + \
            ("" if given else " Роль «Победитель» тоже выдай сам: у меня нет на это прав.")
