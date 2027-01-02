"""Чтение настроек и текстов из папки texts."""
from __future__ import annotations

import configparser
import datetime as dt
import hashlib
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXTS = os.path.join(ROOT, "texts")
FOOTER = {"ru": "SNIPE RUSH", "en": "SNIPE RUSH", None: "Автоматическое сообщение бота"}   # None: служебные каналы


class TextError(Exception):
    """Ошибка в настройках или текстах, которую человек может поправить сам."""


def _yes(v: str) -> bool:
    return v.strip().lower() in ("yes", "y", "да", "1", "true", "on")


class Settings:
    def __init__(self, path=None):
        path = path or os.path.join(ROOT, "settings.ini")
        cp = configparser.ConfigParser(interpolation=None, delimiters=("=",))
        cp.optionxform = str   # чтобы названия кнопок не теряли заглавные буквы
        try:
            with open(path, encoding="utf-8-sig") as f:
                cp.read_file(f)
            s = cp["server"]
        except (OSError, configparser.Error, KeyError, UnicodeDecodeError) as e:
            raise TextError(f"Не читается settings.ini: {e}") from None
        self.game = s.get("game_name", "").strip()
        self.link = s.get("game_link", "").strip()
        self.texts = s.get("texts", "").strip()
        self.english = _yes(s.get("english", "yes"))
        self.langs = ("en", "ru") if self.english else ("ru",)   # английский основной, поэтому первый
        self.voice = _yes(s.get("voice", "no"))
        self.block_swearing = _yes(s.get("block_swearing", "yes"))
        try:
            self.offset = float(s.get("utc_offset", "4").replace(",", "."))
        except ValueError:
            raise TextError("В settings.ini строка utc_offset должна быть числом, например 4") from None
        if not -12 <= self.offset <= 14:
            raise TextError("В settings.ini строка utc_offset должна быть от -12 до 14")
        if not self.game:
            raise TextError("В settings.ini не заполнено название игры: game_name")
        if self.link and not self.link.startswith("https://www.roblox.com/"):
            raise TextError("Ссылка game_link в settings.ini должна начинаться с https://www.roblox.com/")
        self.links = [("🎮 Играть · Play", self.link)] if self.link else []
        for name, url in (cp.items("links") if cp.has_section("links") else []):
            url = url.strip()
            if not url:
                continue
            if not re.match(r"^https://[^\s]+$", url) or len(url) > 512:
                raise TextError(f"В settings.ini в разделе links адрес у «{name}» должен начинаться с https://")
            self.links.append((name.strip()[:80], url))
        if len(self.links) > 25:
            raise TextError("В settings.ini в разделе links может быть не больше 24 ссылок")
        self.dir = os.path.join(TEXTS, self.texts)
        if not self.texts or not os.path.isdir(self.dir):
            raise TextError(f"Нет папки с текстами texts/{self.texts}. Проверь строку texts в settings.ini")

    @property
    def tz(self):
        return dt.timezone(dt.timedelta(hours=self.offset))


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8-sig") as f:
            return f.read().replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError) as e:
        raise TextError(f"Не читается файл {os.path.relpath(path, ROOT)}: {e}. "
                        "В Блокноте сохраняй его в кодировке UTF-8.") from None


class Doc:
    """Один файл: сверху строки «ключ: значение», дальше разделы === RU / === EN / === POLL."""

    def __init__(self, path: str):
        self.path = path
        self.name = os.path.splitext(os.path.basename(path))[0]
        parts = re.split(r"^=== ", _read(path), flags=re.M)
        self.meta = dict(re.findall(r"^(\w+):[ \t]*(.*?)[ \t]*$", parts[0], flags=re.M))
        self.sections = {}
        for p in parts[1:]:
            head, _, body = p.partition("\n")
            kind, _, title = head.partition(":")
            self.sections[kind.strip().upper()] = (title.strip(), body.strip("\n"))
        if not set(self.sections) & {"RU", "POLL"}:
            raise TextError(f"В файле {self.name}.txt нет раздела === RU: или === POLL:")


