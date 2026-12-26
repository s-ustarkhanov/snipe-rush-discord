"""Запуск: 1_setup.bat создаёт сервер, 2_posts.bat занимается постами."""
from __future__ import annotations

import getpass
import os
import re
import sys
import webbrowser

if sys.stdout is None:            # запуск из Планировщика без окна
    sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import contests as ct  # noqa: E402
import discord_api as da  # noqa: E402
import posts as ps  # noqa: E402
import store  # noqa: E402
from builder import Builder  # noqa: E402
from content import TEXTS, Doc, Settings, TextError  # noqa: E402

LINE = "-" * 60


class Stop(Exception):
    """Дальше идти незачем, причина уже понятна человеку."""


def yes(q: str) -> bool:
    return input(q + " (да/нет): ").strip().lower() in ("да", "д", "yes", "y")


def get_api(ask=True) -> da.Api:
    saved = da.load_token()
    if saved:
        api = da.Api(saved)
        try:
            api.get("/users/@me")
            return api
        except da.ApiError as e:
            if e.status != 401:
                raise
            print("Сохранённый токен больше не подходит.")
            da.forget_token()
    if not ask:
        raise Stop("нет сохранённого токена")
    print("\nНужен токен бота: discord.com/developers → твоё приложение → Bot → Reset Token → Copy.\n"
          "Это пароль бота. Вставляй его только сюда. Никому не отправляй, в чаты тоже, даже в чат с Claude.")
    for _ in range(3):
        t = da.clean_token(getpass.getpass("Вставь токен и нажми Enter (на экране его не видно): "))
        if not t:
            continue
        if not da.looks_like_token(t):
            print("Это не похоже на токен бота. Нужна длинная строка с двумя точками со страницы Bot, "
                  "а не Application ID и не Client Secret.")
            continue
        api = da.Api(t)
        try:
            me = api.get("/users/@me")
        except da.ApiError as e:
            print(da.explain(e))
            continue
        if not me.get("bot"):
            raise Stop("Это токен обычного аккаунта. Discord за такое блокирует, поэтому нужен токен бота.")
        print(f"Бот найден: {me['username']}")
        return api
    raise Stop("Токен не подошёл три раза. Нажми Reset Token на странице Bot и запусти файл заново.")


def pick_guild(api: da.Api) -> str:
    guilds = api.get("/users/@me/guilds")
    if not guilds:
        app = api.get("/oauth2/applications/@me")["id"]
        url = f"https://discord.com/oauth2/authorize?client_id={app}&scope=bot&permissions=8"
        print("\nБота ещё нет на сервере. Сейчас откроется страница Discord: выбери свой сервер и разреши.\n"
              f"Если не открылась, скопируй адрес в браузер:\n{url}")
        try:
            webbrowser.open(url)
        except Exception:
            pass
        while not guilds:
            if input("Когда добавишь бота, нажми Enter (или напиши «стоп»): ").strip().lower() in ("стоп", "stop"):
                raise Stop("Остановлено.")
            guilds = api.get("/users/@me/guilds")
            if not guilds:
                print("Пока не вижу бота ни на одном сервере.")
    if len(guilds) == 1:
        return guilds[0]["id"]
    print("\nБот есть на нескольких серверах:")
    for i, g in enumerate(guilds, 1):
        print(f"  {i}. {g['name']}")
    while True:
        n = input("Номер сервера: ").strip()
        if n.isdigit() and 1 <= int(n) <= len(guilds):
            return guilds[int(n) - 1]["id"]


