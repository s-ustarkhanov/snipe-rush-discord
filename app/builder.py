"""Создаёт каналы, роли, правила и тексты. Можно запускать сколько угодно раз:
готовое не дублируется, чужое не меняется и не удаляется."""
from __future__ import annotations

import base64
import hashlib
import os

import store
from content import ROOT, Doc, Settings, TextError, Texts, fingerprint, is_card, uncard
from discord_api import Api, ApiError, Unclear, explain

REASON = "Server setup script"

BIT = {n: 1 << b for n, b in dict(
    CREATE_INSTANT_INVITE=0, KICK_MEMBERS=1, BAN_MEMBERS=2, ADMINISTRATOR=3, MANAGE_CHANNELS=4, MANAGE_GUILD=5,
    ADD_REACTIONS=6, VIEW_AUDIT_LOG=7, STREAM=9, VIEW_CHANNEL=10, SEND_MESSAGES=11, SEND_TTS_MESSAGES=12, MANAGE_MESSAGES=13,
    EMBED_LINKS=14, ATTACH_FILES=15, READ_MESSAGE_HISTORY=16, MENTION_EVERYONE=17, MUTE_MEMBERS=22, MOVE_MEMBERS=24, MANAGE_NICKNAMES=27,
    MANAGE_ROLES=28, MANAGE_WEBHOOKS=29, MANAGE_EVENTS=33, MANAGE_THREADS=34, CREATE_PUBLIC_THREADS=35, CREATE_PRIVATE_THREADS=36,
    SEND_MESSAGES_IN_THREADS=38, MODERATE_MEMBERS=40, CREATE_EVENTS=44, SEND_POLLS=49, USE_EXTERNAL_APPS=50, PIN_MESSAGES=51,
    BYPASS_SLOWMODE=52).items()}


def bits(*names) -> int:
    return sum(BIT[n] for n in names)


# Банит только старший модератор: бан труднее всего исправить, поэтому обычный модератор даёт тайм-аут и зовёт старшего.
MOD = bits("KICK_MEMBERS", "VIEW_AUDIT_LOG", "MANAGE_MESSAGES", "MANAGE_NICKNAMES", "MANAGE_THREADS",
           "MODERATE_MEMBERS", "PIN_MESSAGES", "BYPASS_SLOWMODE", "MUTE_MEMBERS", "MOVE_MEMBERS", "STREAM")
HEADMOD = MOD | bits("BAN_MEMBERS")
# Администратор ведёт сервер день за днём, но настройки, каналы и роли не трогает: так никто не раздаст власть друзьям.
ADMIN = HEADMOD | bits("MANAGE_EVENTS", "CREATE_EVENTS", "MENTION_EVERYONE")
# Чего обычным участникам нельзя: звать всех через @everyone, плодить ветки, вставлять чужие приложения.
EVERYONE_OFF = bits("MENTION_EVERYONE", "CREATE_PUBLIC_THREADS", "CREATE_PRIVATE_THREADS", "SEND_TTS_MESSAGES",
                    "USE_EXTERNAL_APPS")
BOT = bits("ADD_REACTIONS", "VIEW_CHANNEL", "SEND_MESSAGES", "EMBED_LINKS", "READ_MESSAGE_HISTORY", "MENTION_EVERYONE", "SEND_POLLS",
           "MANAGE_THREADS")

ROLES = [  # ключ, название, цвет, отдельно в списке, можно упоминать всем, права. Названия на английском: роли видят все.
    ("dev", "👑 Developer", 0xFFB43C, True, False, 0),
    ("admin", "🔱 Administrator", 0xFF5C5C, True, False, ADMIN),
    ("headmod", "⚔️ Head Moderator", 0x2FA36B, True, False, HEADMOD),
    ("mod", "🛡️ Moderator", 0x4CC38A, True, False, MOD),
    ("helper", "🤝 Helper", 0x5BC8FF, True, False, 0),
    ("crew-ru", "Team RU", 0, False, False, 0),   # пускают в закрытую папку своей команды, власти не дают
    ("crew-en", "Team EN", 0, False, False, 0),
    ("vip", "💎 VIP", 0x7DE3FF, True, False, 0),
    ("clip", "🎬 Clip of the Week", 0xFF7A3C, True, False, 0),
    ("winner", "🥇 Winner", 0xF1C40F, True, False, 0),
    ("youtuber", "▶️ YouTuber", 0xFF4040, True, False, 0),
    ("streamer", "🔴 Streamer", 0x9B6BFF, True, False, 0),
    ("creator", "🎥 Creator", 0xE05CB0, True, False, 0),
    *[(f"color-{k}", f"🎨 {n}", c, False, False, 0) for k, n, c in (   # цвет ника, выбирают бустеры
        ("red", "Red", 0xFF5252), ("orange", "Orange", 0xFF9A3D), ("yellow", "Yellow", 0xFFD93D), ("green", "Green", 0x4BE38A),
        ("blue", "Blue", 0x4DA6FF), ("violet", "Violet", 0xB57BFF))],
    ("tester", "🧪 Tester", 0x5BC8FF, False, False, 0),
    ("lvl3", "🌟 Legend", 0xFFD84D, True, False, 0),
    ("lvl2", "🔥 Ace", 0xFF5A5A, False, False, 0),
    ("lvl1", "🎯 Sharpshooter", 0xB07CFF, False, False, 0),
    ("lang-ru", "Русский", 0, False, False, 0),
    ("lang-en", "English", 0, False, False, 0),
    ("news", "🔔 News", 0, False, False, 0),
    ("events", "🏆 Events", 0, False, False, 0),
    ("play", "🎮 LFG", 0, False, True, 0),
    ("m-ffa", "🔫 FFA & Gun Game", 0, False, False, 0),
    ("m-duel", "⚔️ Duels", 0, False, False, 0),
    ("m-team", "👥 Team 5v5", 0, False, False, 0),
    ("m-flag", "🚩 Capture the Flag", 0, False, False, 0),
    ("mobile", "📱 Mobile", 0, False, False, 0),
    ("pc", "💻 PC", 0, False, False, 0),
    ("console", "🕹️ Console", 0, False, False, 0),
]