class Texts:
    def __init__(self, st: Settings):
        self.st = st

    def _common(self, name):
        # Файл в папке игры важнее общего.
        own = os.path.join(self.st.dir, name + ".txt")
        return own if os.path.exists(own) else os.path.join(TEXTS, "common", name + ".txt")

    def topics(self) -> dict:
        out = {}
        for path in (os.path.join(TEXTS, "common", "topics.txt"), os.path.join(self.st.dir, "topics.txt")):
            if os.path.exists(path):
                for line in _read(path).splitlines():
                    k, sep, v = line.partition(":")
                    if not sep:
                        continue
                    # «русский ‖ английский»; одно короткое «русский · английский» тоже понимаем
                    mark = "‖" if "‖" in v else " · " if v.count(" · ") == 1 else None
                    ru, en = v.split(mark) if mark else (v, v)
                    out[k.strip()] = (en if self.st.langs[0] == "en" else ru).strip().replace("⏎", "\n")
                    for lang, x in (("ru", ru), ("en", en)):
                        out[f"{k.strip()}.{lang}"] = x.strip().replace("⏎", "\n")
        return out

    def info(self) -> list:
        """[(ключ сообщения, канал, Doc, закрепить, язык)] в том порядке, в каком они публикуются."""
        main = self.st.langs[0]   # каждый пост на одном языке: общие каналы на основном, остальное в своей папке
        out = [("welcome", "start", Doc(self._common("welcome")), False, main),
               ("rules", "start", Doc(self._common("rules")), False, main),
               ("nick", "nick", Doc(self._common("nick")), True, main)]
        if len(self.st.langs) > 1:
            out.insert(2, ("language", "start", Doc(self._common("language")), False, main))
            out += [("welcome.ru", "start.ru", Doc(self._common("welcome")), False, "ru"),
                    ("rules.ru", "start.ru", Doc(self._common("rules")), False, "ru")]
        about = [f[:-4] for f in sorted(os.listdir(self.st.dir)) if re.match(r"about-.*\.txt$", f)]
        for lang in self.st.langs:
            rows = [("links", "links", False)] if self.st.links else []
            rows += [("guide", "about", False), ("todo", "about", False)] + [(n, "about", False) for n in about]
            rows += [(n, n, True) for n in ("lfg", "clips", "art", "contests")] + [("help", "help", False), ("team", "team", False), ("boosts", "boosts", False)]
            rows += [("rooms", "rooms", False)] if self.st.voice else []
            out += [(f"{n}.{lang}", f"{chan}.{lang}", Doc(self._common(n)), pin, lang) for n, chan, pin in rows]
        out += [(f"{n}.{lang}", f"crew.{lang}", Doc(self._common(n)), True, lang) for n in ("crew-rules", "crew-ladder") for lang in self.st.langs]
        out += [(f"booster-room.{lang}", "booster", Doc(self._common("booster-room")), True, lang) for lang in self.st.langs]
        return out + [("prizes", "prizes", Doc(self._common("prizes")), True, None),
                      ("staff", "staff", Doc(self._common("staff")), True, None)]

    def posts(self) -> list:
        d = os.path.join(self.st.dir, "posts")
        files = sorted(f for f in (os.listdir(d) if os.path.isdir(d) else []) if f.endswith(".txt"))
        docs = [Doc(os.path.join(d, f)) for f in files]
        for p in docs[1:]:
            if not p.meta.get("day", "").isdigit():
                raise TextError(f"В посте {p.name}.txt нужна строка day: с числом дней от открытия")
            if not re.match(r"^([01]?\d|2[0-3]):[0-5]\d$", p.meta.get("time", "18:00")):
                raise TextError(f"В посте {p.name}.txt время должно быть таким: time: 18:00")
        return docs

    def post_time(self, doc: Doc, launch: dt.datetime) -> dt.datetime:
        h, m = map(int, doc.meta.get("time", "18:00").split(":"))
        day = launch.astimezone(self.st.tz).date() + dt.timedelta(days=int(doc.meta["day"]))
        return dt.datetime(day.year, day.month, day.day, h, m, tzinfo=self.st.tz)

    # ------------------------------------------------ сборка сообщения Discord

    def fill(self, s: str, state: dict, now: dt.datetime | None = None, plain=False, extra=None, lang="ru") -> str:
        """Подставляет название, ссылку, каналы, роли и время. plain: для показа в окне."""
        for k, v in (extra or {}).items():
            s = s.replace("{" + k + "}", v[1] if plain and isinstance(v, tuple) else v[0] if isinstance(v, tuple) else v)
        link = self.st.link
        s = re.sub(r"\{\?link\}\n?(.*?)\{/link\}\n?", lambda m: m[1] if link else "", s, flags=re.S)
        s = s.replace("{game}", self.st.game).replace("{link}", link)

        def chan(m):
            key = "chat" if m[1] == "chat-en" else m[1]
            chans = state.get("channels", {})
            cid = chans.get(f"{key}.{lang}") or chans.get(key)
            if plain or not cid:
                return "#" + key
            return f"<#{cid}>"

        def role(m):
            if m[1] == "bot" and state.get("bot") and not plain:
                return f"<@{state['bot']}>"
            rid = state.get("roles", {}).get(m[1])
            return f"<@&{rid}>" if rid and not plain else "@" + m[1]

        def when(m):
            t = self.next_saturday(int(m[1]), int(m[2]), now)
            return t.strftime("%d.%m %H:%M") if plain else f"<t:{int(t.timestamp())}:F>"

        s = re.sub(r"\{#([\w-]+)\}", chan, s)
        s = re.sub(r"\{@([\w-]+)\}", role, s)
        s = re.sub(r"\{saturday (\d{1,2}):(\d\d)\}", when, s)
        left = re.search(r"\{[#@?/]?[a-z][^}\n]*\}", s)
        if left:
            raise TextError(f"Не понимаю вставку {left[0]} в тексте. Проверь, нет ли опечатки.")
        return s

    def next_saturday(self, h, m, now=None):
        now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(self.st.tz)
        t = now.replace(hour=h, minute=m, second=0, microsecond=0)
        t += dt.timedelta(days=(5 - now.weekday()) % 7)
        # Меньше трёх часов до начала: люди не успеют увидеть, берём следующую субботу.
        return t + dt.timedelta(days=7) if t - now < dt.timedelta(hours=3) else t

    def message(self, doc: Doc, state: dict, now=None, extra=None, lang=None) -> dict:
        """lang: только этот язык, для каналов языковых папок. Без него всё, что есть в файле: так устроены служебные каналы."""
        msg = {"allowed_mentions": {"parse": []}}
        ping = doc.meta.get("ping", "no").lower()
        if ping not in ("no", "news", "play", "events", "all"):
            raise TextError(f"В файле {doc.name}.txt строка ping: может быть no, news, play, events или all")
        # О новостях и конкурсах узнают все по умолчанию: каждая папка зовёт роль своего языка.
        both = "POLL" in doc.sections or {"RU", "EN"} <= set(doc.sections)
        by_lang = lang and (ping in ("news", "events") or ping == "all" and both and len(self.st.langs) > 1)
        rid = state.get("roles", {}).get(f"lang-{lang}" if by_lang else ping)
        if rid:
            msg["content"] = f"<@&{rid}>"
            msg["allowed_mentions"] = {"roles": [rid]}
        elif ping == "all":
            msg["content"] = "@everyone"
            msg["allowed_mentions"] = {"parse": ["everyone"]}
        part = {"ru": 0, "en": -1}.get(lang)
        if "POLL" in doc.sections:
            title, body = doc.sections["POLL"]
            if lang:   # в файле «русский · английский», в канал идёт только свой язык
                title = title.split(" · ")[part]
                body = "\n".join(re.match(r"\S+ ", x)[0] + x.partition(" ")[2].split(" · ")[part] if " · " in x else x
                                 for x in body.splitlines())
            lines = [x.strip() for x in body.splitlines() if x.strip()]
            hours = 168
            if lines and lines[0].startswith("hours:"):
                hours = int(lines.pop(0).split(":")[1])
            answers = []
            for x in lines:
                emoji, _, text = x.partition(" ")
                answers.append({"poll_media": {"text": text.strip(), "emoji": {"name": emoji}}})
            if not 2 <= len(answers) <= 10 or any(not 1 <= len(a["poll_media"]["text"]) <= 55 for a in answers):
                raise TextError(f"В опросе {doc.name}.txt нужно от 2 до 10 ответов, каждый до 55 знаков")
            if len(title) > 300 or not 1 <= hours <= 768:
                raise TextError(f"В опросе {doc.name}.txt вопрос до 300 знаков, hours от 1 до 768")
            msg["poll"] = {"question": {"text": title}, "answers": answers, "duration": hours,
                           "allow_multiselect": False}
            return msg
        color = int(doc.meta.get("color", "5B8CFF"), 16)
        embeds = []
        if doc.meta.get("image"):
            path = os.path.join(TEXTS, "images", doc.meta["image"])
            if lang == "en" and os.path.exists(os.path.join(TEXTS, "images", "en", doc.meta["image"])):
                path = os.path.join(TEXTS, "images", "en", doc.meta["image"])
            if not re.match(r"^[\w-]+\.(jpg|jpeg|png)$", doc.meta["image"], re.A) or not os.path.exists(path):
                raise TextError(f"Для {doc.name}.txt нет картинки texts/images/{doc.meta['image']}. "
                                "Имя файла латиницей, формат jpg или png.")
            if os.path.getsize(path) > 8_000_000:
                raise TextError(f"Картинка {doc.meta['image']} больше 8 МБ, уменьши её")
            embeds.append({"image": {"url": "attachment://" + doc.meta["image"]}, "color": color})
            msg["_files"] = [path]
            msg["attachments"] = [{"id": "0", "filename": doc.meta["image"]}]
        for sec in ("EN", "RU"):
            low = sec.lower()
            if sec not in doc.sections or low not in self.st.langs or lang not in (None, low):
                continue
            title, body = doc.sections[sec]
            e = {"title": self.fill(title, state, now, True, extra, low),
                 "description": self.fill(body, state, now, extra=extra, lang=low).strip(), "color": color}
            if len(e["title"]) > 256 or len(e["description"]) > 4096:
                raise TextError(f"Файл {doc.name}.txt слишком длинный: раздел {sec} больше 4096 знаков")
            embeds.append(e)
        embeds[-1]["footer"] = {"text": FOOTER[lang]}
        if sum(len(e.get("title", "")) + len(e.get("description", "")) for e in embeds) + 60 > 6000:
            raise TextError(f"Файл {doc.name}.txt слишком длинный: вместе с английским больше 6000 знаков")
        msg["embeds"] = embeds
        buttons = {"play": self.st.links[:1] if self.st.link else [], "all": self.st.links}.get(doc.meta.get("buttons", ""), [])
        # Кнопки-ссылки открывает сам Discord, поэтому работают без запущенного бота.
        if lang:
            buttons = [(n.split(" · ")[0] if lang == "ru" or " · " not in n else n.split(" ")[0] + " " + n.split(" · ")[1], u)
                       for n, u in buttons]
        rows = [{"type": 1, "components": [{"type": 2, "style": 5, "label": n, "url": u} for n, u in buttons[i:i + 5]]}
                for i in range(0, len(buttons), 5)]
        if rows:
            msg["components"] = rows
        return msg

    def info_message(self, doc: Doc, state: dict, lang=None) -> dict:
        """Постоянный текст канала: карточка с баннером, разделами и кнопками внутри."""
        msg = self.message(doc, state, lang=lang)
        if doc.meta.get("forms"):
            lg, row = lang or "en", []
            for key in doc.meta["forms"].split():
                if key == "colors":   # список цветов ника для бустеров
                    names = {"red": "Красный", "orange": "Оранжевый", "yellow": "Жёлтый", "green": "Зелёный", "blue": "Голубой", "violet": "Фиолетовый"}
                    roles = state.get("roles", {})
                    opts = [{"label": ru if lg == "ru" else k.capitalize(), "value": roles.get(f"color-{k}") or k, "emoji": {"name": e}}
                            for (k, ru), e in zip(names.items(), "🔴🟠🟡🟢🔵🟣")]
                    opts.append({"label": "Обычный розовый" if lg == "ru" else "Default pink", "value": "none", "emoji": {"name": "💜"}})
                    row.append({"type": 3, "custom_id": f"color:{lg}", "placeholder": "Выбери цвет ника" if lg == "ru" else "Pick your name color", "options": opts})
                    continue
                if key not in FORMS:
                    raise TextError(f"В файле {doc.name}.txt строка forms: не знаю анкету {key}")
                style, emoji, ru, en = FORMS[key]
                # Жалобу на команду бот кладёт в канал набора: там её видит только владелец.
                tail = f":{state.get('channels', {}).get(f'team.{lg}', '')}" if key == "report" else ""
                row.append({"type": 2, "style": style, "label": ru if lg == "ru" else en, "emoji": {"name": emoji},
                            "custom_id": f"room:new:{lg}" if key == "room" else f"nick:open:{lg}" if key == "nick" else f"seek:new:{lg}" if key == "seek" else f"seek:me:{lg}" if key == "me" else f"open:{key}:{lg}{tail}"})
            msg["components"] = [{"type": 1, "components": row}] + msg.get("components", [])
        return as_card(msg, self.jumps(doc, state, lang))

    def jumps(self, doc: Doc, state: dict, lang) -> list:
        """Кнопки «перейти в канал»: строка jump: chat clips help. Работают без бота, их открывает сам Discord."""
        chans, gid, out = state.get("channels", {}), state.get("guild"), []
        for key in doc.meta.get("jump", "").split():
            if key == "language":
                out.append(({"ru": "Язык", "en": "Language"}[lang or "en"], "🌐", f"https://discord.com/channels/{gid}/customize-community"))
            elif key in JUMP:
                cid = chans.get(f"{key}.{lang}") or chans.get(key)
                if cid:
                    emoji, ru, en = JUMP[key]
                    out.append((ru if lang == "ru" else en, emoji, f"https://discord.com/channels/{gid}/{cid}"))
            else:
                raise TextError(f"В файле {doc.name}.txt строка jump: не знаю канал {key}")
        return out if gid else []

    @staticmethod
    def title(msg: dict) -> str:
        if is_card(msg):
            return uncard(msg)["title"]
        if "poll" in msg:
            return msg["poll"]["question"]["text"]
        return next(e["title"] for e in msg["embeds"] if e.get("title"))

    def preview(self, doc: Doc, state: dict, now=None, extra=None) -> str:
        self.message(doc, state, now, extra)  # заодно проверит длину и вставки
        out = []
        for kind, (title, body) in doc.sections.items():
            if kind == "EN" and not self.st.english:
                continue
            if kind == "POLL":
                body = re.sub(r"^hours:.*\n", "", body)
            label = {"RU": "по-русски", "EN": "по-английски", "POLL": "опрос"}.get(kind, kind)
            out.append(f"[{label}] {self.fill(title, state, now, True, extra)}\n{self.fill(body, state, now, True, extra).strip()}")
        ping = {"news": "все, кто выбрал язык поста", "play": "роль «Играть» получит уведомление",
                "events": "все, кто выбрал язык поста"}
        if doc.meta.get("image"):
            out.insert(0, f"[картинка: {doc.meta['image']}]")
        out.append("Уведомление: " + ping.get(doc.meta.get("ping", "no").lower(), "никого не зовём"))
        return "\n\n".join(out)


