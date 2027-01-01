"""Общая память бота: один файл в закрытом канале Discord. Ею по очереди пользуются облако и программа на компьютере."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import threading
import time
import uuid

import store
from discord_api import ApiError, Unclear, download

NAME = "🤖bot-data"
LEASE = dt.timedelta(minutes=10)     # столько живёт замок, если его владелец пропал
_here = threading.RLock()            # внутри программы очередь своя


def find_channel(api, gid: str) -> str | None:
    want = NAME.replace("\ufe0f", "")
    return next((c["id"] for c in api.get(f"/guilds/{gid}/channels")
                 if c["type"] == 0 and c["name"].replace("\ufe0f", "") == want), None)


def created(snowflake: str) -> dt.datetime:
    return dt.datetime.fromtimestamp(((int(snowflake) >> 22) + 1420070400000) / 1000, dt.timezone.utc)


def own(api, cid: str, me: str) -> list:
    """Сообщения самого бота в канале: чужим записям веры нет."""
    return [m for m in api.get(f"/channels/{cid}/messages?limit=100") if m["author"]["id"] == me]


def _state(api, cid: str, me: str) -> tuple:
    """(сообщение с памятью, её содержимое) или (None, None)."""
    rows = [m for m in own(api, cid, me) if m.get("content", "").startswith("STATE ")]
    if not rows:
        return None, None
    m = min(rows, key=lambda m: int(m["id"]))
    raw = download(m["attachments"][0]["url"])
    if hashlib.sha256(raw).hexdigest()[:20] != re.search(r"sha=(\w+)", m["content"])[1]:
        raise Unclear()
    return m, json.loads(raw)


def peek(api, gid: str, me: str):
    """Только посмотреть: берёт память без замка, чтобы окно открылось сразу."""
    cid = find_channel(api, gid)
    data = cid and _state(api, cid, me)[1]
    if data:
        store.write(gid, data)


class Shared:
    """with Shared(api, gid, me): внутри store.read(gid) это свежая общая память, на выходе она сохраняется в Discord.

    Канала ещё нет: работает как раньше, с файлом рядом. need: без общей памяти не начинать."""

    def __init__(self, api, gid: str, me: str, wait: float = 0, need=False, keep=True, sleep=time.sleep):
        self.api, self.gid, self.me, self.wait, self.need, self.keep, self.sleep = api, gid, me, wait, need, keep, sleep
        self.cid = self.lock = self.msg = None
        self.sha = ""

    def __enter__(self):
        if not _here.acquire(timeout=max(self.wait, 0.1)):
            raise store.Busy()
        try:
            self.cid = find_channel(self.api, self.gid)
            if self.cid:
                self._take()
                try:
                    self._pull()
                except BaseException:
                    self._free()
                    raise
            elif self.need:
                raise store.Missing()
        except BaseException:
            _here.release()
            raise
        return self

    def __exit__(self, *a):
        try:
            self.cid = self.cid or find_channel(self.api, self.gid)   # канал мог появиться только что
            if self.cid:
                self._push()
                if not self.keep:
                    store.remove(self.gid)
        finally:
            try:
                self._free()
            finally:
                _here.release()

    # ---- замок: чьё сообщение LOCK раньше, тот и работает

    def _take(self):
        end = time.monotonic() + self.wait
        while True:
            self.lock = self.api.post(f"/channels/{self.cid}/messages", {
                "content": f"LOCK {uuid.uuid4().hex}", "allowed_mentions": {"parse": []}})["id"]
            now = created(self.lock)
            first = self.lock
            for m in own(self.api, self.cid, self.me):
                if m.get("content", "").startswith("LOCK ") and m["id"] != self.lock:
                    if now - created(m["id"]) > LEASE:
                        self._delete(m["id"])
                    elif int(m["id"]) < int(first):
                        first = m["id"]
            if first == self.lock:
                return
            self._free()
            if time.monotonic() >= end:
                raise store.Busy()
            self.sleep(3)

    def _delete(self, mid):
        try:
            self.api.call("DELETE", f"/channels/{self.cid}/messages/{mid}")
        except ApiError as e:
            if e.status != 404:
                raise

    def _free(self):
        if self.lock:
            mid, self.lock = self.lock, None
            try:
                self._delete(mid)
            except (ApiError, Unclear):
                pass   # замок сам потеряет силу

    # ---- сама память

    def _pull(self):
        self.msg, data = _state(self.api, self.cid, self.me)
        if not self.msg:
            if self.need:
                raise store.Missing()
            return
        self.sha = re.search(r"sha=(\w+)", self.msg["content"])[1]
        store.write(self.gid, data)

    def _push(self):
        data = store.read(self.gid)
        if not data:
            return
        raw = json.dumps(data, ensure_ascii=False, sort_keys=True).encode()
        sha = hashlib.sha256(raw).hexdigest()[:20]
        if sha == self.sha:
            return
        body = {"content": f"STATE sha={sha}\nПамять бота. Не удаляй это сообщение.", "allowed_mentions": {"parse": []},
                "attachments": [{"id": "0", "filename": "state.json"}], "_blobs": [("state.json", raw, "application/json")]}
        if self.msg:
            self.api.patch(f"/channels/{self.cid}/messages/{self.msg['id']}", body)
        else:
            self.api.post(f"/channels/{self.cid}/messages", body)
        self.sha = sha
