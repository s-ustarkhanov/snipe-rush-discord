"""Мост для сайта: пульт (panel.py) работает прямо в браузере, а в Discord ходит через Cloudflare, где лежит токен."""
from __future__ import annotations

import json
import os
import traceback

import js  # есть только в браузере
import clips  # noqa: F401
import discord_api as da
import nicks
import panel
import store
from content import ROOT, TextError
from pyodide.ffi import to_js


def _ask(method: str, url: str, headers: dict | None = None, body: bytes | None = None) -> tuple:
    """Запрос к своему сайту: (код, байты, сколько подождать)."""
    r = js.syncHttp(method, url, json.dumps(headers or {}), to_js(body) if body is not None else None)
    return r.status, bytes(r.body.to_py()) if r.body else b"", r.retry


class WebApi(da.Api):
    def __init__(self, sleep):
        super().__init__("web", sleep)
        self._ready, self._prints = {}, {}

    def warm(self, paths: list):
        paths = [p for p in dict.fromkeys(paths) if p not in self._ready][:45]
        if len(paths) < 2:
            return
        status, raw, _ = _ask("POST", "/batch", {"Content-Type": "application/json"}, json.dumps({"paths": paths}).encode())
        if status == 200:
            self._ready = {p: r["body"] for p, r in zip(paths, json.loads(raw)) if r["status"] == 200}

    def fingerprint(self, uid: str) -> str:
        return self.fingerprints([uid])[0]

    def fingerprints(self, ids: list) -> list:
        new = [x for x in ids if x not in self._prints]
        for i in range(0, len(new), 200):
            status, raw, _ = _ask("POST", "/print", {"Content-Type": "application/json"}, json.dumps({"ids": new[i:i + 200]}).encode())
            if status != 200:
                raise da.Unclear()
            self._prints.update(zip(new[i:i + 200], json.loads(raw)))
        return [self._prints[x] for x in ids]

    def call(self, method, path, body=None, reason=None):
        if method == "GET" and path in self._ready:
            return self._ready.pop(path)
        if method != "GET":
            self._ready.clear()
        headers, data = {}, None
        files = body.get("_files") or body.get("_blobs") if isinstance(body, dict) else None
        if isinstance(body, dict):
            body = {k: v for k, v in body.items() if k not in ("_files", "_blobs")}
        if files:
            data, headers["Content-Type"] = da._multipart(body, [x if isinstance(x, tuple) else _file(x) for x in files])
        elif body is not None:
            data, headers["Content-Type"] = json.dumps(body, ensure_ascii=False).encode(), "application/json"
        if reason:
            headers["X-Audit-Log-Reason"] = reason
        safe = method != "POST"
        for attempt in range(6):
            status, raw, retry = _ask(method, "/d" + path, headers, data)
            if 200 <= status < 300:
                return json.loads(raw) if raw else None
            if status == 401 and raw == b"login":
                raise Login()
            if status == 429:
                if retry > 60:
                    raise da.ApiError(429, 0, f"подождать {int(retry)} с")
                self._sleep(retry + 0.3)
                continue
            if status == 0 or status >= 500:
                if not safe or attempt > 3:
                    raise da.Unclear()
                self._sleep(0.5 + attempt)
                continue
            try:
                res = json.loads(raw)
            except ValueError:
                res = {"message": raw[:200].decode("utf-8", "replace")}
            code = res.get("code", 0) if isinstance(res, dict) else 0
            raise da.ApiError(status, code if isinstance(code, int) else 0, da._short(res))
        raise da.Unclear()


class Login(Exception):
    """Вход на сайт закончился."""


def _file(path: str) -> tuple:
    """Картинки игры не грузятся заранее: вместо них лежат пустышки, а настоящая берётся, когда нужна."""
    name = os.path.basename(path)
    kind = "image/png" if name.endswith(".png") else "image/jpeg"
    with open(path, "rb") as f:
        raw = f.read()
    return name, raw if len(raw) > 8 else image(os.path.relpath(path, os.path.join(ROOT, "texts", "images"))), kind


def image(rel: str) -> bytes:
    status, raw, _ = _ask("GET", "/images/" + rel.replace(os.sep, "/"))
    if status != 200:
        raise da.Unclear()
    return raw


def download(url: str) -> bytes:
    if not url.startswith(("https://cdn.discordapp.com/", "https://media.discordapp.net/")):
        raise da.Unclear()
    status, raw, _ = _ask("GET", url)
    if status != 200:
        raise da.Unclear()
    return raw


def roblox_user(name: str) -> dict | None:
    status, raw, _ = _ask("POST", "/roblox/user", {"Content-Type": "application/json"}, json.dumps({"name": name}).encode())
    if status != 200:
        raise OSError("roblox")
    return json.loads(raw)


class WebPanel(panel.Panel):
    def make_api(self, token):
        return WebApi(self.sleep)

    def connect(self, token=None):
        return super().connect("web")

    def need(self):
        """Фоновый поток браузера подключается сам, при первой же работе."""
        if not self.api:
            self.connect()

    def _image(self, a):
        v = a.get("image")
        if v and v.startswith("ready:"):
            return image(v[6:])
        return super()._image(a)


for m in (da, panel.memory, panel.schedule):
    m.download = download
nicks.roblox_user = roblox_user
_panel = WebPanel()


def call(name: str, args: str) -> str:
    """Одна кнопка сайта. Ответ: {ok, result} или {ok: false, error}."""
    try:
        fn = getattr(_panel, "do_" + name)
        return json.dumps({"ok": True, "result": fn(json.loads(args))}, ensure_ascii=False)
    except Login:
        return json.dumps({"ok": False, "login": True, "error": "Войди ещё раз."})
    except (panel.Problem, TextError, da.ApiError, da.Unclear) as e:
        text = panel.hint(e)
    except store.Busy:
        text = "Бот сейчас занят другим делом. Попробуй через полминуты."
    except store.Missing:
        text = "Не вижу память бота на сервере. Напиши Claude, он её восстановит."
    except Exception:
        text = "В программе сбой. Покажи Claude: " + traceback.format_exc()[-400:]
    return json.dumps({"ok": False, "error": text}, ensure_ascii=False)
