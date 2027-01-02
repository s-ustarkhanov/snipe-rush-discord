"""Связь с Discord: официальный API ботов, токен, повторы при сбоях. Только стандартный Python."""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid

API = "https://discord.com/api/v10"
# Для проверки на своём компьютере можно подменить адрес, но только на локальный:
# так токен никуда, кроме Discord, уйти не может.
_test = os.environ.get("DISCORD_API_BASE", "")
if re.match(r"^http://127\.0\.0\.1:\d+(/|$)", _test):
    API = _test.rstrip("/")

UA = "DiscordBot (https://discord.com/developers/docs, 1.0) server-setup"


class ApiError(Exception):
    def __init__(self, status: int, code: int, message: str):
        super().__init__(f"{status}/{code}: {message}")
        self.status, self.code, self.message = status, code, message


class Unclear(Exception):
    """Связь оборвалась, и неизвестно, дошла ли команда. Перед повтором нужно посмотреть, что уже есть."""


def explain(e: Exception) -> str:
    if isinstance(e, Unclear):
        return "Discord не ответил. Проверь интернет и запусти ещё раз: лишнего не создастся."
    if isinstance(e, ApiError):
        if e.status == 401:
            return ("Токен не подошёл. На странице бота в Developer Portal (раздел Bot) нажми Reset Token "
                    "и вставь новый токен сюда.")
        if e.code == 50001:
            return "Бот не видит этот канал или сервер. Дай его роли право «Администратор» и запусти ещё раз."
        if e.code == 50013 or e.status == 403:
            return ("Боту не хватает прав. Настройки сервера → Роли → роль бота: включи «Администратор» "
                    "и запусти ещё раз.")
        if e.status == 429:
            return "Discord просит подождать. Запусти ещё раз через несколько минут."
        return f"Discord ответил ошибкой {e.status} (код {e.code}): {e.message}"
    return str(e)


def _short(body) -> str:
    if not isinstance(body, dict):
        return str(body)[:300]
    msg = str(body.get("message", ""))
    if body.get("errors"):
        msg += " " + json.dumps(body["errors"], ensure_ascii=False)
    return msg[:600]


def download(url: str) -> bytes:
    """Файл из сообщения Discord. Другим адресам веры нет: ссылка могла прийти из чужого сообщения."""
    if not (re.match(r"^https://(cdn\.discordapp\.com|media\.discordapp\.net)/", url) or _test and url.startswith(API)):
        raise Unclear()
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
                return r.read(30_000_000)
        except OSError:
            time.sleep(attempt)
    raise Unclear()


def _multipart(body: dict, files: list, fields=None):
    """fields: вместо payload_json обычные поля формы, так Discord принимает стикеры."""
    b = "----bot" + uuid.uuid4().hex
    if fields:
        name, raw, kind = files[0]
        out = "".join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n' for k, v in fields.items()).encode()
        out += f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\nContent-Type: {kind}\r\n\r\n'.encode() + raw + b"\r\n"
        return out + f"--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"
    out = (f'--{b}\r\nContent-Disposition: form-data; name="payload_json"\r\nContent-Type: application/json\r\n\r\n'
           + json.dumps(body, ensure_ascii=False) + "\r\n").encode("utf-8")
    for i, x in enumerate(files):
        if isinstance(x, tuple):
            name, raw, kind = x
        else:
            name = os.path.basename(x)
            kind = "image/png" if name.endswith(".png") else "image/jpeg"
            with open(x, "rb") as f:
                raw = f.read()
        out += (f'--{b}\r\nContent-Disposition: form-data; name="files[{i}]"; filename="{name}"\r\n'
                f"Content-Type: {kind}\r\n\r\n").encode() + raw + b"\r\n"
    return out + f"--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"