TEXT, VOICE, CATEGORY, NEWS, FORUM = 0, 2, 4, 5, 15
# Каналы каждой языковой папки: ключ, название по-русски, по-английски, тип, доступ, медленный режим в секундах.
# Новости выходят в обеих папках, но каждая зовёт только роль своего языка, поэтому вторая папка не мешает.
PER_LANG = [
    ("news", "📢・новости", "📢・news", NEWS, "read", 0),
    ("updates", "🛠️・обновления", "🛠️・updates", NEWS, "read", 0),
    ("about", "🎮・об-игре", "🎮・about", TEXT, "read", 0),
    ("links", "🔗・ссылки", "🔗・links", TEXT, "read", 0),
    ("contests", "🏆・конкурсы", "🏆・contests", TEXT, "read", 0),
    ("entries", "🏅・работы", "🏅・entries", FORUM, "open", 60),
    ("chat", "💬・чат", "💬・general", TEXT, "open", 3),
    ("lfg", "🎯・поиск-команды", "🎯・look-for-team", TEXT, "open", 120),
    ("clips", "📸・клипы", "📸・clips", TEXT, "open", 30),
    ("art", "🎨・арт-и-мемы", "🎨・art-and-memes", TEXT, "open", 30),
    ("bugs", "🐞・баги", "🐞・bugs", FORUM, "open", 60),
    ("ideas", "💡・идеи", "💡・ideas", FORUM, "open", 60),
    ("help", "🛟・жалобы", "🛟・help", TEXT, "forms", 0),
    ("team", "📋・набор-в-команду", "📋・join-the-team", TEXT, "secret", 0),
    ("boosts", "💜・бусты", "💜・boosts", TEXT, "read", 0),
    ("rooms", "🚪・создать-комнату", "🚪・create-a-room", TEXT, "read", 0),
    ("lounge", "🎙️ Общалка", "🎙️ Lounge", VOICE, "open", 0),
    ("voice", "🔊 Отряд", "🔊 Squad", VOICE, "open", 0),
]
SEATS = {"lounge": 20, "voice": 5, "crewvoice": 20}
# ключ, название, тип, категория, доступ, медленный режим
CHANNELS = [
    ("cat-info", "🎯 SNIPE RUSH", CATEGORY, None, "open", 0),
    ("start", "👋・start", TEXT, "cat-info", "read", 0),
    ("nick", "🏷️・roblox-nick", TEXT, "cat-info", "open", 30),
    ("booster", "💜・booster-lounge", TEXT, "cat-info", "booster", 0),   # появится у людей с первым бустом
]
for _n, _lang, _title in ((2, "en", "ENGLISH"), (1, "ru", "РУССКИЙ")):   # английский основной
    CHANNELS.append((f"cat.{_lang}", _title, CATEGORY, None, "open", 0))
    if _lang == "ru":   # общий start только на английском, русское приветствие живёт в своей папке
        CHANNELS.append(("start.ru", "👋・старт", TEXT, "cat.ru", "read", 0))
    CHANNELS += [(f"{c[0]}.{_lang}", c[_n], c[3], f"cat.{_lang}", c[4], c[5]) for c in PER_LANG]
CHANNELS += [
    ("cat-staff", "🔒 STAFF", CATEGORY, None, "staff", 0),
    ("staff", "🔒・staff", TEXT, "cat-staff", "staff", 0),
    ("prizes", "🎁・prizes", TEXT, "cat-staff", "staff", 0),
    ("modlog", "🚨・automod-log", TEXT, "cat-staff", "log", 0),
    ("bot-data", "🤖・bot-data", TEXT, "cat-staff", "bot", 0),   # память бота и посты по расписанию
]
# Своя закрытая папка у каждой администрации: русской и английской.
for _lang, _folder, _chat, _voice in (("ru", "🤝 КОМАНДА", "🤝・чат-команды", "🎙️ Голосовая команды"), ("en", "🤝 TEAM", "🤝・team-chat", "🎙️ Team voice")):
    CHANNELS += [(f"cat-crew.{_lang}", _folder, CATEGORY, None, f"crew.{_lang}", 0), (f"crew.{_lang}", _chat, TEXT, f"cat-crew.{_lang}", f"crew.{_lang}", 0),
                 (f"crewvoice.{_lang}", _voice, VOICE, f"cat-crew.{_lang}", f"crew.{_lang}", 0)]
CLOSED = ("staff", "log", "bot", "crew.ru", "crew.en", "booster")   # обычные участники этого не видят
_TAGS = {  # по-русски, по-английски, эмодзи, ставит только команда
    "entries": [("Клип", "Clip", "🎬", False), ("Арт", "Art", "🎨", False), ("Карта", "Map", "🗺️", False),
                ("Победитель", "Winner", "🥇", True)],
    "bugs": [("Телефон", "Mobile", "📱", False), ("ПК", "PC", "💻", False), ("Консоль", "Console", "🎮", False),
             ("Принят", "Confirmed", "✅", True), ("Исправлен", "Fixed", "🎉", True)],
    "ideas": [("Карта", "Map", "🗺️", False), ("Режим", "Mode", "🎲", False), ("Оружие", "Weapon", "🔫", False),
              ("Скин", "Skin", "🎨", False), ("В планах", "Planned", "📌", True), ("Готово", "Done", "🎉", True)],
}
TAGS = {f"{k}.{lang}": [(t[n], t[2], t[3]) for t in v] for k, v in _TAGS.items() for n, lang in ((0, "ru"), (1, "en"))}

SCAM = ["*discord.gg/*", "*discord.com/invite/*", "*discordapp.com/invite/*", "*dsc.gg/*", "*free robux*", "*robux generator*",
        "*robux giveaway*", "*cheap robux*", "*selling robux*", "*sell robux*", "*free nitro*", "*nitro for free*", "*nitro giveaway*",
        "*selling account*", "*selling my account*", "*бесплатные робукс*", "*раздача робукс*", "*раздаю робукс*", "*дешевые робукс*",
        "*дешёвые робукс*", "*продам робукс*", "*бесплатный нитро*", "*бесплатное нитро*", "*раздача нитро*", "*продам аккаунт*",
        "*продаю аккаунт*", "*куплю аккаунт*", "*t.me/*", "*telegram.me/*", "*wa.me/*", "*chat.whatsapp.com/*"]
