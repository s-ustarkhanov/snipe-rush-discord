"""Открывает сайт пульта в Cloudflare. Запускается в GitHub Actions, токены берёт из секретов."""
import json
import os
import secrets
import subprocess
import sys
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
    print(f"::notice title=Сайт открыт::https://{NAME}.{sub}.workers.dev")


if __name__ == "__main__":
    main()