# ------------------------------------------------ карточки: новый вид сообщений Discord (Components V2)

CARD = 1 << 15
JUMP = {"news": ("📢", "Новости", "News"), "updates": ("🛠️", "Обновления", "Updates"), "about": ("🎮", "Об игре", "About the game"),
        "contests": ("🏆", "Конкурсы", "Contests"), "entries": ("🏅", "Работы", "Entries"), "chat": ("💬", "Чат", "Chat"),
        "lfg": ("🎯", "Найти команду", "Find a team"), "clips": ("📸", "Клипы", "Clips"), "art": ("🎨", "Арт", "Art"),
        "bugs": ("🐞", "Баги", "Bugs"), "ideas": ("💡", "Идеи", "Ideas"), "help": ("🛟", "Жалобы", "Help"),
        "nick": ("🏷️", "Ник в Roblox", "Roblox username"), "team": ("📋", "В команду", "Join the team"),
        "rooms": ("🚪", "Создать комнату", "Create a room"), "boosts": ("💜", "Бусты", "Boosts"), "links": ("🔗", "Ссылки", "Links")}
# Кнопки, на которые отвечает сам бот: строка forms: mod helper. Анкеты лежат в cloudflare/forms.js и rooms.js.
FORMS = {"mod": (1, "🛡️", "Модератор", "Moderator"), "helper": (1, "🤝", "Хелпер", "Helper"), "creator": (1, "🎥", "Контент-мейкер или стример", "Creator or streamer"),
         "report": (4, "🛟", "Написать обращение", "Send a report"), "room": (3, "🚪", "Создать комнату", "Create a room"), "nick": (3, "🏷️", "Указать ник", "Add my username"),
         "seek": (1, "🔎", "Найти игрока", "Find a player"), "me": (2, "🔒", "Настройки поиска", "Search settings")}