class Api:
    def __init__(self, token: str, sleep=time.sleep):
        self._token = token
        self._sleep = sleep

    def call(self, method: str, path: str, body=None, reason: str | None = None):
        ctype, data = "application/json", None
        files = body.get("_files") or body.get("_blobs") if isinstance(body, dict) else None
        form = body.get("_form") if isinstance(body, dict) else None
        if isinstance(body, dict):
            body = {k: v for k, v in body.items() if k not in ("_files", "_blobs", "_form")}
        if files:
            data, ctype = _multipart(body, files, form)
        elif body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        # Команды «создать» нельзя слепо повторять после обрыва: может получиться дубль.
        safe = method != "POST"
        for attempt in range(8):
            req = urllib.request.Request(API + path, data=data, method=method)
            req.add_header("Authorization", "Bot " + self._token)
            req.add_header("User-Agent", UA)
            if data is not None:
                req.add_header("Content-Type", ctype)
            elif method in ("PUT", "POST"):
                req.add_header("Content-Length", "0")
            if reason:
                req.add_header("X-Audit-Log-Reason", reason)
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    raw = r.read()
                    return json.loads(raw) if raw else None
            except urllib.error.HTTPError as e:
                raw = e.read()
                try:
                    res = json.loads(raw)
                except ValueError:
                    res = {"message": raw[:200].decode("utf-8", "replace")}
                if e.code == 429:
                    wait = 5.0
                    if isinstance(res, dict) and res.get("retry_after") is not None:
                        wait = float(res["retry_after"])
                    elif e.headers.get("Retry-After"):
                        wait = float(e.headers["Retry-After"])
                    if wait > 120:
                        raise ApiError(429, 0, f"подождать {int(wait)} с") from None
                    self._sleep(wait + 0.3)
                    continue
                if e.code >= 500:
                    if not safe:
                        raise Unclear() from None
                    self._sleep(1 + attempt)
                    continue
                code = res.get("code", 0) if isinstance(res, dict) else 0
                raise ApiError(e.code, code if isinstance(code, int) else 0, _short(res)) from None
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
                if not safe:
                    raise Unclear() from None
                if attempt >= 4:
                    raise Unclear() from None
                self._sleep(1 + attempt)
        raise Unclear()

    def warm(self, paths: list):
        """Подсказка, что скоро понадобится: сайт спрашивает это у Discord одним заходом, здесь ничего не делает."""

    def fingerprint(self, uid: str) -> str:
        """Необратимый отпечаток человека: без токена по нему не узнать, чей он."""
        return hashlib.sha256((self._token + uid).encode()).hexdigest()[:16]

    def fingerprints(self, ids: list) -> list:
        return [self.fingerprint(x) for x in ids]

    def get(self, path):
        return self.call("GET", path)

    def post(self, path, body=None, reason=None):
        return self.call("POST", path, body, reason)

    def patch(self, path, body, reason=None):
        return self.call("PATCH", path, body, reason)

    def put(self, path, body=None, reason=None):
        return self.call("PUT", path, body, reason)


# ---------------------------------------------------------------- токен

def clean_token(s: str) -> str:
    s = s.strip().strip('"').strip("'").strip()
    return s[4:].strip() if s.lower().startswith("bot ") else s


def looks_like_token(s: str) -> bool:
    return bool(re.match(r"^[\w-]{15,}\.[\w-]{4,}\.[\w-]{20,}$", s))


def _token_file() -> str:
    # Вне папки проекта: если папку отправить другу, токен с ней не уйдёт.
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "DiscordServerSetup", "token.bin")


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    """Шифрование Windows: расшифровать может только этот пользователь на этом компьютере."""
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    fn.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                   ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_Blob)]
    fn.restype = ctypes.c_int
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    buf = ctypes.create_string_buffer(data, len(data))
    src = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = _Blob()
    if not fn(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(out)):  # 0x1 = без окон
        raise OSError("Windows не смогла обработать токен")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))


def can_save_token() -> bool:
    return sys.platform == "win32"


def save_token(token: str):
    path = _token_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    enc = _dpapi(token.encode(), True)
    with open(path + ".tmp", "wb") as f:
        f.write(enc)
    os.replace(path + ".tmp", path)


def load_token() -> str | None:
    if not can_save_token():
        return None
    try:
        with open(_token_file(), "rb") as f:
            return _dpapi(f.read(), False).decode()
    except (OSError, ValueError):
        return None


def forget_token() -> bool:
    try:
        os.remove(_token_file())
        return True
    except OSError:
        return False
