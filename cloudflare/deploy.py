"""Открывает сайт пульта в Cloudflare. Запускается в GitHub Actions, токены берёт из секретов."""
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request

API = "https://api.cloudflare.com/client/v4"
NAME = "snipe-rush-panel"
HERE = os.path.dirname(os.path.abspath(__file__))


def cf(method: str, path: str, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": "Bearer " + os.environ["CLOUDFLARE_API_TOKEN"], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            res = json.load(r)
    except urllib.error.HTTPError as e:
        res = json.load(e)
    return res.get("result"), [x.get("code") for x in res.get("errors") or []]


def stop(text: str):
    print("::error::" + text)
    sys.exit(1)


def main():
    found, errors = cf("GET", "/accounts")
    if errors or not found:
        stop(f"Ключ Cloudflare не подошёл, коды {errors}. Нужен новый ключ с правами Workers Scripts и Account Settings.")
    if len(found) > 1:
        stop("Ключ Cloudflare видит несколько аккаунтов. Нужен ключ только для одного.")
    account = os.environ["CLOUDFLARE_ACCOUNT_ID"] = found[0]["id"]
    res, _ = cf("GET", f"/accounts/{account}/workers/subdomain")
    sub = (res or {}).get("subdomain")
    for name in ("sniperush", "snipe-rush", "snipe-rush-" + secrets.token_hex(2)):
        if sub:
            break
        res, errors = cf("PUT", f"/accounts/{account}/workers/subdomain", {"subdomain": name})
        sub = (res or {}).get("subdomain")
    if not sub:
        stop(f"Cloudflare не дал адрес для сайта, коды {errors}.")
    wrangler = ["npx", "--yes", "wrangler@4.177.0"]
    subprocess.run([*wrangler, "deploy"], cwd=HERE, check=True)
    subprocess.run([*wrangler, "secret", "put", "DISCORD_TOKEN"], cwd=HERE, check=True, input=os.environ["DISCORD_TOKEN"], text=True)
    url = f"https://{NAME}.{sub}.workers.dev"
    print(f"::notice title=Сайт открыт::{url}")
    look(url)


def look(url: str):
    """Новому адресу нужно несколько минут, пока выпустят сертификат. Ждём и смотрим, что сайт отвечает."""
    def ask(path, **k):
        req = urllib.request.Request(url + path, headers={"X-Panel": "1", "User-Agent": "snipe-rush-check"}, **k)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
        except OSError as e:
            return str(e)[:80]
    for n in range(24):
        got = ask("/")
        if got == 200:
            break
        time.sleep(10)
    print(f"::notice title=Проверка::попытка {n + 1}: страница {got}, вход {ask('/auth/me', method='POST')}, Python {ask('/py/pyodide.asm.wasm')}, код {ask('/bot.zip')}")
    try:
        with urllib.request.urlopen(urllib.request.Request(url + "/health", headers={"User-Agent": "deploy-check"}), timeout=20) as r:
            print("::notice title=Roblox::" + json.loads(r.read())["roblox"])
    except OSError as e:
        print("::notice title=Roblox::проверка не прошла: " + str(e)[:80])


if __name__ == "__main__":
    main()