HEAD = re.compile(r"^((?:[^\w\s*]+ )?)\*\*([^*\n.]+?):?\*\*$")   # строка целиком жирная: это заголовок раздела


def is_card(m: dict) -> bool:
    return bool(m.get("flags", 0) & CARD)


def card(title: str, text: str, color: int, image: str | None, rows: list) -> dict:
    """rows: ряды кнопок Discord. image: имя приложенного файла."""
    parts = [p for p in re.split(r"\n{2,}", text.strip()) if p.strip()]
    heads = sum(bool(HEAD.match(p.split("\n")[0])) for p in parts)
    body, block = [], ["## " + title]
    for p in parts:
        first, _, rest = p.partition("\n")
        g = HEAD.match(first)
        if g and heads <= 5:   # мало разделов: у каждого свой заголовок и черта сверху
            body.append("\n".join(block))
            block = [f"### {g[1]}{g[2]}" + ("\n" + rest if rest else "")]
        else:
            block.append(("" if len(block) == 1 and block[0].startswith("## ") else "\n") + p)
    body.append("\n".join(block))
    inside = [{"type": 12, "items": [{"media": {"url": "attachment://" + image}}]}] if image else []
    for i, x in enumerate(body):
        inside += ([{"type": 14, "divider": True, "spacing": 1}] if i else []) + [{"type": 10, "content": x}]
    if rows:
        inside += [{"type": 14, "divider": False, "spacing": 1}] + rows
    if len(title) + len(text) > 3800:
        raise TextError(f"Текст «{title}» слишком длинный для карточки: больше 3800 знаков")
    return {"flags": CARD, "components": [{"type": 17, "accent_color": color, "components": inside}]}


