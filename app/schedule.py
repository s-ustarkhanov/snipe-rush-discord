"""Свои посты: собрать из того, что написал человек, выложить сейчас или в назначенное время.

Запланированное лежит в закрытом канале Discord, поэтому выйдет и при выключенном компьютере."""
from __future__ import annotations

import datetime as dt
import json
import os
import re

import memory
from content import TEXTS, Doc, TextError
from discord_api import ApiError, Unclear, download, explain
from posts import Posts, utcnow

LATE = dt.timedelta(hours=12)     # позже этого пост уже не к месту: спросим человека
STEP = {"day": dt.timedelta(days=1), "week": dt.timedelta(days=7)}
CHANNELS = ("news", "updates", "contests", "chat", "lfg", "clips", "art")
PINGS = ("no", "news", "all")
NUMBERS = ("1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟")
COLORS = {"news": "5B8CFF", "updates": "5BFF9C", "contests": "DC3C6E"}


def _poll(item: dict) -> bool:
    return bool((item.get("poll") or {}).get("answers"))


def check(item: dict):
    if item.get("channel") not in CHANNELS:
        raise TextError("Выбери, куда выложить пост.")
    if item.get("ping", "no") not in PINGS:
        raise TextError("Не понимаю, кого звать.")
    if _poll(item):
        poll = item["poll"]
        if not 2 <= len(poll["answers"]) <= 10 or any(not a.get("en", "").strip() or not a.get("ru", "").strip() for a in poll["answers"]):
            raise TextError("В опросе нужно от 2 до 10 ответов, каждый на двух языках.")
        if not all((item.get(x) or {}).get("title", "").strip() for x in ("en", "ru")):
            raise TextError("Напиши вопрос на двух языках.")
    elif not any((item.get(x) or {}).get("text", "").strip() for x in ("en", "ru")):
        raise TextError("Напиши текст хотя бы на одном языке.")
    if item.get("repeat") and item["repeat"] not in STEP:
        raise TextError("Не понимаю, как часто повторять.")


def make_doc(item: dict, image: str | None = None) -> Doc:
    check(item)
    doc = Doc(os.path.join(TEXTS, "my", "news.txt"))
    doc.name = "panel"
    doc.meta = {"channel": item["channel"], "ping": item.get("ping", "no"),
                "color": COLORS.get(item["channel"], "5B8CFF")}
    if item.get("play"):
        doc.meta["buttons"] = "play"
    if image:
        doc.meta["image"] = image
    doc.sections = {}
    if _poll(item):
        flat = lambda s: " ".join(str(s).replace("·", "-").split())   # noqa: E731
        rows = [f"{(a.get('emoji') or NUMBERS[i]).strip()} {flat(a['ru'])} · {flat(a['en'])}" for i, a in enumerate(item["poll"]["answers"])]
        doc.sections["POLL"] = (f"{flat(item['ru']['title'])} · {flat(item['en']['title'])}",
                                f"hours: {max(1, min(768, int(item['poll'].get('hours') or 72)))}\n" + "\n".join(rows))
        doc.meta.pop("image", None)
        return doc
    for lang in ("ru", "en"):
        x = item.get(lang) or {}
        if x.get("text", "").strip():
            title = x.get("title", "").strip() or {"ru": "📢 Новости", "en": "📢 News"}[lang]
            doc.sections[lang.upper()] = (title, x["text"].strip())
    return doc


class _Image:
    """Картинка поста на время публикации лежит рядом с остальными."""

    def __init__(self, raw: bytes | None):
        self.raw, self.name = raw, None

    def __enter__(self):
        if self.raw:
            kind = "png" if self.raw[:4] == b"\x89PNG" else "jpg" if self.raw[:2] == b"\xff\xd8" else None
            if not kind or len(self.raw) > 8_000_000:
                raise TextError("Картинка должна быть png или jpg и не больше 8 МБ.")
            self.name = f"upload-{os.urandom(6).hex()}.{kind}"
            with open(os.path.join(TEXTS, "images", self.name), "wb") as f:
                f.write(self.raw)
        return self.name

    def __exit__(self, *a):
        if self.name:
            os.remove(os.path.join(TEXTS, "images", self.name))


def publish(p: Posts, item: dict, raw: bytes | None = None, now=None) -> str:
    with _Image(raw) as name:
        return p.publish(make_doc(item, name), now, again=True)


