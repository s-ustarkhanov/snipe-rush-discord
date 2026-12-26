"""Память скрипта: какие каналы, роли и сообщения создал он сам."""
from __future__ import annotations

import json
import os
import time

DIR = os.environ.get("BOT_STATE_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "state")


def _path(name):
    return os.path.join(DIR, name + ".json")


def read(name: str) -> dict:
    try:
        with open(_path(name), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except ValueError:
        # Файл испорчен (например, выключили свет). Откладываем его, всё найдём по названиям.
        os.replace(_path(name), _path(name) + f".broken-{int(time.time())}")
        return {}


def write(name: str, data: dict):
    os.makedirs(DIR, exist_ok=True)
    tmp = _path(name) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, _path(name))


class Busy(Exception):
    pass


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
