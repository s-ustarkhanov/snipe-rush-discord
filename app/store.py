"""Память скрипта: какие каналы, роли и сообщения создал он сам."""
from __future__ import annotations

import json
import os
import subprocess
import time

DIR = os.environ.get("BOT_STATE_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "state")


# В облаке память лежит в открытом репозитории: ники и призы хранятся зашифрованными, ключом служит токен бота.
PRIVATE = ("nicks", "find_no", "owed", "clip_holder", "earned")
_sealed = {}


def _crypt(text: str, *how) -> str:
    r = subprocess.run(["openssl", "enc", *how, "-aes-256-cbc", "-pbkdf2", "-a", "-A", "-pass", "env:DISCORD_TOKEN"],
                       input=text.encode(), capture_output=True, timeout=30)
    if r.returncode:
        raise RuntimeError("openssl enc")
    return r.stdout.decode()


def _cloud() -> bool:
    return bool(os.environ.get("BOT_STATE_DIR") and os.environ.get("DISCORD_TOKEN"))


def _open(data: dict) -> dict:
    box = data.pop("private", None)
    if box and _cloud():
        try:
            text = _crypt(box, "-d")
            data.update(json.loads(text))
            _sealed[text] = box
        except (RuntimeError, ValueError):
            pass   # токен сменили: ники игроки напишут заново
    return data


def _seal(data: dict) -> dict:
    mine = {k: data[k] for k in PRIVATE if data.get(k)}
    if not mine or not _cloud():
        return data
    text = json.dumps(mine, ensure_ascii=False, sort_keys=True)
    if text not in _sealed:
        _sealed.clear()
        _sealed[text] = _crypt(text, "-e")
    return dict({k: v for k, v in data.items() if k not in PRIVATE}, private=_sealed[text])


def _path(name):
    return os.path.join(DIR, name + ".json")


def read(name: str) -> dict:
    try:
        with open(_path(name), encoding="utf-8") as f:
            return _open(json.load(f))
    except FileNotFoundError:
        return {}
    except ValueError:
        # Файл испорчен (например, выключили свет). Откладываем его, всё найдём по названиям.
        os.replace(_path(name), _path(name) + f".broken-{int(time.time())}")
        return {}


def write(name: str, data: dict):
    data = _seal(data)
    os.makedirs(DIR, exist_ok=True)
    tmp = _path(name) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, _path(name))


def remove(name: str):
    try:
        os.remove(_path(name))
    except FileNotFoundError:
        pass


class Busy(Exception):
    pass


class Missing(Exception):
    """Общей памяти в Discord ещё нет."""


class Lock:
    """Чтобы автопубликация и ручной запуск не отправили один пост дважды."""

    def __enter__(self):
        os.makedirs(DIR, exist_ok=True)
        self.path = os.path.join(DIR, "lock")
        for _ in range(2):
            try:
                os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.path) < 900:
                        raise Busy() from None
                    os.remove(self.path)
                except FileNotFoundError:
                    pass
        raise Busy()

    def __exit__(self, *a):
        try:
            os.remove(self.path)
        except OSError:
            pass


def log(text: str):
    os.makedirs(DIR, exist_ok=True)
    path = os.path.join(DIR, "log.txt")
    if os.path.exists(path) and os.path.getsize(path) > 200_000:
        os.replace(path, path + ".old")
    with open(path, "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M ") + text + "\n")