def cmd_setup(restore: bool):
    st = Settings()
    b = Builder(None, "check", st)
    b.check_texts()
    print(f"Игра: {st.game}. Английский: {'да' if st.english else 'нет'}.")
    api = get_api()
    gid = pick_guild(api)
    b = Builder(api, gid, st, restore=restore)
    if not b.load():
        raise Stop("Боту не хватает прав. Настройки сервера → Роли → роль бота → включи «Администратор» "
                   "и запусти файл ещё раз.")
    n = len(b.live)
    print(f"\nСервер: {b.guild['name']}. Каналов и разделов сейчас: {n}.\n"
          "Добавлю каналы, роли, правила и тексты. Удалять ничего не буду. У роли @everyone уберу право "
          "звать всех сразу и создавать ветки где угодно.")
    if not yes("Начинаем?"):
        raise Stop("Ничего не изменено.")
    if b.guild.get("icon") and not b.state.get("look", {}).get("icon.png"):
        b.new_icon = yes("У сервера уже есть иконка. Заменить её на картинку из look/icon.png?")
    with store.Lock():
        ok = b.run()
        store.write("current", {"guild": gid})
    if b.notes:
        print("\nОбрати внимание:")
        for x in b.notes:
            print("  ! " + x)
    print("\n" + LINE)
    print("Готово!" if ok and not b.notes else "Сделано, но посмотри строки с «!» выше.")
    if b.state.get("invite"):
        print(f"Приглашение на сервер, оно не сгорает: https://discord.gg/{b.state['invite']}")
    if ps.autopilot_state() and da.load_token():
        ps.autopilot_on()   # обновить задание, если папка или версия поменялись
        print("Авторабота уже включена.")
    else:
        turn_on_autopilot(api)
    print("\nДальше всё в Discord. Зайди в канал «команда-staff» и напиши боту: упомяни его через @ и добавь "
          "слово «помощь». Когда игра откроется для всех, напиши ему «открыть».")


def show(texts, doc, state):
    print(f"\n{LINE}\n{texts.preview(doc, state)}\n{LINE}")


def fmt(p, when):
    return when.astimezone(p.texts.st.tz).strftime("%d.%m.%Y %H:%M")


def turn_on_autopilot(api):
    if not da.can_save_token():
        print("Авторабота включается только в Windows. Здесь публикуй из 2_posts.")
        return
    print("\nАвторабота: раз в 10 минут, пока компьютер включён, бот сам выполнит то, что ты написал ему в закрытом "
          "канале команды, опубликует пост по плану, сообщит о новых обращениях и напомнит об итогах конкурса. "
          "Запускать файлы больше не понадобится.\n"
          "Ещё он сам поздравит игроков, когда у игры наберётся 1000, 5000, 10 000 посещений и так далее. "
          "Число берётся с Roblox, текст лежит в milestone.txt.\n"
          "Для этого Windows сохранит токен в зашифрованном виде: открыть его сможешь только ты на этом компьютере.")
    if yes("Включить?"):
        da.save_token(api._token)
        if da.load_token() != api._token:
            raise Stop("Windows не смогла сохранить токен, поэтому авторабота не включена.")
        ps.autopilot_on()
        print("Включено. Если перенесёшь папку в другое место, выключи и включи заново.")