# Поддельные сайты и ссылки-ловушки: так пишут взломанные аккаунты, поэтому вместе с блокировкой тайм-аут на день.
TRAPS = ["*grabify.*", "*iplogger.*", "*ipgrabber*", "*2no.co/*", "*yip.su/*", "*blasze.*", "*steamcommunlty*", "*steamcomminuty*",
         "*steamcornmunity*", "*onlyfans.com*", "*18+ leaks*", "*teen leaks*", "*crypto casino*", "*withdraw your bonus*"]
TRAP_RX = [r"(?i)\b(?:dlsc[o0]r[dcl]|disc[o0]rcl|discorb|dicsord|discrod|d1sc[o0]rd)[\w-]*\.[a-z]{2,8}\b",
           r"(?i)\bdisc[o0]rd[\w-]*(?:nitro|gift|app|promo|free|drop)[\w-]*\.(?:com|ru|xyz|click|link|site|online|shop|top|info)\b",
           r"(?i)\br[o0]bl[o0]x\.(?:ru|xyz|gg|fr|tg|ps|cm|et|ml|ly|link|click|site|com\.[a-z]{2,4})\b",
           r"(?i)\b(?:r[o0]bux|rblx|rbx|r[o0]bl[o0]x)-[\w-]+\.[a-z]{2,8}\b"]
# Возраст до 13: сообщение не выходит, а команда узнаёт и решает. Discord таким аккаунтам не разрешает.
AGE_RX = [r"(?i)\b(?:i'?m|i am|im)\s+(?:only\s+)?(?:[5-9]|1[0-2])\s*(?:years?\b|y/?o\b|yrs?\b|[.!,)]|$)",
          r"(?i)(?:^|\s)мне\s+(?:всего\s+|только\s+)?(?:[5-9]|1[0-2])(?:\s+(?:лет|год)|\s*[.!,)]|\s*$)"]
PRIVATE = ["*send nudes*", "*send me nudes*", "*send pics of you*", "*скинь нюдс*", "*скинь свои фото*", "*скинь интимк*"]
PRIVATE_RX = [r"\+\d[\d\s()-]{8,}\d", r"(?i)\b[\w.+-]+@[\w-]+\.(?:com|ru|net|org|ua|az|kz|by|de|fr|uk|es|pl|me)\b"]
# Ники, с которыми писать нельзя, пока не сменят: выдают себя за команду или рекламируют.
NAMES = ["*discord.gg*", "*free nitro*", "*free robux*", "*t.me/*", "*snipe rush admin*", "*snipe rush staff*", "*snipe rush support*",
         "*snipe rush mod*", "*snipe rush owner*", "*discord support*", "*discord staff*", "*discord moderator*", "*roblox support*",
         "*roblox staff*", "*roblox admin*", "nigger*", "*hitler*"]
SWEAR = ["хуй*", "хуё*", "хуе*", "хуя*", "хуи*", "нахуй*", "похуй*", "похую", "нахуя*", "охуе*", "охуи*", "хуйн*",
         "пизд*", "*пизде*", "*пизди*", "распизд*", "спизд*", "бля", "блять", "бляд*", "блядь", "ебан*", "ёбан*",
         "ебат*", "ебал*", "ебуч*", "ебла*", "еби*", "ёб", "ёбн*", "заеб*", "заёб*", "выеб*", "уеб*", "уёб*",
         "наеб*", "наёб*", "отъеб*", "разъеб*", "долбоеб*", "долбоёб*", "мудак*", "мудил*", "мудозвон*",
         "пидор*", "пидар*", "педик", "педики", "гандон*", "шлюх*", "шалав*", "сука", "суки", "сучка*", "чурка", "чурки",
         "хач", "хачи", "жид", "жиды", "нигер", "нигеры", "даун", "дауны", "сдохни"]

STICKERS = {"gg": ("GG!", "handshake"), "one-shot": ("ONE SHOT", "dart"), "king": ("TOO EASY", "sunglasses"), "rush": ("RUSH!", "zap"),
            "nice": ("NICE!", "fire")}


def norm(name: str) -> str:
    return name.replace("\ufe0f", "").replace("・", "").casefold().strip()   # «📢・news» и «📢news» одно и то же