def preview(p: Posts, item: dict, raw: bytes | None = None) -> dict:
    """Проверяет пост целиком, ничего не отправляя: длину, вставки, картинку."""
    with _Image(raw) as name:
        doc = make_doc(item, name)
        out = {lang: p.texts.message(doc, p.state, lang=lang) for lang in p.langs(doc)}
    return {k: {x: v for x, v in m.items() if x != "_files"} for k, m in out.items()}


# ------------------------------------------------------------ очередь

def _parse(m: dict) -> dict:
    files = {a["filename"]: a["url"] for a in m.get("attachments", [])}
    item = json.loads(download(files["post.json"]))
    pic = next((n for n in files if n != "post.json"), None)
    return {"id": m["id"], "item": item, "at": dt.datetime.fromisoformat(item["at"]), "image": files.get(pic)}


def listing(api, cid: str, me: str) -> list:
    rows = [_parse(m) for m in memory.own(api, cid, me) if m.get("content", "").startswith(("QUEUE ", "DRAFT "))]
    return sorted(rows, key=lambda r: r["at"])


def add(p: Posts, cid: str, item: dict, at: dt.datetime, raw: bytes | None = None) -> str:
    ready = preview(p, item, raw)
    item = dict(item, at=at.astimezone(dt.timezone.utc).isoformat())
    # Готовые сообщения лежат рядом: сайт в Cloudflare отправит их в нужную минуту сам.
    name = raw and ("image.png" if raw[:4] == b"\x89PNG" else "image.jpg")
    for m in ready.values():
        for e in m.get("embeds", []):
            if e.get("image"):
                e["image"] = {"url": "attachment://" + name}
        if m.get("attachments"):
            m["attachments"] = [{"id": "0", "filename": name}]
    item["send"] = [{"channel": p.state["channels"][f"{item['channel']}.{lang}"], "body": m} for lang, m in ready.items()]
    blobs = [("post.json", json.dumps(item, ensure_ascii=False).encode(), "application/json")]
    if raw:
        blobs.append((name, raw, "image/png" if name == "image.png" else "image/jpeg"))
    title = next((x["title"] for x in (item.get("en") or {}, item.get("ru") or {}) if x.get("title")), "без заголовка")
    return p.api.post(f"/channels/{cid}/messages", {
        "content": f"{'DRAFT' if item.get('draft') else 'QUEUE'} <t:{int(at.timestamp())}:f> {item['channel']}: {title}"[:1900], "allowed_mentions": {"parse": []},
        "attachments": [{"id": str(i), "filename": b[0]} for i, b in enumerate(blobs)], "_blobs": blobs})["id"]


def take(api, cid: str, mid: str) -> bool:
    """Забирает пост из очереди. Удалить сообщение получится только у одного, поэтому пост не выйдет дважды."""
    try:
        api.call("DELETE", f"/channels/{cid}/messages/{mid}")
        return True
    except ApiError as e:
        if e.status == 404:
            return False
        raise


def run(p: Posts, now=None) -> int:
    now, n = now or utcnow(), 0
    cid = p.state["channels"].get("bot-data")
    if cid not in p.b.live:
        return 0
    for r in listing(p.api, cid, p.b.me["id"]):
        if r["at"] > now:
            break
        item, raw = r["item"], download(r["image"]) if r["image"] else None
        if not take(p.api, cid, r["id"]):
            continue
        title = (item.get("en") or {}).get("title") or (item.get("ru") or {}).get("title") or "без заголовка"
        try:
            if now - r["at"] > LATE:
                p._tell(f"📅 Пост «{title}» должен был выйти <t:{int(r['at'].timestamp())}:f>. Прошло больше 12 часов, "
                        "поэтому я его не выложил. Он в черновиках программы.")
                _draft(p, cid, item, raw)
            else:
                publish(p, item, raw, now)
                n += 1
        except (TextError, ApiError, Unclear) as e:
            p._tell(f"📅 Пост «{title}» не вышел: {explain(e)} Он в черновиках программы.")
            _draft(p, cid, item, raw)
            continue
        if item.get("repeat"):
            at = r["at"]
            while at <= now:
                at += STEP[item["repeat"]]
            add(p, cid, {k: v for k, v in item.items() if k not in ("at", "send")}, at, raw)
    return n


def _draft(p: Posts, cid: str, item: dict, raw: bytes | None):
    """Не вышедший пост не пропадает: остаётся в очереди без срока."""
    add(p, cid, dict({k: v for k, v in item.items() if k not in ("at", "send")}, draft=True), dt.datetime(2100, 1, 1, tzinfo=dt.timezone.utc), raw)