def menu(p: ps.Posts):
    left = [x for x in p.plan()[1:] if not x[2]]
    auto = ps.autopilot_state()
    last = store.read("last_run")
    print(f"\n{LINE}\nПосты: {p.texts.st.game}")
    print("Первый пост: " + ("опубликован " + fmt(p, p.launch) if p.launch else "ещё не опубликован"))
    print(f"Осталось по плану: {len(left)}. Авторабота: {'включена' if auto else 'выключена'}.")
    if auto and last:
        print(f"Последняя проверка: {last.get('at')}, {last.get('result')}")
    print("\n1. Игра открыта: опубликовать первый пост\n2. Посмотреть план и тексты\n"
          "3. Опубликовать следующий пост по плану сейчас\n4. Опубликовать своё: обновление, тизер или новость\n"
          f"5. Конкурсы: {'подвести итоги' if ct.running(p) else 'запустить новый'}\n"
          f"6. {'Выключить' if auto else 'Включить'} автоработу\n7. Сводка: что нового написали игроки\n0. Выход")
    c = input("Номер: ").strip()
    if c == "1":
        if p.launch:
            print("Первый пост уже опубликован.")
            return True
        doc = p.docs[0]
        show(p.texts, doc, p.state)
        print("Открой ссылку на игру в окне инкогнито: страница должна открываться без входа в аккаунт. "
              "Если Roblox пишет, что она недоступна, игра ещё закрыта для всех.")
        if yes("Игра открыта для всех, публикуем?"):
            with store.Lock():
                print("Опубликовано: " + p.start())
            print("\nДальше по плану:")
            for d, when, _ in p.plan()[1:]:
                print(f"  {fmt(p, when)}  {title(p, d)}")
            if not auto:
                turn_on_autopilot(p.api)
    elif c == "2":
        for i, (d, when, done) in enumerate(p.plan(), 1):
            t = "опубликован" if done else (fmt(p, when) if when else
                                            ("вручную" if i == 1 else f"день {d.meta['day']}, {d.meta.get('time', '18:00')}"))
            print(f"  {i}. [{t}] {title(p, d)}")
        n = input("Номер поста, чтобы прочитать (Enter: назад): ").strip()
        if n.isdigit() and 1 <= int(n) <= len(p.docs):
            show(p.texts, p.docs[int(n) - 1], p.state)
    elif c == "3":
        if not p.launch:
            print("Сначала первый пост: пункт 1.")
        elif not left:
            print("Все посты по плану уже опубликованы.")
        else:
            show(p.texts, left[0][0], p.state)
            if yes("Публикуем?"):
                with store.Lock():
                    print("Опубликовано: " + p.publish(left[0][0]))
    elif c == "4":
        d = os.path.join(TEXTS, "my")
        files = sorted(f for f in os.listdir(d) if f.endswith(".txt"))
        for i, f in enumerate(files, 1):
            print(f"  {i}. texts/my/{f}")
        n = input("Какой файл публикуем (Enter: назад): ").strip()
        if not n.isdigit() or not 1 <= int(n) <= len(files):
            return True
        doc = Doc(os.path.join(d, files[int(n) - 1]))
        if re.search(r"^• *$|\.\.\.", "\n".join(b for _, b in doc.sections.values()), flags=re.M):
            print(f"В texts/my/{files[int(n) - 1]} остались пустые места: «•» без текста или «...». "
                  "Допиши их или сотри и сохрани файл.")
            return True
        show(p.texts, doc, p.state)
        if yes("Публикуем?"):
            with store.Lock():
                print("Опубликовано: " + p.publish(doc, again=True))
    elif c == "5":
        contests(p)
    elif c == "6":
        if auto:
            ps.autopilot_off()
            da.forget_token()
            print("Выключено, сохранённый токен удалён.")
        else:
            turn_on_autopilot(p.api)
    elif c == "7":
        th = p._threads()
        names = {t["id"]: t["name"] for ts in th.values() for t in ts}
        text = p.digest(th, force=True) or "За неделю нового нет."
        print("\n" + re.sub(r"<#(\d+)>", lambda m: "  " + names.get(m[1], m[1]), text).replace("**", ""))
    elif c == "0":
        return False
    return True


def ask(q, check, hint):
    while True:
        v = input(q).strip()
        if check(v):
            return v
        print(hint)