def as_card(msg: dict, jumps=()) -> dict:
    """Готовое сообщение с постом превращает в карточку. Служебные тексты на двух языках сюда не попадают."""
    e = next(x for x in msg["embeds"] if x.get("title"))
    links = [{"type": 2, "style": 5, "label": n, "emoji": {"name": i}, "url": u} for n, i, u in jumps]
    rows = msg.get("components", []) + [{"type": 1, "components": links[i:i + 5]} for i in range(0, len(links), 5)]
    out = card(e["title"], e["description"], e["color"], (msg.get("attachments") or [{}])[0].get("filename"), rows)
    return {**{k: v for k, v in msg.items() if k in ("allowed_mentions", "attachments", "_files")}, **out}


def uncard(m: dict) -> dict:
    """Карточка обратно в заголовок, текст, цвет, картинку и ряды кнопок."""
    box = next((c for c in m.get("components") or [] if c["type"] == 17), {"components": m.get("components") or []})
    texts = [c["content"] for c in box["components"] if c["type"] == 10]
    first, _, rest = (texts or [""])[0].partition("\n")
    title = first[3:] if first.startswith("## ") else ""
    parts = [x for x in [rest.strip("\n") if title else (texts or [""])[0], *texts[1:]] if x]
    text = "\n\n".join(re.sub(r"^### ((?:[^\w\s*]+ )?)(.+)", r"\1**\2**", x) for x in parts)
    media = next((c["items"][0]["media"] for c in box["components"] if c["type"] == 12), None)
    return {"title": title, "text": text, "color": box.get("accent_color"), "image": media and media["url"],
            "rows": [{"type": 1, "components": [{k: b[k] for k in ("type", "style", "label", "emoji", "url", "custom_id", "placeholder", "options") if b.get(k) is not None} for b in c["components"]]}
                     for c in box["components"] if c["type"] == 1]}


def fingerprint(msg: dict) -> str:
    h = hashlib.sha256(json.dumps({k: v for k, v in msg.items() if k != "_files"}, sort_keys=True,
                                  ensure_ascii=False).encode())
    for path in msg.get("_files", []):
        with open(path, "rb") as f:
            h.update(f.read())
    return h.hexdigest()[:20]