class Builder:
    def __init__(self, api: Api, guild_id: str, st: Settings, say=print, restore=False, new_icon=False):
        self.api, self.gid, self.st, self.say, self.restore = api, guild_id, st, say, restore
        self.new_icon = new_icon   # человек разрешил заменить свою иконку
        self.texts = Texts(st)
        self.topics = self.texts.topics()
        self.state = store.read(guild_id)
        for k in ("channels", "roles", "messages", "automod", "once", "posts"):
            self.state.setdefault(k, {})
        self.notes = []   # что осталось сделать человеку
        if "crew" in self.state["channels"]:   # раньше чат команды был один, теперь это чат английской
            self.state["channels"].setdefault("crew.en", self.state["channels"].pop("crew"))

    def save(self):
        store.write(self.gid, self.state)

    # ------------------------------------------------------------ проверки

    def check_texts(self):
        """До первого обращения к серверу: опечатка в файле не должна оставить его наполовину готовым."""
        for _, _, doc, _, lang in self.texts.info():
            self.texts.info_message(doc, {"guild": "1"}, lang=lang)
        for doc in self.texts.posts():
            for lang in self.st.langs:
                self.texts.message(doc, {}, lang=lang)
        sample = dict.fromkeys(("prize", "prize_en", "deadline", "contest", "contest_en", "winners", "visits",
                                "visits_en", "author", "clip"), "0")
        extra = [self.texts._common(n) for n in ("contest-results", "milestone", "clip-week")]
        folder = os.path.join(self.st.dir, "contests")
        extra += [os.path.join(folder, f) for f in os.listdir(folder)] if os.path.isdir(folder) else []
        for path in extra:
            if path.endswith(".txt") and os.path.exists(path):
                for lang in self.st.langs:
                    self.texts.message(Doc(path), {}, None, sample, lang)
        for k in self.topics:
            self.texts.fill(self.topics[k], {}, lang=k.partition('.')[2] or 'ru')

    def load(self):
        self.me = self.api.get("/users/@me")
        self.state["bot"] = self.me["id"]
        self.guild = self.api.get(f"/guilds/{self.gid}")
        self.state["guild"] = self.gid
        self.live = {c["id"]: c for c in self.api.get(f"/guilds/{self.gid}/channels")}
        self.live_roles = {r["id"]: r for r in self.guild["roles"]}
        member = self.api.get(f"/guilds/{self.gid}/members/{self.me['id']}")
        self.bot_roles = member["roles"]
        perms = int(self.live_roles[self.gid]["permissions"])
        for r in self.bot_roles:
            perms |= int(self.live_roles[r]["permissions"])
        return bool(perms & BIT["ADMINISTRATOR"])

    # ------------------------------------------------------------ создание без дублей

    def _create(self, path, body, refind):
        """POST, который после обрыва связи сначала смотрит, не создалось ли уже."""
        for _ in range(4):
            try:
                return self.api.post(path, body, REASON)
            except Unclear:
                found = refind()
                if found:
                    return found
        raise Unclear()

    def roles(self):
        def find(name):
            for r in self.api.get(f"/guilds/{self.gid}/roles"):
                self.live_roles[r["id"]] = r
            return next((r for r in self.live_roles.values() if norm(r["name"]) == norm(name)
                         and not r.get("managed")), None)

        for key, name, color, hoist, mention, perms in ROLES:
            rid = self.state["roles"].get(key)
            if rid in self.live_roles:
                continue
            if rid and not self.restore:
                self.say(f"  • роль «{name}» удалена вручную, не возвращаю")
                continue
            r = find(name)
            if r and key == "mod" and int(r["permissions"]) & ~MOD:
                self.notes.append(f"Роль «{name}» уже была на сервере, и прав у неё больше, чем нужно модератору. "
                                  "Проверь её в настройках сервера.")
            if not r:
                r = self._create(f"/guilds/{self.gid}/roles", {
                    "name": name, "permissions": str(perms), "color": color, "hoist": hoist, "mentionable": mention,
                }, lambda: find(name))
                self.say(f"  + роль «{name}»")
            self.live_roles[r["id"]] = r
            self.state["roles"][key] = r["id"]
            self.save()

    def crew(self, *keys) -> list:
        return [i for i in (self.state["roles"].get(k) for k in keys) if i in self.live_roles]

    def under(self, top: str, key: str) -> bool:
        """Роль встаёт сразу под другой, а те, что были между ними, сдвигаются на место ниже."""
        a, b = self.crew(top), self.crew(key)
        if not a or not b:
            return False
        at, now = self.live_roles[a[0]]["position"], self.live_roles[b[0]]["position"]
        between = [r for r in self.live_roles.values() if now < r["position"] < at]
        if now >= at or not between:
            return False
        rows = self.api.patch(f"/guilds/{self.gid}/roles", [{"id": r["id"], "position": max(1, r["position"] - 1)} for r in between]
                              + [{"id": b[0], "position": at - 1}], REASON)
        self.live_roles = {r["id"]: r for r in rows}
        return True

    def team(self):
        """Права и порядок ролей команды и доступ к закрытым каналам. Роль 👑 Developer не трогает."""
        base = f"/guilds/{self.gid}/roles"
        self.live_roles = {r["id"]: r for r in self.api.get(base)}   # новые роли сдвинули остальные
        ev = int(self.live_roles[self.gid]["permissions"])
        # Показ экрана открыт всем: так решил владелец. Включаем один раз, дальше его можно выключить руками.
        want = ev & ~EVERYONE_OFF | (0 if self.state["once"].get("stream") else BIT["STREAM"])
        if ev != want:
            self.live_roles[self.gid] = self.api.patch(f"{base}/{self.gid}", {"permissions": str(want)}, REASON)
            self.say("  ~ права всех участников")
        self.state["once"]["stream"] = True
        self.save()
        for key, want in (("admin", ADMIN), ("headmod", HEADMOD), ("mod", MOD), ("helper", 0), ("creator", 0), ("vip", 0)):
            for rid in self.crew(key):
                if int(self.live_roles[rid]["permissions"]) != want:
                    r = self.live_roles[rid] = self.api.patch(f"{base}/{rid}", {"permissions": str(want)}, REASON)
                    self.say(f"  ~ права роли «{r['name']}»")
        if not self.guild.get("premium_progress_bar_enabled"):
            self.guild = self.api.patch(f"/guilds/{self.gid}", {"premium_progress_bar_enabled": True}, REASON)
            self.say("  + полоска бустов в списке каналов")
        # Кто под кем: цвет ника берётся от верхней роли, поэтому цвета бустеров стоят выше остальных ярких ролей.
        line = ["mod", "helper", *(k for k, *_ in ROLES if k.startswith("color-")), "youtuber", "streamer", "creator", "vip"]
        moved = [self.under(a, b) for a, b in [("dev", "admin")] + list(zip(line, line[1:]))]
        if any(moved):
            self.say("  ~ порядок ролей")
        for key, _, _, _, access, _ in CHANNELS:
            c = self.live.get(self.state["channels"].get(key))
            if c and access in CLOSED[:2] + CLOSED[3:] + ("forms", "secret"):
                have = {o["id"]: (int(o["allow"]), int(o["deny"])) for o in c.get("permission_overwrites", [])}
                want = {o["id"] for o in self.overwrites(access)}
                for rid in self.crew("mod", "helper"):   # раньше модераторов пускали во все служебные каналы
                    if access in CLOSED and rid in have and rid not in want:
                        self.api.call("DELETE", f"/channels/{c['id']}/permissions/{rid}", reason=REASON)
                        self.say(f"  ~ доступ к «{c['name']}»")
                for o in self.overwrites(access):   # чужие права в канале остаются
                    if have.get(o["id"]) != (int(o["allow"]), int(o["deny"])):
                        self.api.put(f"/channels/{c['id']}/permissions/{o['id']}", {k: int(o[k]) for k in ("type", "allow", "deny")}, REASON)
                        self.say(f"  ~ доступ к «{c['name']}»")

    def overwrites(self, access):
        ev = {"id": self.gid, "type": 0, "allow": 0, "deny": 0}
        out = [ev]
        # Права самого бота прописаны в каналах, чтобы посты выходили и после снятия «Администратора».
        out.append({"id": self.me["id"], "type": 1, "allow": BOT, "deny": 0})
        if access == "read":
            ev["deny"] = bits("SEND_MESSAGES", "SEND_MESSAGES_IN_THREADS", "CREATE_PUBLIC_THREADS",
                              "CREATE_PRIVATE_THREADS")
        elif access in ("forms", "secret"):   # пишут через кнопку с анкетой, а ветку для разговора делает бот
            ev["deny"] = bits("SEND_MESSAGES", "CREATE_PUBLIC_THREADS", "CREATE_PRIVATE_THREADS")
            ev["allow"] = bits("SEND_MESSAGES_IN_THREADS")
            if access == "secret":   # заявки и жалобы на команду видит только владелец
                out += [{"id": r, "type": 0, "allow": 0, "deny": bits("MANAGE_THREADS")} for r in self.crew("admin", "headmod", "mod")]
        elif access == "bot":   # видят только владелец и администраторы
            ev["deny"] = bits("VIEW_CHANNEL")
        elif access in CLOSED:
            ev["deny"] = bits("VIEW_CHANNEL")
            out += [{"id": r, "type": 0, "deny": 0, "allow": bits(
                "VIEW_CHANNEL", "SEND_MESSAGES", "READ_MESSAGE_HISTORY", "EMBED_LINKS", "ATTACH_FILES")}
                for r in self.crew("dev", "admin", "headmod", *({"staff": [], "log": ["mod"], "booster": ["mod"]}[access] if "." not in access else [access.replace(".", "-")]))
                + [r["id"] for r in self.live_roles.values() if access == "booster" and "premium_subscriber" in (r.get("tags") or {})]]
        return [dict(o, allow=str(o["allow"]), deny=str(o["deny"])) for o in out]

    def channel(self, key):
        i, (_, name, typ, parent, access, slow) = next((i, c) for i, c in enumerate(CHANNELS) if c[0] == key)
        lang = key.partition(".")[2]
        if lang and lang not in self.st.langs or key == "start.ru" and not self.st.english or key.partition(".")[0] in ("voice", "lounge", "rooms", "crewvoice") and not self.st.voice:
            return
        cid = self.state["channels"].get(key)
        if cid in self.live:
            return
        if cid and not self.restore:
            self.say(f"  • канал «{name}» удалён вручную, не возвращаю")
            return
        kinds = {TEXT: (TEXT,), NEWS: (NEWS, TEXT), FORUM: (FORUM, TEXT), CATEGORY: (CATEGORY,), VOICE: (VOICE,)}[typ]

        def find():
            self.live = {c["id"]: c for c in self.api.get(f"/guilds/{self.gid}/channels")}
            return next((c for c in self.live.values() if norm(c["name"]) == norm(name) and c["type"] in kinds), None)

        c = find()
        if c and access in CLOSED and not self._hidden(c):
            raise TextError(f"На сервере уже есть канал «{name}», и его видят все. Переименуй его или закрой, "
                            "а потом запусти ещё раз: туда пойдут служебные сообщения.")
        if not c:
            topic = self.texts.fill(self.topics.get(key, ""), self.state, lang=lang or self.st.langs[0])
            body = {"name": name, "type": typ, "position": i, "permission_overwrites": self.overwrites(access)}
            pid = self.state["channels"].get(parent)
            if pid in self.live:
                body["parent_id"] = pid
            if typ == VOICE:
                body["user_limit"] = SEATS.get(key.partition(".")[0], 5)
            elif typ != CATEGORY:
                body["topic"] = topic[:4096 if typ == FORUM else 1024]
            if slow:
                body["rate_limit_per_user"] = slow
            if typ == FORUM:
                body.update(available_tags=[{"name": n, "emoji_name": e, "moderated": m} for n, e, m in TAGS[key]],
                            default_reaction_emoji={"emoji_name": "👍"}, default_auto_archive_duration=10080,
                            default_sort_order=0, default_forum_layout=1)
            elif key.startswith("help."):
                body["default_auto_archive_duration"] = 10080
            try:
                c = self._create(f"/guilds/{self.gid}/channels", body, find)
            except ApiError as e:
                if typ not in (NEWS, FORUM) or e.status != 400:
                    raise
                # Сервер не «Сообщество»: форумы и каналы новостей могут быть недоступны, берём обычный канал.
                for k in ("available_tags", "default_reaction_emoji", "default_sort_order", "default_forum_layout",
                          "default_auto_archive_duration"):
                    body.pop(k, None)
                body.update(type=TEXT, topic=topic[:1024])
                c = self._create(f"/guilds/{self.gid}/channels", body, find)
                self.notes.append(f"Канал «{name}» создан обычным: Discord не дал сделать его "
                                  f"{'форумом' if typ == FORUM else 'каналом новостей'}.")
            self.say(f"  + {'раздел' if typ == CATEGORY else 'канал'} «{name}»")
        self.live[c["id"]] = c
        self.state["channels"][key] = c["id"]
        self.save()

    def _hidden(self, c) -> bool:
        return any(o["id"] == self.gid and int(o["deny"]) & BIT["VIEW_CHANNEL"]
                   for o in c.get("permission_overwrites", []))

    # ------------------------------------------------------------ настройки сервера, один раз

    def settings(self):
        ch, once = self.state["channels"], self.state["once"]
        g = self.guild
        if not once.get("safety"):
            ev = int(self.live_roles[self.gid]["permissions"])
            if ev & EVERYONE_OFF:
                self.api.patch(f"/guilds/{self.gid}/roles/{self.gid}", {"permissions": str(ev & ~EVERYONE_OFF)}, REASON)
            body = {"verification_level": max(2, g.get("verification_level", 0)), "explicit_content_filter": 2,
                    "default_message_notifications": 1, "preferred_locale": "en-US" if self.st.english else "ru"}
            if ch.get("nick") in self.live:   # здесь бот видит, кто зашёл и ещё не написал ник
                body["system_channel_id"] = ch["nick"]
                body["system_channel_flags"] = 1 << 2  # приветствия оставить, советы по настройке убрать
            self.api.patch(f"/guilds/{self.gid}", body, REASON)
            once["safety"] = True
            self.save()
            self.say("  + проверка почты, фильтр картинок, приветствия")
        if "COMMUNITY" not in g["features"]:
            if not (ch.get("start") in self.live and ch.get("staff") in self.live):
                return
            try:
                self.guild = self.api.patch(f"/guilds/{self.gid}", {
                    "features": sorted(set(g["features"]) | {"COMMUNITY"}), "rules_channel_id": ch["start"],
                    "public_updates_channel_id": ch["staff"], "safety_alerts_channel_id": ch["modlog"]
                    if ch.get("modlog") in self.live else ch["staff"],
                    "description": f"{self.st.game}: Roblox"[:300]}, REASON)
                self.say("  + режим «Сообщество»")
            except ApiError as e:
                self.notes.append("Не включился режим «Сообщество». Включи его сам: Настройки сервера → Включить "
                                  f"сообщество, потом запусти файл ещё раз. ({explain(e)})")

    def look(self):
        """Картинки сервера и бота из папки look. Поставленное человеком не меняет, пока он сам не согласится."""
        g, feats = self.guild, self.guild["features"]
        done = self.state.setdefault("look", {})
        rows = [("icon", "icon.png", "иконка сервера", g, True),
                ("banner", "server-banner.jpg", "баннер сервера", g, "BANNER" in feats),
                ("splash", "invite.jpg", "фон приглашения", g, "INVITE_SPLASH" in feats),
                ("avatar", "bot.png", "аватар бота", self.me, True),
                ("banner", "bot-banner.jpg", "обложка профиля бота", self.me, True)]
        for field, name, label, owner, allowed in rows:
            path = os.path.join(ROOT, "look", name)
            if not allowed or not os.path.exists(path):
                continue
            with open(path, "rb") as f:
                raw = f.read()
            h, live, old = hashlib.sha256(raw).hexdigest()[:20], owner.get(field), done.get(name)
            if live and not (old and old["live"] == live and old["file"] != h) \
                    and not (name == "icon.png" and self.new_icon and not (old and old["file"] == h)):
                continue
            if old and not live and not self.restore:
                continue  # человек убрал картинку сам
            kind = "png" if name.endswith(".png") else "jpeg"
            body = {field: f"data:image/{kind};base64," + base64.b64encode(raw).decode()}
            if owner is self.me:
                body["username"] = self.me["username"]  # без имени схема Discord запрос не принимает
            try:
                res = self.api.patch(f"/guilds/{self.gid}" if owner is g else "/users/@me", body,
                                     REASON if owner is g else None)
            except (ApiError, Unclear) as e:
                self.notes.append(f"Не поставилась картинка «{label}»: поставь её сам из файла look/{name}. ({explain(e)})")
                continue
            owner[field] = res.get(field)
            done[name] = {"file": h, "live": res.get(field)}
            self.save()
            self.say(f"  + {label}")

    def names(self):
        """Ровные названия каналов вида «📢・news». Переименованное человеком не трогает."""
        for key, name, typ, *_ in CHANNELS:
            c = self.live.get(self.state["channels"].get(key))
            if c and c["name"] != name and norm(c["name"]) == norm(name):
                c["name"] = self.api.patch(f"/channels/{c['id']}", {"name": name}, REASON)["name"]
                self.say(f"  ~ канал «{name}»")

    def pack(self):
        """Свои смайлики и стикеры из папки look. Удалённые человеком не возвращает."""
        done = self.state.setdefault("pack", [])
        for kind, path in (("emoji", "emojis"), ("stickers", "stickers")):
            folder = os.path.join(ROOT, "look", kind)
            files = sorted(f for f in os.listdir(folder) if f.endswith(".png")) if os.path.isdir(folder) else []
            todo = [f for f in files if f"{kind}/{f}" not in done]
            have = {x["name"] for x in self.api.get(f"/guilds/{self.gid}/{path}")} if todo else set()
            for f in todo:
                name, tags = STICKERS.get(f[:-4], (f[:-4], "dart"))
                with open(os.path.join(folder, f), "rb") as x:
                    raw = x.read()
                if name not in have:
                    body = {"name": name, "image": "data:image/png;base64," + base64.b64encode(raw).decode()} if kind == "emoji" else \
                        {"_form": {"name": name, "description": self.st.game, "tags": tags}, "_blobs": [(f, raw, "image/png")]}
                    try:
                        self._create(f"/guilds/{self.gid}/{path}", body, lambda: next(
                            (x for x in self.api.get(f"/guilds/{self.gid}/{path}") if x["name"] == name), None))
                    except ApiError as e:
                        self.notes.append(f"Не добавилось «{name}»: {explain(e)}")
                        if e.code in (30008, 30039):   # мест больше нет
                            break
                        continue
                    self.say(f"  + {'смайлик' if kind == 'emoji' else 'стикер'} «{name}»")
                done.append(f"{kind}/{f}")
                self.save()

    def owner(self):
        rid, oid = self.state["roles"].get("dev"), self.guild["owner_id"]
        if rid in self.live_roles and not self.state["once"].get("owner"):
            try:
                self.api.put(f"/guilds/{self.gid}/members/{oid}/roles/{rid}", None, REASON)
            except ApiError as e:
                self.notes.append(f"Не выдалась роль «Разработчик» владельцу: выдай её себе сам. ({explain(e)})")
                return
            self.state["once"]["owner"] = True
            self.save()

    # ------------------------------------------------------------ тексты

    def find_own(self, cid, title):
        for m in self.api.get(f"/channels/{cid}/messages?limit=100"):
            if m["author"]["id"] != self.me["id"]:
                continue
            if is_card(m) and uncard(m)["title"] == title or any(e.get("title") == title for e in m.get("embeds") or []) or \
                    (m.get("poll") and m["poll"]["question"].get("text") == title):
                return m
        return None

    def send(self, cid, msg, salt=""):
        """Отправляет один раз: после обрыва ищет своё сообщение в канале, прежде чем повторить."""
        title = self.texts.title(msg)
        nonce = hashlib.sha256((cid + salt + fingerprint(msg)).encode()).hexdigest()[:25]
        return self._create(f"/channels/{cid}/messages", dict(msg, nonce=nonce, enforce_nonce=True),
                            lambda: self.find_own(cid, title))

    def to_card(self, path, msg):
        """Правка карточки; обычный пост прежней версии сначала освобождаем от старых полей."""
        if is_card(self.api.get(path)):
            self.api.patch(path, msg)
            return
        self.api.patch(path, dict(msg, content=None, embeds=[]))

    def messages(self):
        for key, chan, doc, pin, lang in self.texts.info():
            cid = self.state["channels"].get(chan)
            if cid not in self.live:
                continue
            msg = self.texts.info_message(doc, self.state, lang)
            h, old = fingerprint(msg), self.state["messages"].get(key)
            if old and old["channel"] == cid:
                try:
                    self.api.get(f"/channels/{cid}/messages/{old['id']}")
                except ApiError as e:
                    if e.status != 404:
                        raise
                    if not self.restore:
                        self.say(f"  • текст «{doc.name}» удалён вручную, не возвращаю")
                        continue
                    old = None
            else:
                if old and key.startswith("crew-"):   # памятка переехала в чат своей команды, прежнюю копию бот убирает
                    try:
                        self.api.call("DELETE", f"/channels/{old['channel']}/messages/{old['id']}", reason=REASON)
                    except ApiError as e:
                        if e.status != 404:
                            raise
                old = None
            if old and old["hash"] == h:
                continue
            if not old:
                own = self.find_own(cid, self.texts.title(msg))
                old = own and {"id": own["id"], "pinned": own.get("pinned")}
            if old:
                self.to_card(f"/channels/{cid}/messages/{old['id']}", msg)
                mid = old["id"]
                self.say(f"  ~ текст «{doc.name}» обновлён")
            else:
                mid = self.send(cid, msg)["id"]
                self.say(f"  + текст «{doc.name}»")
            self.state["messages"][key] = {"id": mid, "channel": cid, "hash": h, "pinned": (old or {}).get("pinned")}
            self.save()
            if pin and not self.state["messages"][key]["pinned"]:
                self.api.put(f"/channels/{cid}/messages/pins/{mid}")
                self.state["messages"][key]["pinned"] = True
                self.save()

    # ------------------------------------------------------------ AutoMod

    def automod_specs(self):
        log = self.state["channels"].get("modlog")
        alert = [{"type": 2, "metadata": {"channel_id": log}}] if log in self.live else []

        def block(text):
            return {"type": 1, "metadata": {"custom_message": text}}

        exempt = self.crew("dev", "admin", "headmod", "mod")
        exempt += [r for r in self.bot_roles if self.live_roles[r].get("managed")]
        presets = [2, 3] + ([1] if self.st.block_swearing else [])
        specs = [
            ("scam", 1, "Приглашения и обман", {"keyword_filter": SCAM},
             [block("No invites or free Robux here · Приглашения на другие серверы и «бесплатные робуксы» запрещены")]
             + alert, True),
            ("traps", 1, "Поддельные сайты и ловушки", {"keyword_filter": TRAPS, "regex_patterns": TRAP_RX},
             [block("This link looks dangerous · Эта ссылка похожа на ловушку")] + alert
             + [{"type": 3, "metadata": {"duration_seconds": 86400}}], True),
            ("age", 1, "Пишет, что младше 13", {"regex_patterns": AGE_RX},
             [block("Please don't share your age here. Discord is for ages 13+ · Не пиши здесь свой возраст. Discord с 13 лет")] + alert, True),
            ("private", 1, "Личные данные", {"keyword_filter": PRIVATE, "regex_patterns": PRIVATE_RX},
             [block("Keep phone numbers, emails and photos private · Не публикуй телефон, почту и личные фото")] + alert, True),
            ("swear", 1, "Мат и оскорбления", {"keyword_filter": SWEAR},
             [block("Please keep it clean · Без мата, пожалуйста")], self.st.block_swearing),
            ("spam", 3, "Спам", {}, [block("This looks like spam · Похоже на спам")] + alert, True),
            ("preset", 4, "Оскорбления и взрослый контент", {"presets": presets},
             [block("Not allowed here · Такое здесь нельзя")] + alert, True),
            ("mentions", 5, "Массовые упоминания", {"mention_total_limit": 5, "mention_raid_protection_enabled": True},
             [block("Too many mentions · Слишком много упоминаний")] + alert
             + [{"type": 3, "metadata": {"duration_seconds": 600}}], True),
            ("names", 6, "Ники обманщиков", {"keyword_filter": NAMES}, [{"type": 4, "metadata": {}}] + alert, True),
        ]
        return [(k, {"name": n, "event_type": 2 if t == 6 else 1, "trigger_type": t, "trigger_metadata": m, "actions": a,
                     "enabled": on, "exempt_roles": exempt}) for k, t, n, m, a, on in specs]

    def automod(self):
        path = f"/guilds/{self.gid}/auto-moderation/rules"
        rules = self.api.get(path)
        for key, spec in self.automod_specs():
            old = self.state["automod"].get(key)
            h = fingerprint(spec)
            live = old and next((r for r in rules if r["id"] == old["id"]), None)
            if old and not live and not self.restore:
                continue
            if live:
                if old["hash"] != h:
                    self.api.patch(f"{path}/{old['id']}", {k: v for k, v in spec.items() if k != "trigger_type"}, REASON)
                    self.state["automod"][key]["hash"] = h
                    self.save()
                    self.say(f"  ~ автомодерация «{spec['name']}» обновлена")
                continue

            def find(spec=spec):
                return next((r for r in self.api.get(path) if r["name"] == spec["name"]
                             and r["trigger_type"] == spec["trigger_type"]), None)

            r = find()
            if not r and spec["trigger_type"] != 1 and any(x["trigger_type"] == spec["trigger_type"] for x in rules):
                self.say(f"  • «{spec['name']}»: такое правило на сервере уже есть, не трогаю")
                continue
            if not r and not spec["enabled"]:
                continue
            if not r:
                try:
                    r = self._create(path, spec, find)
                    self.say(f"  + автомодерация «{spec['name']}»")
                except ApiError as e:
                    self.notes.append(f"Не создалось правило «{spec['name']}»: {explain(e)}")
                    continue
            self.state["automod"][key] = {"id": r["id"], "hash": h}
            self.save()

    # ------------------------------------------------------------ знакомство и приглашение

    def onboarding(self):
        """При входе только два вопроса: язык и ник в Roblox. Остальное ждёт в разделе «Каналы и роли»."""
        ch, ro = self.state["channels"], self.state["roles"]
        path = f"/guilds/{self.gid}/onboarding"

        def options(rows):
            return [{"title": t, "description": d, "emoji_name": e, "role_ids": [ro[k]], "channel_ids": []}
                    for k, t, d, e in rows if ro.get(k) in self.live_roles]

        def folder(lang):
            return [ch[k] for k, _, t, p, *_ in CHANNELS if p == f"cat.{lang}" and ch.get(k) in self.live]

        langs = options([x for x in (("lang-en", "English", None, None), ("lang-ru", "Russian", None, None))
                         if x[0][5:] in self.st.langs])
        for o, lang in zip(langs, self.st.langs):
            o["channel_ids"] = folder(lang)
        if len(langs) == 2:
            langs.append({"title": "Both", "description": None, "emoji_name": None,
                          "role_ids": [i for o in langs for i in o["role_ids"]],
                          "channel_ids": [i for o in langs for i in o["channel_ids"]]})
        # Меню при входе только на английском, без пояснений: так решил владелец сервера.
        prompts = [{"title": "Choose your language", "single_select": True, "required": True, "options": langs}]
        if ch.get("nick") in self.live:   # вписать текст в вопросе Discord не даёт, поэтому ответ ведёт в канал
            prompts.append({"title": "What's your Roblox username?", "single_select": True, "options": [
                {"title": t, "description": None, "emoji_name": None, "role_ids": [], "channel_ids": [ch["nick"]]}
                for t in ("I'll type it in #roblox-nick", "Later")]})
        prompts += [
            {"title": "Team up?", "single_select": False, "in_onboarding": False,
             "options": options((("play", "Call me to play", "When people build a squad", "🎮"),))},
            {"title": "Which modes do you like?", "single_select": False, "in_onboarding": False,
             "options": options((("m-ffa", "FFA & Gun Game", "Every sniper for themselves", "🔫"),
                                 ("m-duel", "Duels", "1v1, 2v2, 3v3", "⚔️"),
                                 ("m-team", "Team 5v5", "First to 60 kills", "👥"),
                                 ("m-flag", "Capture the Flag", "Three flags to win", "🚩")))},
            {"title": "What do you play on?", "single_select": True, "in_onboarding": False,
             "options": options((("mobile", "Mobile", None, "📱"), ("pc", "PC", None, "💻"),
                                 ("console", "Console", None, "🕹️")))}]
        prompts = [{"required": False, "in_onboarding": True, **p, "id": str(i), "type": 0}
                   for i, p in enumerate(p for p in prompts if p["options"])]
        # Папки языков попадают к человеку через ответ, а сразу все видят только start и канал для ников.
        # Вторая папка не пропадает: её можно открыть в «Обзоре каналов».
        body = {"enabled": True, "mode": 1, "default_channel_ids": [ch[k] for k in ("start", "nick") if ch.get(k) in self.live],
                "prompts": prompts}
        h = fingerprint(body)
        if self.state["once"].get("onboarding") == h:
            return
        known = {p["title"] for p in prompts} | {   # прежние названия наших вопросов, без перевода после точки
            "Your language?", "Your language? Change it any time", "Your Roblox username?", "О чём тебе сообщать?",
            "What do you want to hear about?", "На чём играешь?"}
        try:
            now = self.api.get(path)
            if now.get("prompts") and not all(p.get("title", "").split(" · ")[0] in known for p in now["prompts"]):
                self.say("  • вопросы новичкам настроены вручную, не трогаю")
                return
            self.api.put(path, body, REASON)
            self.say("  + вопросы новичкам: язык и ник")
            self.state["once"]["onboarding"] = h
            self.save()
        except ApiError as e:
            self.notes.append("Не настроились вопросы для новичков (Настройки сервера → Адаптация). Сервер работает и "
                              f"без них, но роли языка придётся выдавать самому. ({explain(e)})")

    def invite(self):
        code = self.state.get("invite")
        if code:
            try:
                self.api.get(f"/invites/{code}")
                return
            except ApiError as e:
                if e.status != 404:
                    raise
        cid = self.state["channels"].get("start")
        if cid in self.live:
            try:
                inv = self.api.post(f"/channels/{cid}/invites", {"max_age": 0, "max_uses": 0, "unique": True}, REASON)
                self.state["invite"] = inv["code"]
                self.save()
            except (ApiError, Unclear) as e:
                self.notes.append(f"Не создалось приглашение: сделай его сам кнопкой «Пригласить». ({explain(e)})")

    # ------------------------------------------------------------ всё вместе

    def run(self) -> bool:
        self.say("\nРоли")
        self.roles()
        self.say("Каналы")
        later = [c[0] for c in CHANNELS if c[2] in (NEWS, FORUM)]   # им нужно «Сообщество», а ему нужны start и staff
        for c in CHANNELS:
            if c[0] not in later:
                self.channel(c[0])
        self.say("Настройки сервера")
        self.settings()
        for k in later:
            self.channel(k)
        self.owner()
        self.team()
        self.say("Картинки")
        self.look()
        self.say("Тексты")
        self.messages()
        self.names()
        self.say("Смайлики и стикеры")
        self.pack()
        self.say("Автомодерация")
        self.automod()
        self.say("Знакомство с сервером")
        self.onboarding()
        self.invite()
        return self.verify()

    def verify(self) -> bool:
        """Читает сервер заново и сверяет с тем, что должно быть."""
        self.live = {c["id"]: c for c in self.api.get(f"/guilds/{self.gid}/channels")}
        want = [(k, n, a) for k, n, _, _, a, _ in CHANNELS if self.state["channels"].get(k)]
        missing = [n for k, n, _ in want if self.state["channels"][k] not in self.live]
        exposed = [n for k, n, a in want if a in CLOSED and self.state["channels"][k] in self.live
                   and not self._hidden(self.live[self.state["channels"][k]])]
        for n in exposed:
            self.notes.append(f"ВАЖНО: «{n}» видят все участники. Закрой его: Настроить канал → Права доступа.")
        if missing:
            self.say("  • на сервере нет: " + ", ".join(missing))
        self.say(f"\nПроверка: на месте {len(want) - len(missing)} из {len(want)} разделов и каналов.")
        return not exposed