def contests(p):
    c = ct.running(p)
    if not c:
        docs = ct.templates(p)
        for i, d in enumerate(docs, 1):
            print(f"  {i}. {p.texts.fill(d.sections['RU'][0], p.state, plain=True)}")
        n = input("Какой конкурс запускаем (Enter: назад): ").strip()
        if not n.isdigit() or not 1 <= int(n) <= len(docs):
            return
        print("Приз лучше брать игровой: монеты, скин, кейс. Робуксы и подарочные карты не обещай: "
              "сначала проверь правила Roblox.")
        prize = ask("Приз: ", lambda v: 2 <= len(v) <= 100, "Напиши приз, до 100 знаков.")
        en = input("Приз по-английски (Enter: так же): ").strip()[:100] or prize
        days = int(ask("Сколько дней идёт, от 1 до 30: ", lambda v: v.isdigit() and 1 <= int(v) <= 30, "Число от 1 до 30."))
        doc = docs[int(n) - 1]
        end, extra = ct.prepare(p, doc, days, prize, en)
        print(f"\n{LINE}\n{p.texts.preview(doc, p.state, extra=extra)}\n{LINE}")
        if yes("Приз выдашь ты сам. Запускаем?"):
            with store.Lock():
                print("Запущен: " + ct.start(p, doc, end, extra))
        return
    print(f"Идёт: {c['name']}. Приз: {c['prize']}.")
    if ps.utcnow() < ps.dt.datetime.fromisoformat(c["end"]) and not yes("Срок ещё не вышел. Подводим итоги раньше?"):
        return
    rows = ct.tally(p, c)
    if not rows:
        print("Участников нет.")
        if yes("Закрыть конкурс без победителей и без поста?"):
            c["done"] = True
            p.b.save()
        return
    if c["kind"] == "giveaway":
        n = int(ask(f"Участников: {len(rows)}. Сколько победителей: ", lambda v: v.isdigit() and 1 <= int(v) <= 10,
                    "Число от 1 до 10."))
        win = ct.draw(p, rows, n)
        if not win:
            print("Никого из участников на сервере уже нет.")
            return
        print("Случайный выбор:")
        for w in win:
            print("  " + w["name"])
    else:
        for i, r in enumerate(rows[:10], 1):
            print(f"  {i}. {r['votes']} голосов, {r['name']}")
        print("Посмотри работы сам: голоса могли накрутить, а работа может быть чужой.")
        s = input("Номера победителей через пробел, первый занимает первое место (Enter: назад): ").split()
        if not s or any(not x.isdigit() or not 1 <= int(x) <= min(10, len(rows)) for x in s) or len(set(s)) != len(s):
            print("Итоги не подведены.")
            return
        win = [rows[int(x) - 1] for x in s[:3]]
    if yes("Публикуем итоги?"):
        with store.Lock():
            url, given = ct.finish(p, c, win)
        print("Опубликовано: " + url)
        print("Роль «Победитель» выдана." if given else "Роль «Победитель» выдай сам: у бота нет на это прав.")
        print("Не забудь выдать приз в игре.")


def title(p, d):
    kind = "POLL" if "POLL" in d.sections else "RU"
    return ("Опрос: " if kind == "POLL" else "") + p.texts.fill(d.sections[kind][0], p.state, plain=True)


def open_posts(ask=True) -> ps.Posts:
    st = Settings()
    gid = store.read("current").get("guild")
    if not gid:
        raise Stop("Сначала запусти 1_setup.bat: он создаёт каналы.")
    b = Builder(get_api(ask), gid, st)
    b.check_texts()
    b.load()
    return ps.Posts(b)


def cmd_tick() -> int:
    from time import strftime
    code = 0
    try:
        with store.Lock():
            result = open_posts(ask=False).tick()
    except store.Busy:
        return 0
    except (da.ApiError, da.Unclear, TextError, Stop) as e:
        result, code = "ошибка: " + da.explain(e), 1
    except Exception as e:  # чтобы причина осталась в журнале, а не пропала вместе с окном
        result, code = f"ошибка программы: {type(e).__name__}", 1
    store.write("last_run", {"at": strftime("%d.%m %H:%M"), "result": result})
    if result != "нового нет":
        store.log(result)
    return code


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "setup"
    if cmd == "tick":
        return cmd_tick()
    try:
        if cmd == "setup":
            cmd_setup("--restore" in sys.argv)
        elif cmd == "posts":
            p = open_posts()
            while menu(p):
                p = ps.Posts(Builder(p.api, p.b.gid, p.texts.st))  # перечитать память и тексты
                p.b.load()
        else:
            print("Запускай 1_setup.bat или 2_posts.bat")
            return 2
        return 0
    except Stop as e:
        print(f"\n{e}")
    except store.Busy:
        print("\nСейчас работает другой запуск. Подожди минуту и попробуй снова.")
    except (da.ApiError, da.Unclear, TextError) as e:
        print("\nНе получилось: " + da.explain(e))
        print("Всё, что уже сделано, сохранено. Повторный запуск продолжит с этого места.")
    except (KeyboardInterrupt, EOFError):
        print("\nОстановлено. Повторный запуск продолжит с этого места.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
