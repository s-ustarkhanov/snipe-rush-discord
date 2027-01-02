"use strict";
// ================================================================ мелочи

const $ = s => document.querySelector(s);
function h(tag, props, ...kids) {
  const [name, ...cls] = tag.split("."), el = document.createElement(name || "div");
  if (cls.length) el.className = cls.join(" ");
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className += " " + v;
    else if (k in el && k !== "list" && k !== "style") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(9).filter(x => x != null && x !== false));
  return el;
}
const btn = (text, fn, cls = "", props = {}) => h("button.btn", { type: "button", class: cls, ...props, onclick: async e => {
  const b = e.currentTarget; b.disabled = true;
  try { await fn(e); } catch (x) { oops(x); } finally { b.disabled = false; }
} }, text);
function toast(text, bad) {
  const t = h("div.toast", { class: bad ? "bad" : "" }, text);
  $("#toasts").append(t); setTimeout(() => t.remove(), bad ? 9000 : 4200);
}
const oops = e => { if (!e || e.login) return; toast(e.message || String(e), true); };
const pad = n => String(n).padStart(2, "0");
function when(iso) {
  const d = new Date(iso), s = (Date.now() - d) / 1000;
  if (s >= 0 && s < 60) return "только что";
  if (s >= 0 && s < 3600) return Math.floor(s / 60) + " мин назад";
  const day = x => new Date(x.getFullYear(), x.getMonth(), x.getDate()), t = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  const diff = Math.round((day(d) - day(new Date())) / 864e5);
  if (diff === 0) return "сегодня " + t;
  if (diff === -1) return "вчера " + t;
  if (diff === 1) return "завтра " + t;
  return `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()} ${t}`;
}
const hash = n => /^[\p{L}\p{N}_-]/u.test(n || "") ? "#" + n : n || "";   // «📢・news» уже со значком
const plain = t => String(t || "").replace(/\*\*/g, "").replace(/<#(\d+)>/g, (_, i) => hash(chan(i)?.name || "канал"));
const date = iso => { const d = new Date(iso); return `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()}`; };
function many(n, one, few, lots) {
  const a = n % 100, b = n % 10;
  return n + " " + (a > 10 && a < 20 ? lots : b === 1 ? one : b > 1 && b < 5 ? few : lots);
}

// ================================================================ связь

const local = /(?:^|#|&)k=([\w-]+)/.exec(location.hash)?.[1];   // проверка на своём компьютере
let main = null, auto = null;
function engine() {
  const w = new Worker("/engine.js", { type: "module" }), waits = new Map();
  let n = 0, up;
  const ready = new Promise((ok, no) => { up = { ok, no }; });
  ready.catch(() => {});
  w.onmessage = ({ data }) => {
    if (data.ready) up.ok();
    else if (data.broken) up.no(new Error("Пульт не загрузился: " + data.broken));
    else { waits.get(data.id)?.(data.answer); waits.delete(data.id); }
  };
  w.onerror = () => up.no(new Error("Пульт не загрузился. Обнови страницу."));
  const me = { ready, up: false, call: (name, args) => new Promise(ok => { waits.set(++n, ok); w.postMessage({ id: n, name, args }); }), stop: () => w.terminate() };
  ready.then(() => { me.up = true; }, () => {});
  return me;
}
// Пока мотор заводится, показываем то, что видели в прошлый раз, а потом обновляем.
const READS = new Set(["status", "names", "overview", "threads", "clips", "prizes", "contest", "queue", "recent", "plan", "team", "shield", "people", "log", "earned", "bans", "events"]);
const memo = (name, args) => "c:" + name + JSON.stringify(args);
const forget = () => Object.keys(localStorage).filter(k => k.startsWith("c:")).forEach(k => localStorage.removeItem(k));
async function api(name, args = {}, from = main) {
  let a;
  if (local) {
    const r = await fetch("/api/" + name, { method: "POST", headers: { "Content-Type": "application/json", "X-Key": local }, body: JSON.stringify(args) });
    const v = await r.json(); a = r.ok ? { ok: true, result: v } : { ok: false, error: v.error };
  } else {
    if (from === main && !main.up && READS.has(name) && !args.do) { const old = localStorage.getItem(memo(name, args)); if (old) { S.old = true; return JSON.parse(old); } }
    await from.ready; a = await from.call(name, args);
    if (a.ok && READS.has(name) && !args.do) try { const v = JSON.stringify(a.result); if (v.length < 3e5) localStorage.setItem(memo(name, args), v); } catch { forget(); }
  }
  if (a.ok) return a.result;
  if (a.login) { enter(); throw Object.assign(new Error(a.error), { login: true }); }
  throw new Error(a.error);
}
const site = (path, body) => fetch(path, { method: "POST", headers: { "X-Panel": "1", "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });

// ================================================================ общие данные

let S = { status: null, names: { channels: [], roles: [], keys: {} }, waiting: { help: 0, team: 0, bugs: 0, ideas: 0 } };
const chan = id => S.names.channels.find(c => c.id === id);
const role = id => S.names.roles.find(r => r.id === id);
const keyName = { news: "Новости", updates: "Обновления", contests: "Конкурсы", chat: "Чат", lfg: "Поиск команды", clips: "Клипы", art: "Арт" };
const langOf = id => { const k = Object.entries(S.names.keys).find(([, v]) => v === id)?.[0] || ""; return k.endsWith(".ru") ? "RU" : k.endsWith(".en") ? "EN" : ""; };
// Цвет роли выбран для тёмного Discord, на белом фоне светлые цвета делаем гуще, чтобы имя читалось.
const color = (n, text) => {
  if (!n) return "var(--mute)";
  let c = [n >> 16 & 255, n >> 8 & 255, n & 255];
  if (text && document.documentElement.dataset.theme !== "dark") while (c[0] * .299 + c[1] * .587 + c[2] * .114 > 125) c = c.map(x => x * .93);
  return `rgb(${c.map(Math.round).join()})`;
};
async function names(now) { S.names = await api("names", { now }); }

function ava(u, small) {
  const el = h("span.ava", { class: small ? "s" : "" }, (u.name || "?").slice(0, 1).toUpperCase());
  if (u.avatar) {
    const img = h("img", { alt: "", loading: "lazy", src: `https://cdn.discordapp.com/avatars/${u.id}/${u.avatar}.png?size=64` });
    img.onerror = () => img.remove(); el.prepend(img); el.lastChild.nodeType === 3 && img.addEventListener("load", () => { while (img.nextSibling) img.nextSibling.remove(); });
  }
  return el;
}

// Разметка Discord: всё чужое вставляется только как текст.
const RX = /```(?:\w*\n)?([\s\S]+?)```|`([^`\n]+)`|\*\*([\s\S]+?)\*\*|__([\s\S]+?)__|~~([\s\S]+?)~~|\*([^*\n]+)\*|\[([^\]\n]+)\]\((https:\/\/[^\s)]+)\)|<(https:\/\/[^\s>]+)>|(https:\/\/[^\s<]+)|<@!?(\d+)>|<@&(\d+)>|<#(\d+)>|<t:(\d+)(?::\w)?>|<id:(\w+)>|<a?:(\w+):(\d+)>|(@everyone|@here)/g;
function rich(text, men = {}) {
  const out = []; let at = 0;
  const link = (t, u) => h("a", { href: u, target: "_blank", rel: "noopener noreferrer" }, t), m = t => h("span.men", {}, t);
  for (const g of String(text || "").matchAll(RX)) {
    if (g.index > at) out.push(text.slice(at, g.index));
    at = g.index + g[0].length;
    if (g[1]) out.push(h("pre", {}, g[1].trim()));
    else if (g[2]) out.push(h("code", {}, g[2]));
    else if (g[3]) out.push(h("b", {}, rich(g[3], men)));
    else if (g[4]) out.push(h("u", {}, rich(g[4], men)));
    else if (g[5]) out.push(h("s", {}, rich(g[5], men)));
    else if (g[6]) out.push(h("i", {}, rich(g[6], men)));
    else if (g[7]) out.push(link(g[7], g[8]));
    else if (g[9] || g[10]) out.push(link(g[9] || g[10], g[9] || g[10]));
    else if (g[11]) out.push(m("@" + (men[g[11]] || (g[11] === S.status?.bot?.id ? S.status.bot.name : "игрок"))));
    else if (g[12]) out.push(m("@" + (role(g[12])?.name || "роль")));
    else if (g[13]) out.push(m(hash(chan(g[13])?.name || "канал")));
    else if (g[14]) out.push(m(when(Number(g[14]) * 1000)));
    else if (g[15]) out.push(m({ customize: "Каналы и роли", browse: "Обзор каналов", guide: "Путеводитель" }[g[15]] || g[15]));
    else if (g[16]) out.push(h("img", { alt: g[16], width: 20, height: 20, src: `https://cdn.discordapp.com/emojis/${g[17]}.png?size=32` }));
    else if (g[18]) out.push(m(g[18]));
  }
  if (at < String(text || "").length) out.push(text.slice(at));
  return out;
}
const safe = u => /^(https:\/\/|data:image\/|blob:|\/images\/)/.test(u || "") ? u : "";
function embed(e) {
  return h("div.embed", { style: `border-left-color:${color(e.color)}` }, safe(e.image) && h("img", { src: safe(e.image), alt: "", loading: "lazy" }), e.title && h("h3", {}, rich(e.title)), e.text && h("div.text", {}, rich(e.text)),
    e.footer && h("small", {}, e.footer));
}
function file(f) {
  const t = f.content_type || "", u = safe(f.url);
  if (t.startsWith("image/")) return h("a", { href: u, target: "_blank", rel: "noopener noreferrer" }, h("img.pic", { src: u, alt: f.filename, loading: "lazy" }));
  if (t.startsWith("video/")) return h("video.pic", { src: u, controls: true, preload: "metadata" });
  return h("div", {}, h("a", { href: u, target: "_blank", rel: "noopener noreferrer" }, "📎 " + f.filename));
}

// ================================================================ окна

function modal(title, body, buttons, wide) {
  const shade = h("div.shade", { onclick: e => e.target === shade && close() }), prev = document.activeElement;
  const close = () => { shade.remove(); removeEventListener("keydown", esc); prev?.focus?.(); };
  const esc = e => e.key === "Escape" && close();
  addEventListener("keydown", esc);
  const box = h("div.modal", { role: "dialog", "aria-modal": "true", "aria-label": title, class: wide ? "wide" : "" }, h("h2", {}, title), body,
    h("div.end", {}, btn("Закрыть", close, "ghost"), ...(buttons || []).map(([t, fn, cls]) => btn(t, async () => { if (await fn() !== false) close(); }, cls))));
  shade.append(box); document.body.append(shade); (box.querySelector("input,textarea,select") || box.querySelector("button"))?.focus();
  return { close, box };
}
const sure = (title, text, yes, fn, cls = "red") => modal(title, h("p.text", {}, text), [[yes, fn, cls]]);
const field = (label, el) => h("label", { style: "display:block;margin-bottom:12px" }, h("span.f", {}, label), el);
const check = (label, on, fn) => h("label.chk", {}, h("input", { type: "checkbox", checked: on, onchange: e => fn?.(e.target.checked) }), label);
function tabs(items, now, pick) {
  return h("div.tabs", { role: "tablist" }, items.map(([k, t]) => h("button", { type: "button", role: "tab", "aria-selected": String(k === now), class: k === now ? "on" : "", onclick: () => pick(k) }, t)));
}
const choose = (items, now, fn) => h("select", { onchange: e => fn?.(e.target.value) }, items.map(([v, t]) => h("option", { value: v, selected: v === now }, t)));
const none = (title, text) => h("div.empty", {}, h("b", {}, title), text);
const copy = async t => { await navigator.clipboard.writeText(t); toast("Скопировано"); };

// ================================================================ сообщения

function message(m, channel, on = {}) {
  const u = m.author, mine = u.me;
  const acts = h("div.acts", {},
    on.reply && h("button", { title: "Ответить", onclick: () => on.reply(m) }, "↩"),
    h("button", { title: "Поставить 👍", onclick: async () => { try { await api("react", { channel, id: m.id, emoji: "👍", on: !m.reactions.find(r => r.emoji === "👍")?.me }); on.again?.(); } catch (e) { oops(e); } } }, "👍"),
    mine && m.type === 0 && h("button", { title: "Исправить", onclick: () => edit(m, channel, on.again) }, "✏️"),
    h("button", { title: m.pinned ? "Открепить" : "Закрепить", onclick: async () => { try { await api("pin", { channel, id: m.id, on: !m.pinned }); toast(m.pinned ? "Откреплено" : "Закреплено"); on.again?.(); } catch (e) { oops(e); } } }, "📌"),
    h("button", { title: "Удалить", onclick: () => sure("Удалить сообщение?", `${u.name}: ${m.text.slice(0, 200) || "пост или картинка"}\n\nВернуть его нельзя.`, "Удалить", async () => { await api("delete", { channel, id: m.id }); toast("Удалено"); on.again?.(); }) }, "🗑"));
  const sys = { 7: "зашёл(ла) на сервер", 6: "закрепил(а) сообщение", 18: "создал(а) ветку", 24: "сообщение остановил фильтр" }[m.type];
  return h("div.msg", {}, ava(u), h("div.body", {},
    m.reply && h("div.quote", {}, m.reply.name + ": ", m.reply.text || "вложение"),
    h("div", {}, h("button.who", { type: "button", class: mine ? "me" : "", onclick: () => person(u.id) }, u.name), u.bot && h("span.pill", { style: "margin-left:7px" }, "бот"), h("time", {}, when(m.at), m.edited ? ", исправлено" : "", m.pinned ? " 📌" : "")),
    sys ? h("div.sub", {}, sys) : m.text && h("div.text", {}, rich(m.text, m.mentions)),
    m.files.map(file), m.embeds.filter(e => e.title || e.text || e.image).map(embed),
    m.buttons.filter(b => b.url).map(b => h("a.linkbtn", { href: safe(b.url), target: "_blank", rel: "noopener noreferrer" }, b.label)),
    m.reactions.length > 0 && h("div", {}, m.reactions.map(r => h("span.react", {}, r.emoji + " " + r.count)))), acts);
}
function edit(m, channel, again) {
  const post = m.embeds.find(e => e.title);
  const title = h("input", { type: "text", value: post?.title || "", maxLength: 256 }), text = h("textarea", { rows: 9, value: post ? post.text || "" : m.text });
  modal("Исправить", h("div", {}, post && field("Заголовок", title), field("Текст", text)), [["Сохранить", async () => {
    await api("edit", post ? { channel, id: m.id, title: title.value, text: text.value } : { channel, id: m.id, text: text.value }); toast("Исправлено"); again?.();
  }, "main"]], true);
}
function pickImage(done) {
  const f = h("input", { type: "file", accept: "image/png,image/jpeg", onchange: () => {
    const x = f.files[0]; if (!x) return;
    if (x.size > 8e6) return toast("Картинка больше 8 МБ, уменьши её", true);
    const r = new FileReader(); r.onload = () => done(r.result); r.readAsDataURL(x);
  } });
  f.click();
}
// Лента сообщений с полем ответа: для чатов и для обращений.
function talk(channel, { top, quick, hint } = {}) {
  let list = [], more = false, reply = null, image = null, busy = false, dead = false, sig = "";
  const box = h("div.chat", { tabindex: "0", "aria-label": "Сообщения" }), info = h("div.row.sub", {}), text = h("textarea", { placeholder: hint || "Написать от имени бота", rows: 2,
    onkeydown: e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send.click(); } } });
  const note = () => { info.replaceChildren(...[reply && h("span.pill", {}, "ответ: " + reply.author.name), image && h("span.pill.ok", {}, "картинка приложена"), (reply || image) && h("button.btn.sm.ghost", { type: "button", onclick: () => { reply = image = null; note(); } }, "убрать")].filter(Boolean)); };
  const on = { reply: m => { reply = m; note(); text.focus(); }, again: () => load() };
  async function load(older) {
    if (busy || dead) return; busy = true;
    try {
      const r = await api("messages", { channel, before: older ? list[0]?.id : null });
      if (dead) return;
      const low = box.scrollHeight - box.scrollTop - box.clientHeight < 90, was = box.scrollHeight;
      if (older) { list = r.messages.concat(list); more = r.more; }
      else { const old = list.filter(m => r.messages.length && BigInt(m.id) < BigInt(r.messages[0].id)); more = old.length ? more : r.more; list = old.concat(r.messages); }
      const s = JSON.stringify(list); if (s === sig) return; const first = !sig; sig = s;
      box.replaceChildren(...[more && h("div", { style: "text-align:center" }, btn("Показать раньше", () => load(true), "sm ghost")), ...(list.length ? list.map(m => message(m, channel, on)) : [none("Здесь пока пусто", "Первое сообщение появится тут само.")])].filter(Boolean));
      if (older) box.scrollTop = box.scrollHeight - was; else if (first || low) box.scrollTop = box.scrollHeight;
    } catch (e) { if (!sig) box.replaceChildren(none("Не открылось", e.message)); } finally { busy = false; }
  }
  const send = btn("Отправить", async () => {
    if (!text.value.trim() && !image) return;
    await api("send", { channel, text: text.value, reply: reply?.id, image }); text.value = ""; reply = image = null; note(); await load(); box.scrollTop = box.scrollHeight;
  }, "main");
  const el = h("div.card", {}, top && h("div.top", {}, top), box, h("div.write", {}, info, quick && h("div.row", { style: "margin-bottom:8px" }, quick.map(([t, v]) => h("button.btn.sm", { type: "button", title: v, onclick: () => { text.value = v; text.focus(); } }, t))),
    h("div.row.nowrap", {}, h("button.btn", { type: "button", title: "Приложить картинку", "aria-label": "Приложить картинку", onclick: () => pickImage(v => { image = v; note(); }) }, "🖼"), h("div.grow", {}, text), send)));
  load(); const t = setInterval(() => document.hidden || load(), 9000);
  return { el, stop: () => { dead = true; clearInterval(t); }, load };
}

// ================================================================ разделы

const main$ = $("#main"); let leave = () => {}, page = "";
const head = (title, sub, ...right) => h("div.head", {}, h("div", {}, h("h1", {}, title), sub && h("div.sub", {}, sub)), h("div.sp"), right, page && page !== "guide" && h("button.btn.ghost", { type: "button", title: "Как работать с этим разделом", "aria-label": "Как работать с этим разделом", onclick: () => go("guide", page) }, "?"));
// Инструкция лежит отдельным файлом и грузится, только когда её открыли.
async function guide(section) {
  if (!window.guideView) await new Promise((ok, no) => document.head.append(h("script", { src: "/guide.js", onload: ok, onerror: () => no(new Error("Проверь интернет и попробуй ещё раз.")) })));
  if (still("guide")) await window.guideView(section);
}
function show(...x) { main$.replaceChildren(...x.flat().filter(Boolean)); }
const loading = title => show(head(title), h("div.grid.g4.ghosts", {}, [1, 2, 3, 4].map(() => h("div.card"))), h("div.grid.g2.ghosts", { style: "margin-top:16px" }, [1, 2].map(() => h("div.card", { style: "min-height:240px" }))));

const VIEWS = {
  home: ["🏠", "Обзор", home], help: ["🛟", "Жалобы", (...a) => threads("help", ...a)], apps: ["📋", "Заявки", (...a) => threads("team", ...a)], bugs: ["🐞", "Баги и идеи", (...a) => threads("bugs", ...a)], chats: ["💬", "Чаты", chats],
  posts: ["📣", "Посты", posts], clips: ["🎬", "Клипы и конкурсы", clips], people: ["👥", "Люди", people], crew: ["👮", "Команда", crew], shield: ["🛡️", "Защита", shield], events: ["📅", "События", events], channels: ["🗂", "Каналы и роли", channels], log: ["📜", "Журнал", journal], guide: ["📖", "Инструкция", guide] };
async function go(id, ...a) {
  leave(); leave = () => {}; page = id; go.args = a; side(); main$.scrollTop = 0;
  if (!local) history.replaceState(null, "", "#" + id);
  const mine = Symbol(); go.now = mine;
  try { await VIEWS[id][2](...a); } catch (e) { oops(e); if (go.now === mine && !e.login) show(head(VIEWS[id][1]), h("div.card", {}, none("Не открылось", e.message), h("div", { style: "text-align:center" }, btn("Попробовать ещё раз", () => go(id, ...a))))); }
}
const still = id => page === id, dark = () => document.documentElement.dataset.theme === "dark";
function flipTheme() {
  const d = !dark(); if (d) document.documentElement.dataset.theme = "dark"; else delete document.documentElement.dataset.theme;
  localStorage.setItem("theme", d ? "dark" : "light"); side(); if (page === "people" || page === "channels") go(page, ...go.args);
}
function side() {
  const g = S.status?.guild; if (!g) return $("#side").replaceChildren();
  const w = S.waiting, hot = { help: w.help, apps: w.team || 0, bugs: w.bugs + w.ideas };
  $("#side").replaceChildren(h("div.brand", {}, h("img", { src: "/icon.png", alt: "" }), h("div", {}, h("b", {}, g.name), h("small", {}, g.members ? many(g.members, "человек", "человека", "человек") + (g.online ? `, онлайн ${g.online}` : "") : "Discord"))),
    ...Object.entries(VIEWS).map(([id, [i, t]]) => h("button.nav", { type: "button", title: t, "aria-current": page === id ? "page" : null, class: page === id ? "on" : "", onclick: () => go(id) }, h("i", { "aria-hidden": "true" }, i), h("span", {}, t), hot[id] > 0 && h("b.badge", { title: "Ждут ответа" }, hot[id]))),
    h("div.foot", {}, h("span.dot", { class: /ошибка|сбой/.test(S.status.last?.result) ? "bad" : "" }), "Бот " + S.status.bot.name, h("br"), S.status.last?.result ? "Проверка: " + S.status.last.result : "", h("div", { style: "margin-top:8px" },
      !local && h("button.btn.sm.ghost", { type: "button", onclick: async () => { forget(); await site("/auth/logout"); location.reload(); } }, "Выйти"), " ", h("button.btn.sm.ghost", { type: "button", title: "Светлая или тёмная тема", onclick: flipTheme }, dark() ? "☀️ Светлая" : "🌙 Тёмная"))));
  const all = hot.help + hot.apps + hot.bugs; document.title = (all ? `(${all}) ` : "") + "SNIPE RUSH Пульт";
}

// ---------------------------------------------------------------- обзор

async function home() {
  loading("Обзор");
  async function draw() {
    const o = await api("overview"); if (!still("home")) return;
    S.waiting = { help: o.help.waiting.length, team: o.team.waiting.length, bugs: o.bugs.waiting.length, ideas: o.ideas.waiting.length }; side();
    const wait = ["help", "team", "bugs", "ideas"].flatMap(k => o[k].waiting.map(t => ({ ...t, kind: k })));
    const stat = (n, t, s, to, hot) => h("button.card.stat", { type: "button", class: hot ? "hot" : "", onclick: () => go(...to) }, h("b.num", {}, n), t, h("br"), h("small", {}, s));
    show(head("Обзор", "Что происходит на сервере", btn("Новый пост", () => go("posts"), "main")),
      h("div.grid.g4", {}, stat(o.help.open, "Жалобы", o.help.waiting.length ? many(o.help.waiting.length, "ждёт ответа", "ждут ответа", "ждут ответа") : o.help.open ? "все с ответом" : "новых нет", ["help"], o.help.waiting.length),
        stat(o.bugs.open, "Баги", o.bugs.waiting.length ? many(o.bugs.waiting.length, "без ответа", "без ответа", "без ответа") : o.bugs.open ? "все с ответом" : "новых нет", ["bugs"], o.bugs.waiting.length),
        stat(o.ideas.open, "Идеи", o.ideas.waiting.length ? many(o.ideas.waiting.length, "без ответа", "без ответа", "без ответа") : o.ideas.open ? "все с ответом" : "новых нет", ["bugs"], o.ideas.waiting.length),
        stat(o.blocked.length, "Остановил фильтр", "за 7 дней", ["shield"])), boostBar(),
      h("div.grid.g2", { style: "margin-top:16px" },
        h("div.card", {}, h("h2", {}, "Ждут твоего ответа"), wait.length ? wait.map(t => h("button.item", { type: "button", onclick: () => go({ help: "help", team: "apps" }[t.kind] || "bugs", t.id, t.kind) }, h("b", {}, { help: "", team: "", bugs: "🐞 ", ideas: "💡 " }[t.kind] + t.name), h("p", {}, `${t.last.author}: ${t.last.text || "вложение"}`), h("p", {}, `${t.lang.toUpperCase()}, ${when(t.at)}`))) : none("Всё отвечено", "Новые жалобы, заявки, баги и идеи появятся здесь.")),
        h("div.card", {}, h("h2", {}, "Ближайшие посты"), o.queue.length ? o.queue.map(q => h("div.line", {}, h("div.grow", {}, h("b", {}, (q.en.title || q.ru.title) || "Без заголовка"), h("div.sub", {}, `${keyName[q.channel]}, ${when(q.at)}${q.repeat ? ", повтор" : ""}`)))) : none("Ничего не запланировано", "Запланированный пост выйдет сам, даже если пульт закрыт."),
          o.contest && h("div.line", {}, h("div.grow", {}, h("b", {}, "🏆 " + o.contest.name), h("div.sub", {}, `Идёт до ${when(o.contest.end)}`)), btn("Открыть", () => go("clips", "contest"), "sm")),
          o.earned > 0 && h("div.line", {}, h("div.grow", {}, h("b", {}, "🎖 Роли за активность"), h("div.sub", {}, many(o.earned, "человек заслужил", "человека заслужили", "человек заслужили") + " роль")), btn("Решить", () => go("clips", "roles"), "sm"))),
        h("div.card", {}, h("h2", {}, "Последние сообщения"), o.recent.length ? o.recent.slice(0, 8).map(m => h("button.item", { type: "button", onclick: () => go("chats", m.channel) }, h("b", {}, m.author.name), h("p", {}, m.text || (m.files.length ? "📎 " + m.files[0].filename : "вложение")), h("p", {}, `${hash(chan(m.channel)?.name)}, ${when(m.at)}`))) : none("Пока тихо", "Здесь появятся сообщения из чатов и клипов.")),
        h("div.card", {}, h("h2", {}, "Что остановил фильтр"), o.blocked.length ? o.blocked.map(b => h("div.line", {}, h("div.grow", {}, h("b", {}, b.name), h("div.sub.text", {}, b.text || b.rule)), btn("Открыть", () => person(b.user), "sm"))) : none("Нарушений нет", "Мат, спам и чужие приглашения бот удаляет сам."))));
  }
  await draw(); const t = setInterval(() => document.hidden || draw().catch(() => {}), 45000); leave = () => clearInterval(t);
}

function boostBar() {
  const n = S.status.guild.boosts || 0, next = [2, 7, 14].find(x => x > n), level = [2, 7, 14].filter(x => n >= x).length;
  return h("button.card.boost", { type: "button", onclick: () => go("chats", S.names.keys["boosts.ru"]) }, h("b", {}, `💜 Бусты: ${n}`), h("div.track", {}, h("i", { style: `width:${next ? Math.max(3, n / next * 100) : 100}%` })), h("span.sub", {}, next ? `до уровня ${level + 1} ещё ${next - n}` : "самый высокий уровень"));
}

// ---------------------------------------------------------------- жалобы, баги, идеи

const QUICK = { EN: [["Разбираемся", "Thanks for the report! We're looking into it."], ["Нужны детали", "Thanks! Please send the player's Roblox username and a screenshot or video if you have one."], ["Наказан", "We checked it and took action. Thank you for helping!"], ["Не нарушение", "We checked it and didn't find a rule break this time. If it happens again, please send a video."], ["Починили", "This is fixed now. Rejoin the game and tell us if you still see it."]],
  RU: [["Разбираемся", "Спасибо, что написал! Уже разбираемся."], ["Нужны детали", "Спасибо! Пришли ник игрока в Roblox и скриншот или видео, если есть."], ["Наказан", "Проверили и приняли меры. Спасибо за помощь!"], ["Не нарушение", "Проверили, нарушения в этот раз не нашли. Если повторится, пришли видео."], ["Починили", "Уже исправили. Перезайди в игру и напиши, если всё ещё повторяется."]] };
async function threads(kind, open, sub) {
  kind = sub || kind; let closed = false, rows = [], cur = null, room = null;
  const nav = { help: "help", team: "apps" }[kind] || "bugs", secret = kind === "help" || kind === "team", list = h("div.list", {}), right = h("div", { style: "min-height:0;display:grid" }), bar = h("div.row", {});
  const title = { help: "Жалобы", team: "Заявки", bugs: "Баги", ideas: "Идеи" };
  const stop = () => room?.stop(); leave = () => { stop(); clearInterval(t); };
  function pick(x) {
    stop(); cur = x; paint();
    const top = [h("div.grow", {}, h("h2", {}, x.name), h("div.sub", {}, `${x.lang === "ru" ? "РУССКИЙ" : "ENGLISH"}, начато ${when(new Date(Number((BigInt(x.id) >> 22n) + 1420070400000n)))}`)), x.owner && btn("Автор", () => person(x.owner), "sm"), !secret && btn("Метки", () => tagsOf(x), "sm"),
      x.want && !closed && btn("Ответить на заявку", () => decide(x, async () => { cur = null; stop(); right.replaceChildren(h("div.card", {}, none("Готово", "Заявка ушла в «Закрытые»."))); await load(); }), "sm main"),
      btn(closed ? "Открыть снова" : "Решено", async () => { await api("close", { id: x.id, done: !closed }); toast(closed ? "Снова открыто" : "Закрыто. Найти можно во вкладке «Закрытые»"); cur = null; stop(); right.replaceChildren(h("div.card", {}, none("Выбери обращение", "Слева список."))); await load(); }, closed || x.want ? "sm" : "sm main")];
    room = talk(x.id, { top, quick: QUICK[x.lang.toUpperCase()], hint: "Ответить от имени бота" }); right.replaceChildren(room.el);
  }
  function paint() {
    list.replaceChildren(...(rows.length ? rows.map(x => h("button.item", { type: "button", class: cur?.id === x.id ? "on" : "", onclick: () => pick(x) }, h("b", {}, x.name), h("p", {}, x.last.author ? `${x.last.author}: ${x.last.text || "вложение"}` : "без сообщений"),
      h("p", {}, h("span.pill", {}, x.lang.toUpperCase()), " ", x.waiting ? h("span.pill.wait", {}, "ждёт ответа") : !closed && h("span.pill.ok", {}, "отвечено"), " ", x.tags.map(t => h("span.pill", { style: "margin-right:4px" }, t)), when(x.at)))) : [none(closed ? "Закрытых нет" : "Пусто", closed ? "" : kind === "help" ? "Игроки пишут сюда из канала «жалобы»." : kind === "team" ? "Заявки приходят из канала «набор-в-команду»." : "Новые темы появятся здесь сами.")]));
  }
  async function load() { rows = (await api("threads", { kind, closed })).threads; if (!still(nav)) return; if (!closed) { S.waiting[kind] = rows.filter(r => r.waiting).length; side(); } paint(); }
  const tabsRow = () => bar.replaceChildren(...[nav === "bugs" && tabs([["bugs", "Баги"], ["ideas", "Идеи"]], kind, k => go("bugs", null, k)), tabs([["open", "Открытые"], ["closed", "Закрытые"]], closed ? "closed" : "open", async k => { closed = k === "closed"; tabsRow(); list.replaceChildren(none("Загружаю", "")); await load().catch(oops); })].filter(Boolean));
  tabsRow(); list.append(none("Загружаю", "")); right.append(h("div.card", {}, none("Выбери обращение", "Слева список. Ответ уйдёт от имени бота.")));
  show(head(title[kind], kind === "help" ? "Их видят только автор и команда" : kind === "team" ? "Кто хочет в команду и жалобы на команду. Видишь только ты" : "Из русской и английской папок", bar), h("div.split", {}, h("div.card", {}, list), right));
  const t = setInterval(() => document.hidden || closed || load().catch(() => {}), 20000);
  await load(); const first = rows.find(r => r.id === open) || rows.find(r => r.waiting); if (first && innerWidth > 860 || open && first) pick(first);
}
const JOBS = { helper: ["🤝 Хелпер", "Помогает новичкам, наказывать не может."], mod: ["🛡️ Модератор", "Сможет удалять чужие сообщения, давать тайм-аут и выгонять. Банить не сможет."], youtuber: ["▶️ Ютубер", "Получит роль YouTuber и место отдельно в списке."], streamer: ["🔴 Стример", "Получит роль Streamer и место отдельно в списке."], creator: ["🎥 Контент-мейкер", "Общая роль для всех, кто снимает про игру."] };
function decide(x, done) {
  let role = x.want === "mod" ? "helper" : x.want; const own = h("textarea", { placeholder: "Можно оставить пустым: бот напишет готовый вежливый ответ на языке игрока.", style: "min-height:80px" }), note = h("p.sub", {}), pick = h("div.row", {});
  const paint = () => { pick.replaceChildren(...[...(["youtuber", "streamer", "creator"].includes(x.want) ? ["youtuber", "streamer", "creator"] : ["helper", "mod"]), ""].map(k => h("button.btn", { type: "button", class: role === k ? "main" : "", "aria-pressed": String(role === k), onclick: () => { role = k; paint(); } }, k ? JOBS[k][0] : "Отказать"))); note.textContent = role ? JOBS[role][1] : "Бот вежливо откажет и предложит попробовать через месяц."; };
  paint(); modal(x.name, h("div", {}, x.want === "mod" && h("p.sub", {}, "Новичка лучше сначала взять хелпером на пару недель, а потом поднять."), pick, note, h("label.f", {}, "Свой ответ"), own),
    [["Отправить ответ", async () => { await api("decide", { id: x.id, role: role || null, text: own.value }); toast(role ? "Принят, роль выдана" : "Отказ отправлен"); await done(); }, "main"]]);
}
async function tagsOf(x) {
  const { tags } = await api("tags", { id: x.id }), on = new Set(tags.filter(t => t.on).map(t => t.name));
  modal("Метки", h("div", {}, tags.map(t => h("div", { style: "margin:8px 0" }, check(`${t.emoji || ""} ${t.name}`, t.on, v => v ? on.add(t.name) : on.delete(t.name))))), [["Сохранить", async () => { await api("tags", { id: x.id, set: [...on] }); toast("Метки обновлены"); }, "main"]]);
}

// ---------------------------------------------------------------- чаты

async function chats(open) {
  const list = h("div.list", {}), right = h("div", { style: "min-height:0;display:grid" }); let room = null, cur = open || S.names.keys["chat.en"];
  const cats = S.names.channels.filter(c => c.type === 4).sort((a, b) => a.position - b.position), rows = p => S.names.channels.filter(c => c.parent_id === p && [0, 5].includes(c.type) && c.id !== S.names.keys["bot-data"]).sort((a, b) => a.position - b.position);
  function pick(id) { room?.stop(); cur = id; const c = chan(id); room = talk(id, { top: [h("div.grow", {}, h("h2", {}, hash(c?.name)), h("div.sub", {}, plain(c?.topic).slice(0, 110))), btn("Настроить", () => channelEdit(c), "sm")] }); right.replaceChildren(room.el); paint(); }
  const paint = () => list.replaceChildren(...cats.flatMap(k => { const r = rows(k.id); return r.length ? [h("div.sub", { style: "padding:10px 12px 4px;font-size:12px;font-weight:700" }, k.name), ...r.map(c => h("button.item", { type: "button", style: "padding:7px 12px", class: c.id === cur ? "on" : "", onclick: () => pick(c.id) }, c.name))] : []; }));
  show(head("Чаты", "Читай и пиши от имени бота"), h("div.split", {}, h("div.card", {}, list), right)); leave = () => room?.stop();
  if (cur) pick(cur); else paint();
}

// ---------------------------------------------------------------- посты

const blank = () => ({ channel: "news", ping: "news", play: false, repeat: "", en: { title: "", text: "" }, ru: { title: "", text: "" }, poll: null, image: null, pic: null });
let draft = blank();
async function posts(tab = "new") {
  const bar = tabs([["new", "Написать"], ["queue", "Расписание"], ["sent", "Вышли"], ["plan", "План на месяц"]], tab, t => go("posts", t));
  show(head("Посты", "Выкладывай сразу или на нужное время", bar), h("div.card", {}, none("Загружаю", "")));
  const put = (...x) => still("posts") && main$.replaceChildren(main$.firstChild, ...x);
  if (tab === "new") return compose(put);
  if (tab === "queue") {
    const { items } = await api("queue"); const line = q => h("div.line", {}, q.image && h("img", { src: safe(q.image), alt: "", style: "width:92px;border-radius:8px" }), h("div.grow", {}, h("b", {}, q.en?.title || q.ru?.title || "Без заголовка"), h("div.sub", {}, `${keyName[q.channel]}${q.draft ? "" : ", " + when(q.at)}${{ day: ", каждый день", week: ", каждую неделю" }[q.repeat] || ""}`)),
      btn("Изменить", async () => { const img = q.image ? (await api("queue_image", { id: q.id })).image : null; draft = { ...blank(), ...q, repeat: q.repeat || "", image: img, pic: img, old: q.id, date: q.draft ? null : q.at }; go("posts"); }, "sm"),
      btn("Выложить сейчас", () => sure("Выложить сейчас?", `«${q.en?.title || q.ru?.title}» выйдет в «${keyName[q.channel]}» прямо сейчас.`, "Выложить", async () => { const img = q.image ? (await api("queue_image", { id: q.id })).image : null; await api("publish", { item: { ...q, repeat: null }, image: img }); await api("unqueue", { id: q.id }); toast("Пост вышел"); go("posts", "sent"); }, "main"), "sm"),
      btn("Удалить", () => sure("Удалить из расписания?", "Пост не выйдет. Вернуть его нельзя.", "Удалить", async () => { await api("unqueue", { id: q.id }); toast("Удалено"); go("posts", "queue"); }), "sm red"));
    const a = items.filter(q => !q.draft), d = items.filter(q => q.draft);
    return put(h("div.card", {}, h("h2", {}, "Выйдут сами"), a.length ? a.map(line) : none("Пока ничего", "Напиши пост и нажми «Запланировать». Он выйдет, даже если пульт закрыт.")), h("div.card", { style: "margin-top:16px" }, h("h2", {}, "Черновики"), d.length ? d.map(line) : none("Черновиков нет", "")));
  }
  if (tab === "sent") {
    const { posts: p } = await api("recent");
    return put(h("div.grid.g2", {}, p.length ? p.map(m => h("div.card", {}, h("div.sub", {}, `${hash(chan(m.channel)?.name)}, ${when(m.at)}`), message(m, m.channel, { again: () => go("posts", "sent") }))) : h("div.card", {}, none("Постов ещё не было", "Первый можно написать прямо сейчас."))));
  }
  const draw = async d => {
    const p = await api("plan", d ? { do: d } : {});
    put(h("div.card", {}, h("h2", {}, "Готовый план после открытия игры"), h("p.sub", {}, p.launch ? `Игра открыта ${date(p.launch)}. Посты выходят сами${p.paused ? ", но сейчас план на паузе" : ""}.` : "Когда игра откроется для всех, нажми кнопку: выйдет первый пост, а остальные пойдут по дням."),
      h("div.row", { style: "margin:12px 0" }, !p.launch && btn("Игра открыта, выложить первый пост", () => sure("Открываем игру?", "Первый пост выйдет на двух языках и позовёт всех. Проверь, что страница игры открывается без входа в Roblox.", "Выложить", () => draw("launch"), "main"), "main"), p.launch && btn(p.paused ? "Продолжить план" : "Поставить на паузу", () => draw(p.paused ? "resume" : "pause")), p.launch && btn("Выложить следующий сейчас", () => sure("Выложить следующий?", "Он выйдет раньше срока.", "Выложить", () => draw("next"), "main"))),
      p.rows.map((r, i) => h("div.line", {}, h("span.pill", { class: r.done ? "ok" : "" }, r.done ? "вышел" : r.at ? when(r.at) : i ? "день " + r.day : "первый"), h("div.grow", {}, (r.poll ? "Опрос: " : "") + r.title)))));
  };
  await draw();
}
async function compose(put) {
  const lib = compose.lib ||= await api("templates"), d = draft, right = h("div", {}), img = h("div", {});
  const see = () => {
    const one = (l, t) => { const x = d[l]; if (d.poll) return h("div.embed", {}, h("h3", {}, x.title || "Вопрос"), d.poll.answers.map(a => h("div.react", { style: "display:block;padding:6px 10px" }, `${a.emoji || "•"} ${a[l] || "ответ"}`)));
      return x.text.trim() ? [h("label.f", { style: "margin-top:12px" }, `${t}: ${hash(chan(S.names.keys[d.channel + "." + l])?.name || keyName[d.channel])}`), d.ping !== "no" && h("span.men", {}, d.ping === "all" && !(d.en.text.trim() && d.ru.text.trim()) ? "@everyone" : "@" + (l === "en" ? "English" : "Русский")), embed({ title: x.title || (l === "en" ? "📢 News" : "📢 Новости"), text: x.text.replace(/\{#([\w-]+)\}/g, (_, k) => `<#${S.names.keys[k + "." + l] || S.names.keys[k] || ""}>`), color: 0x5b8cff, image: d.pic && !(l === "en" && d.pic.startsWith("/images/")) ? d.pic : d.pic?.replace("/images/", "/images/en/"), footer: "SNIPE RUSH" }), d.play && h("span.linkbtn", {}, l === "en" ? "🎮 Play" : "🎮 Играть")] : null; };
    right.replaceChildren(h("h2", {}, "Как это будет выглядеть"), ...[one("en", "ENGLISH"), one("ru", "РУССКИЙ")].flat().filter(Boolean)); if (right.children.length < 2) right.append(none("Начни писать", "Здесь появится готовый пост."));
  };
  const pic = () => img.replaceChildren(h("div.row", {}, btn("Своя картинка", () => pickImage(v => { d.image = d.pic = v; pic(); see(); }), "sm"), btn("Из готовых", gallery, "sm"), d.pic && btn("Убрать", () => { d.image = d.pic = null; pic(); see(); }, "sm ghost"), d.pic && h("span.pill.ok", {}, "выбрана")));
  const gallery = () => { const m = modal("Готовые картинки", h("div.gallery", {}, lib.images.map(f => h("button", { type: "button", title: f, onclick: () => { d.image = "ready:" + f; d.pic = "/images/" + f; pic(); see(); m.close(); } }, h("img", { src: "/images/" + f, alt: f, loading: "lazy" })))), [], true); };
  const area = (l, t) => { const x = d[l]; return h("div.grow", {}, h("h3", { style: "margin-bottom:8px" }, t), h("input", { type: "text", "aria-label": "Заголовок " + t, placeholder: d.poll ? "Вопрос" : "Заголовок", value: x.title, maxLength: 250, oninput: e => { x.title = e.target.value; see(); } }), !d.poll && h("textarea", { "aria-label": "Текст " + t, style: "margin-top:8px", rows: 9, maxLength: 4000, placeholder: l === "en" ? "Text in English" : "Текст по-русски", value: x.text, oninput: e => { x.text = e.target.value; see(); } })); };
  const answers = () => h("div", { style: "margin-top:14px" }, h("h3", {}, "Ответы"), d.poll.answers.map((a, i) => h("div.row.nowrap", { style: "margin-top:8px" }, h("input", { type: "text", style: "width:58px", "aria-label": "Значок", placeholder: "🔥", value: a.emoji || "", oninput: e => { a.emoji = e.target.value; see(); } }), ...["en", "ru"].map(l => h("input", { type: "text", maxLength: 55, placeholder: l === "en" ? "Answer" : "Ответ", value: a[l], oninput: e => { a[l] = e.target.value; see(); } })), h("button.btn.sm.ghost", { type: "button", "aria-label": "Убрать ответ", onclick: () => { d.poll.answers.splice(i, 1); compose(put); } }, "✕"))),
    h("div.row", { style: "margin-top:10px" }, d.poll.answers.length < 10 && btn("Добавить ответ", () => { d.poll.answers.push({ en: "", ru: "" }); compose(put); }, "sm"), "Идёт", choose([["24", "1 день"], ["72", "3 дня"], ["168", "неделю"], ["336", "2 недели"]], String(d.poll.hours || 72), v => d.poll.hours = Number(v))));
  const at = new Date(d.date || Date.now() + 36e5), day = h("input", { type: "date", "aria-label": "Дата", value: `${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())}` }), time = h("input", { type: "time", "aria-label": "Время", value: `${pad(at.getHours())}:${pad(at.getMinutes())}` });
  const send = async extra => { const r = await api("publish", { item: { ...d, repeat: extra.at ? d.repeat : "" }, image: d.image, ...extra }); if (d.old) await api("unqueue", { id: d.old }).catch(() => {}); draft = blank(); return r; };
  const both = () => d.poll || (d.en.text.trim() && d.ru.text.trim());
  const form = h("div.card", {}, h("div.row", {}, choose([["", "Начать с готового текста…"], ...lib.templates.map((t, i) => [String(i), t.name])], "", v => { if (v === "") return; const t = lib.templates[v]; draft = { ...blank(), channel: t.channel, play: t.play, en: { ...t.en }, ru: { ...t.ru }, poll: t.poll ? structuredClone(t.poll) : null, image: t.image ? "ready:" + t.image : null, pic: t.image ? "/images/" + t.image : null }; compose(put); }), check("Это опрос", !!d.poll, v => { d.poll = v ? { hours: 72, answers: [{ en: "", ru: "" }, { en: "", ru: "" }] } : null; compose(put); }), h("div.sp.grow"), btn("Очистить", () => { draft = blank(); compose(put); }, "sm ghost")),
    h("div.row", { style: "margin:14px 0" }, "Куда", choose(Object.entries(keyName), d.channel, v => { d.channel = v; see(); }), "Кого позвать", choose([["news", "Всех по языку"], ["all", "Всех сразу"], ["no", "Никого"]], d.ping, v => { d.ping = v; see(); })),
    h("div.grid.g2", {}, area("en", "ENGLISH"), area("ru", "РУССКИЙ")), d.poll ? answers() : h("div", { style: "margin-top:14px" }, img, h("div", { style: "margin-top:10px" }, check("Кнопка «Играть»", d.play, v => { d.play = v; see(); }))),
    h("div.row", { style: "margin-top:20px;border-top:1px solid var(--line);padding-top:16px" }, btn("Выложить сейчас", () => sure("Выложить сейчас?", `Пост выйдет в «${keyName[d.channel]}»${both() ? " на двух языках" : d.ru.text.trim() ? " только на русском" : " только на английском"}. ${d.ping === "no" ? "Уведомление никому не придёт." : "Уведомление придёт игрокам."}`, "Выложить", async () => { await send({}); toast("Пост вышел"); go("posts", "sent"); }, "main"), "main"),
      day, time, choose([["", "один раз"], ["day", "каждый день"], ["week", "каждую неделю"]], d.repeat || "", v => d.repeat = v), btn("Запланировать", async () => { const t = new Date(`${day.value}T${time.value}`); if (isNaN(t)) return toast("Выбери дату и время", true); await send({ at: t.toISOString() }); toast("Выйдет " + when(t)); go("posts", "queue"); }), btn("В черновики", async () => { await send({ draft: true }); toast("Сохранено в черновики"); go("posts", "queue"); }, "ghost")));
  pic(); see(); put(h("div.grid", { style: "grid-template-columns:minmax(0,1.5fr) minmax(300px,1fr)", class: "two" }, form, h("div.card", {}, right)));
}

// ---------------------------------------------------------------- клипы, конкурсы, роли, призы

async function clips(tab = "clips") {
  const bar = tabs([["clips", "Лучшие клипы"], ["contest", "Конкурс"], ["roles", "Роли за активность"], ["prizes", "Призы в игре"]], tab, t => go("clips", t));
  show(head("Клипы и конкурсы", "Бот считает, а решаешь ты", bar), h("div.card", {}, none("Загружаю", "Считаю голоса.")));
  const put = (...x) => still("clips") && main$.replaceChildren(main$.firstChild, ...x);
  const prizeForm = (title, go2) => { const ru = h("input", { type: "text", placeholder: "VIP и 5000 монет" }), en = h("input", { type: "text", placeholder: "VIP and 5000 coins" }); modal(title, h("div", {}, field("Приз по-русски", ru), field("Приз по-английски", en), h("p.sub", {}, "Бот объявит победителя в двух папках и приготовит команду для игры.")), [["Наградить", () => go2(ru.value, en.value), "main"]]); };
  if (tab === "clips") {
    const draw = async days => { const r = await api("clips", { days }); put(h("div.row", { style: "margin-bottom:14px" }, tabs([["7", "За неделю"], ["30", "За месяц"]], String(days), d => draw(Number(d)).catch(oops))), r.clips.length ? h("div.grid.g2", {}, r.clips.map((c, i) => h("div.card", {}, h("div.row", {}, h("span.pill.wait", {}, `${i + 1} место, голосов: ${c.votes}`), h("span.pill", { class: c.nick ? "ok" : "" }, c.nick ? "ник: " + c.nick : "ника нет"), h("div.grow"), btn("Наградить", () => prizeForm("Клип недели: " + c.author.name, async (ru, en) => { const x = await api("reward", { id: c.id, prize: ru, prize_en: en }); toast("Объявлено. Роли: " + (x.roles.join(", ") || "не выдались")); go("clips", "prizes"); }), "sm main")), message(c, c.channel)))) : h("div.card", {}, none("Клипов с голосами нет", "Считаются видео, под которыми есть хотя бы одна чужая реакция."))); };
    return draw(7);
  }
  if (tab === "contest") {
    const c = await api("contest"), r = c.running;
    if (r) { const win = []; const marks = new Map(); return put(h("div.card", {}, h("h2", {}, "🏆 " + r.name), h("p.sub", {}, `Приз: ${r.prize}. ${r.over ? "Срок вышел, пора подвести итоги" : "Идёт до " + when(r.end)}. Участников: ${r.count}.`),
      r.kind === "vote" ? [h("p", {}, "Нажимай победителей по порядку: первый нажатый займёт первое место. Посмотри работы, голоса могли накрутить."), r.rows.map(x => { const b = h("button.item", { type: "button", onclick: () => { const i = win.indexOf(x.thread); if (i >= 0) win.splice(i, 1); else if (win.length < 3) win.push(x.thread); marks.forEach((m, k) => { const p = win.indexOf(k); m.textContent = p < 0 ? "" : ["🥇", "🥈", "🥉"][p]; }); } }, h("b", {}, x.name), h("p", {}, "👍 " + x.votes)), m = h("span", { style: "font-size:22px;width:30px" }); marks.set(x.thread, m); return h("div.row.nowrap", {}, m, h("div.grow", {}, b), btn("Посмотреть", () => { const t = talk(x.thread); modal(x.name, h("div", { style: "height:60vh;display:grid" }, t.el), [], true); }, "sm")); })] : h("p", {}, "Победителя выберет бот случайно среди тех, кто нажал 🎉."),
      h("div.row", { style: "margin-top:16px" }, btn("Подвести итоги", () => { if (r.kind === "vote" && !win.length) return toast("Сначала выбери победителя", true); sure("Подвести итоги?", (r.over ? "" : "Срок ещё не вышел. ") + "Бот объявит победителей в двух папках.", "Объявить", async () => { const x = await api("contest", { do: "finish", winners: r.kind === "vote" ? win : 1 }); toast("Победители: " + x.winners.join(", ")); go("clips", "prizes"); }, "main"); }, "main"), btn("Закрыть без победителей", () => sure("Закрыть конкурс?", "Поста с итогами не будет.", "Закрыть", async () => { await api("contest", { do: "cancel" }); go("clips", "contest"); }), "red")))); }
    return put(h("div.grid.g2", {}, c.templates.map((t, i) => h("div.card", {}, h("h2", {}, t.name), h("p.sub", {}, t.kind === "giveaway" ? "Случайный победитель среди нажавших 🎉" : "Игроки приносят работы и голосуют 👍"), btn("Запустить", () => { const ru = h("input", { type: "text", placeholder: "5000 монет" }), en = h("input", { type: "text", placeholder: "5000 coins" }), n = h("input", { type: "number", value: 7, min: 1, max: 30 }); modal(t.name, h("div", {}, field("Приз по-русски", ru), field("Приз по-английски", en), field("Сколько дней идёт", n), h("p.sub", {}, "Пост выйдет сразу в двух папках, игрокам придёт уведомление. Приз бери игровой: монеты, VIP, скин.")), [["Запустить", async () => { await api("contest", { do: "start", n: i, days: Number(n.value), prize: ru.value, prize_en: en.value }); toast("Конкурс запущен"); go("clips", "contest"); }, "main"]]); }, "main")))));
  }
  if (tab === "roles") {
    const draw = async (x = {}) => { const { rows } = await api("earned", x), on = new Set(rows.map((_, i) => i + 1)); put(h("div.card", {}, h("h2", {}, "Заслужили роль за активность"), rows.length ? [rows.map((r, i) => h("div.line", {}, check("", true, v => v ? on.add(i + 1) : on.delete(i + 1)), ava({ id: r.user, ...r }, true), h("div.grow", {}, h("b", {}, r.name), h("div.sub", {}, `${r.role}, очков: ${r.points}`)), btn("Открыть", () => person(r.user), "sm"))), h("div.row", { style: "margin-top:16px" }, btn("Выдать отмеченным", () => on.size ? draw({ do: "give", nums: [...on] }).then(() => toast("Роли выданы")) : toast("Никто не отмечен", true), "main"), btn("Никому", () => draw({ do: "none" }), "ghost"))] : none("Пока некому", "За сообщения и клипы бот считает очки и приносит сюда тех, кто набрал на роль."))); };
    return draw();
  }
  const { rows } = await api("prizes");
  put(h("div.card", {}, h("h2", {}, "Кому что выдать в игре"), rows.length ? rows.map(m => { const cmd = /```\n?([\s\S]+?)\n?```/.exec(m.text)?.[1]; return h("div.line", { style: m.done ? "opacity:.55" : "" }, h("div.grow.text", {}, rich(m.text.replace(/^<@!?\d+>\s*/, "").split("\nКоманда")[0]), h("div.sub", {}, when(m.at))), cmd && btn("Скопировать команду", () => copy(cmd), "sm"), btn(m.done ? "Выдано ✓" : "Отметить выданным", async () => { await api("react", { channel: m.channel, id: m.id, emoji: "✅", on: !m.done }); go("clips", "prizes"); }, m.done ? "sm ghost" : "sm main")); }) : none("Призов нет", "Сюда попадают победители и те, кому ты подарил что-то в разделе «Люди».")));
}

// ---------------------------------------------------------------- люди

async function people(q = "") {
  const box = h("div.card", {}, none("Загружаю", "")), find = h("input", { type: "search", placeholder: "Найти по нику в Discord", value: q, style: "width:260px", "aria-label": "Найти человека", oninput: () => { clearTimeout(t); t = setTimeout(() => load().catch(oops), 450); } }); let t;
  show(head("Люди", "Роли, VIP, админки и наказания", find, btn("Заблокированные", bans)), box);
  async function load() {
    const r = await api("people", { q: find.value }); if (!still("people")) return;
    if (!r.list) return box.replaceChildren(none("Список выключен", "Discord просит отдельно разрешить боту видеть участников. Поиск по нику работает и так."), h("div", { style: "text-align:center" }, btn("Разрешить и показать список", async () => { await api("people_on"); await load(); toast("Список включён"); }, "main")));
    box.replaceChildren(r.people.length ? h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Игрок"), h("th", {}, "Ник в Roblox"), h("th", {}, "Роли"), h("th", {}, "Зашёл"), h("th"))), h("tbody", {}, r.people.map(p => h("tr", {}, h("td", {}, h("div.row.nowrap", {}, ava(p, true), h("div", {}, h("b", {}, p.name), p.muted && h("span.pill.bad", { style: "margin-left:6px" }, "тайм-аут"), h("div.sub", {}, p.login)))), h("td", {}, p.nick ? roblox(p.nick.id, p.nick.name) : p.bot ? "" : h("span.sub", {}, "не указан")), h("td", {}, p.owner && h("span.pill.wait", {}, "владелец"), " ", p.roles.map(role).filter(Boolean).sort((a, b) => b.position - a.position).slice(0, 4).map(x => h("span.pill", { style: `margin-right:4px;color:${color(x.color)}` }, x.name))), h("td.num", {}, p.joined ? date(p.joined) : ""), h("td", {}, btn("Открыть", () => person(p.id), "sm")))))) : none("Никого не нашёл", "Проверь ник."));
  }
  leave = () => clearTimeout(t); await load();
}
const roblox = (id, name) => h("a", { href: `https://www.roblox.com/users/${Number(id)}/profile`, target: "_blank", rel: "noopener noreferrer", title: "Открыть профиль в Roblox" }, h("b", {}, name));
async function bans() {
  const r = await api("bans");
  const m = modal("Заблокированные", r.bans.length ? h("div", {}, r.bans.map(b => h("div.line", {}, ava(b, true), h("div.grow", {}, h("b", {}, b.name), h("div.sub", {}, b.reason || "")), btn("Разблокировать", async () => { await api("punish", { id: b.id, do: "unban" }); toast("Разблокирован"); m.close(); bans(); }, "sm")))) : none("Никого", ""));
}
const WHY = [["spam", "Спам"], ["insult", "Оскорбления"], ["cheat", "Читы"], ["scam", "Обман"], ["nsfw", "Взрослый контент"], ["other", "Другое"]];
async function person(id) {
  let { person: p } = await api("person", { id });
  const body = h("div", {}), m = modal(p.name, body, [], true), again = async () => { p = (await api("person", { id })).person; draw(); if (page === "people") people($("input[type=search]")?.value).catch(oops); };
  const act = (args, text) => async () => { await api("punish", { id, ...args }); toast(text); await again(); };
  const ask = (title, text, yes, args, done) => { let why = "spam", clean = false; modal(title, h("div", {}, h("p", {}, text), h("div.row", {}, "За что", choose(WHY, why, v => why = v)), args.do === "ban" && h("div", { style: "margin-top:12px" }, check("Удалить его сообщения за сутки", false, v => clean = v))), [[yes, async () => act({ ...args, why, clean }, done)(), "red"]]); };
  function draw() {
    if (p.gone) return body.replaceChildren(h("p", {}, "Этого человека уже нет на сервере."), btn("Заблокировать, чтобы не вернулся", () => ask("Заблокировать?", p.name + " не сможет вернуться.", "Заблокировать", { do: "ban" }, "Заблокирован"), "red"));
    const has = r => p.roles.includes(r.id), top = Math.max(...S.names.roles.filter(r => r.managed).map(r => r.position), 0);
    const flip = r => async () => { const on = !has(r), set = async () => { p = (await api("role", { id, role: r.id, on })).person; toast(on ? "Роль выдана: " + r.name : "Роль снята: " + r.name); if (on && /Helper|Moderator/.test(r.name) && !S.names.roles.some(x => /^Team (RU|EN)$/.test(x.name) && p.roles.includes(x.id))) toast("Добавь ещё Team RU или Team EN: так человек увидит чат своей команды."); draw(); }; if (on && /develop|админ|admin|moder|head/i.test(r.name)) return sure("Выдать " + r.name + "?", `${p.name} получит власть на сервере: сможет удалять чужое и наказывать людей. Выдавай только тем, кому доверяешь.`, "Выдать", set, "main"); await set(); };
    const quick = S.names.roles.filter(r => /VIP|Helper|Moderator|Administrator|Developer|Tester|Creator|YouTuber|Streamer|^Team (RU|EN)$/i.test(r.name) && !/Head/i.test(r.name)).sort((a, b) => a.position - b.position);
    const said = h("div", {}, btn("Показать, что писал", async () => { const r = await api("said", { id }); said.replaceChildren(h("h3", { style: "margin:0 0 8px" }, `Последнее, всего сообщений: ${r.total}`), ...(r.rows.length ? r.rows.map(m => h("div.line", {}, h("div.grow", {}, h("div.text", {}, m.text || (m.files ? "📎 вложение" : "пост")), h("div.sub", {}, `${m.channel}, ${when(m.at)}`)))) : [h("p.sub", {}, "Сообщений нет или их удалили.")])); }, "sm"));
    const prize = h("input", { type: "text", placeholder: "VIP и 5000 монет", value: "VIP" }), nick = h("input", { type: "text", placeholder: "ник в Roblox", value: p.nick || "" });
    body.replaceChildren(h("div.row", {}, ava(p), h("div.grow", {}, h("b", {}, p.login), h("div.sub", {}, `На сервере с ${p.joined ? date(p.joined) : "?"}, аккаунт создан ${date(p.created)}`)), p.owner && h("span.pill.wait", {}, "владелец"), p.muted && h("span.pill.bad", {}, "тайм-аут до " + when(p.muted))),
      h("div", { style: "margin-top:14px" }, said), h("h3", { style: "margin:18px 0 8px" }, "Выдать быстро"), h("div.row", {}, quick.map(r => btn((has(r) ? "✓ " : "") + r.name, flip(r), has(r) ? "main sm" : "sm"))),
      h("h3", { style: "margin:18px 0 8px" }, "Ник в Roblox ", p.nick && p.roblox && roblox(p.roblox, p.nick)), h("div.row.nowrap", {}, nick, btn("Сохранить ник", async () => { p = (await api("nick", { id, nick: nick.value })).person; toast("Ник записан: " + p.nick); draw(); if (page === "people") people($("input[type=search]")?.value).catch(oops); })),
      h("h3", { style: "margin:18px 0 8px" }, "Выдать в игре"), h("div.row.nowrap", {}, prize, btn("Записать", async () => { const r = await api("gift", { id, prize: prize.value, nick: nick.value }); if (r.command) { await copy(r.command).catch(() => {}); toast("Команда скопирована, вставь её в чат игры: " + r.command); } else toast("Записал. Как только игрок напишет свой ник, команда появится в «Призах»."); }, "main")),
      h("h3", { style: "margin:18px 0 8px" }, "Все роли"), h("div.roles", {}, S.names.roles.filter(r => !r.managed && r.name !== "@everyone").sort((a, b) => b.position - a.position).map(r => h("button.role", { type: "button", disabled: r.position > top, title: r.position > top ? "Эта роль выше роли бота" : "", class: has(r) ? "on" : "", style: `color:${color(r.color, true)}`, "aria-pressed": String(has(r)), onclick: () => flip(r)().catch(oops) }, (has(r) ? "✓ " : "") + r.name))),
      !p.owner && !p.bot && [h("h3", { style: "margin:20px 0 8px" }, "Наказать"), h("div.row", {}, p.muted ? btn("Снять тайм-аут", act({ do: "unmute" }, "Тайм-аут снят")) : [[10, "10 минут"], [60, "час"], [1440, "день"], [10080, "неделя"]].map(([n, t]) => btn("Тайм-аут: " + t, () => ask("Тайм-аут", `${p.name} не сможет писать и говорить: ${t}.`, "Выдать", { do: "mute", minutes: n }, "Тайм-аут выдан"), "sm")), btn("Выгнать", () => ask("Выгнать?", p.name + " сможет вернуться по приглашению.", "Выгнать", { do: "kick" }, "Выгнан"), "red sm"), btn("Заблокировать", () => ask("Заблокировать?", p.name + " не сможет вернуться, пока ты его не разблокируешь.", "Заблокировать", { do: "ban" }, "Заблокирован"), "red sm"))]);
  }
  draw(); return m;
}

// ---------------------------------------------------------------- команда: кто что делал

const RANK = { dev: "👑 Developer", admin: "🔱 Администратор", headmod: "⚔️ Старший модератор", mod: "🛡️ Модератор", helper: "🤝 Хелпер" };
const DID = { ban: ["🔨", "Бан"], kick: ["👢", "Выгнал"], mute: ["⏳", "Тайм-аут"], delete: ["🗑", "Удалил сообщения"], unban: ["🕊", "Снял бан"], unmute: ["🕊", "Снял тайм-аут"], role: ["🎖", "Роли"], nick: ["🏷", "Сменил ник"], voice: ["🎙", "Звук в голосовом"], out: ["🎙", "Отключил от голосового"], move: ["🎙", "Перенёс в голосовом"], pin: ["📌", "Закрепил"], server: ["⚙️", "Сервер"] };
async function crew(days = "7", who = "", what = "", side = "") {
  const bar = [tabs([["", "Все"], ["ru", "Русская"], ["en", "Английская"]], side, s => go("crew", days, "", what, s)), tabs([["7", "За неделю"], ["30", "За месяц"]], String(days), d => go("crew", d, who, what, side)), btn("Написать команде", crewSay, "main")];
  if (crew.days !== days) { crew.data = null; crew.days = days; }
  show(head("Команда", "Кто что делал и за что наказывал", bar), h("div.card", {}, none("Считаю", "Смотрю журнал Discord.")));
  const d = crew.data = await api("team", { days }); if (!still("crew")) return;
  const name = id => { const p = d.people.find(p => p.id === id); return p ? p.me ? "Ты через сайт или бот" : p.name : "?"; }, punish = r => ["ban", "kick", "mute"].includes(r.do);
  const team = d.people.filter(p => !side || p.langs.includes(side)), mine = new Set(team.map(p => p.id));
  const rows = d.rows.filter(r => mine.has(r.who) && (!who || r.who === who) && (!what ? who || r.do !== "server" || !d.people.find(p => p.id === r.who)?.me : (what === "bare" ? punish(r) && !r.reason : what === "punish" ? punish(r) : r.do === what)));
  const cell = (n, t, hot) => h("div", { style: "min-width:0" }, h("b", { style: `font-size:19px${hot && n ? ";color:var(--gold)" : ""}` }, n ?? "…"), h("div.sub", { style: "font-size:12px" }, t));
  const undo = r => r.do === "ban" && !d.rows.some(x => x.do === "unban" && x.target === r.target && x.at > r.at) ? btn("Снять бан", () => sure("Снять бан?", `${r.name || "Игрок"} сможет вернуться на сервер.`, "Снять", async () => { await api("punish", { id: r.target, do: "unban" }); toast("Бан снят"); go("crew", days, who, what); }, "main"), "sm")
    : r.do === "mute" && new Date(r.until) > new Date() && !d.rows.some(x => x.do === "unmute" && x.target === r.target && x.at > r.at) ? btn("Снять тайм-аут", async () => { await api("punish", { id: r.target, do: "unmute" }); toast("Тайм-аут снят"); go("crew", days, who, what); }, "sm") : null;
  const line = r => h("div.line", {}, h("span", { style: "width:26px;text-align:center" }, DID[r.do][0]), h("div.grow", {},
      h("div", {}, h("b", {}, name(r.who)), " · ", DID[r.do][1], r.do === "delete" && ` (${r.count})`, r.target && r.name && [": ", h("b", {}, r.name)], r.channel && ` в ${hash(r.channel)}`, r.do === "server" && `: ${ACTS[r.action] || "настройки"} ${typeof r.what === "string" ? r.what : ""}`,
        r.do === "role" && [r.add?.length > 0 && h("span", {}, " выдал(а) ", h("b", {}, r.add.join(", "))), r.drop?.length > 0 && h("span", {}, " снял(а) ", h("b", {}, r.drop.join(", ")))], r.do === "mute" && ` до ${when(r.until)}`),
      h("div.sub", {}, when(r.at), punish(r) && (r.reason ? ", причина: " + r.reason : [", ", h("span.pill.bad", {}, "без причины")]))),
    r.target && /ban|mute|kick|delete|role/.test(r.do) && btn("Игрок", () => person(r.target), "sm"), undo(r));
  main$.replaceChildren(main$.firstChild, h("div.grid.g2", {}, team.length ? null : h("div.card", {}, none("Здесь пока никого", side === "ru" ? "Прими человека в «Заявках» или выдай ему роль Team RU в «Людях»." : "Прими человека в «Заявках» или выдай ему роль Team EN в «Людях».")), team.map(p => h("div.card", { style: who === p.id ? "border-color:var(--gold)" : "" },
      h("div.row", {}, ava(p), h("div.grow", {}, h("b", {}, p.me ? "Ты через сайт или бот" : p.name), h("div.sub", {}, p.owner ? "👑 Владелец сервера" : p.me ? "Всё, что сделано с этого сайта" : p.gone ? "уже не на сервере" : RANK[p.rank] || "роли в команде нет", p.langs.length > 0 && " · " + p.langs.map(x => x.toUpperCase()).join(" и "), p.last && `, последнее действие ${when(p.last)}`)), btn(who === p.id ? "Показать всех" : "Что делал", () => go("crew", days, who === p.id ? "" : p.id, ""), "sm"), !p.me && btn("Карточка", () => person(p.id), "sm")),
      h("div", { style: "margin-top:14px;display:grid;grid-template-columns:repeat(auto-fit,minmax(62px,1fr));gap:10px 6px" }, cell(p.ban, "баны"), cell(p.kick, "выгнал"), cell(p.mute, "тайм-ауты"), cell(p.delete, "удалил"), cell(p.role, "роли"), cell(p.bare, "без причин", true), !p.me && cell(p.wrote, "написал"))))),
    h("div.card", { style: "margin-top:16px" }, h("h2", {}, who ? name(who) : "Все действия", h("span.grow"), choose([["", "Всё"], ["punish", "Наказания"], ["bare", "Без причины"], ["delete", "Удаления"], ["role", "Роли"], ["server", "Сервер"]], what, v => go("crew", days, who, v))), rows.length ? rows.slice(0, 200).map(line) : none("Ничего нет", "За это время таких действий не было.")),
    h("p.sub", {}, "Discord хранит журнал 45 дней. Кто и сколько сообщений удалил, видно, а сам удалённый текст Discord не отдаёт.", !d.full && " Чтобы видеть всех модераторов, даже тех, кто ничего не делал, открой раздел «Люди» и разреши боту показать список."));
}

function crewSay() {
  const ru = h("textarea", { placeholder: "Текст для русской команды", style: "min-height:90px" }), en = h("textarea", { placeholder: "Text for the English team", style: "min-height:90px" }); let call = true;
  modal("Написать команде", h("div", {}, h("label.f", {}, "Русская администрация"), ru, h("label.f", { style: "margin-top:12px" }, "Английская администрация"), en, h("div", { style: "margin-top:12px" }, check("Позвать всех: придёт уведомление", true, v => call = v))),
    [["Отправить", async () => { const r = await api("crew_say", { ru: ru.value, en: en.value, call }); toast(r.sent > 1 ? "Отправлено обеим командам" : "Отправлено"); }, "main"]]);
}

// ---------------------------------------------------------------- события

async function events() {
  loading("События"); const { rows } = await api("events"); if (!still("events")) return;
  show(head("События", "Общие игры: Discord напомнит тем, кто нажал «Интересно»", btn("Новое событие", eventNew, "main")), h("div.card", {}, rows.length ? rows.map(e => h("div.line", {}, h("span", { style: "font-size:22px" }, "📅"), h("div.grow", {}, h("b", {}, e.name), e.live && h("span.pill.ok", { style: "margin-left:8px" }, "идёт"), h("div.sub", {}, `${when(e.at)}${e.weekly ? ", каждую неделю" : ""}, ${chan(e.channel)?.name || "голосовая"}, интересно: ${e.count}`)),
    btn("Удалить", () => sure("Удалить событие?", `«${e.name}» пропадёт у всех, напоминание не придёт.`, "Удалить", async () => { await api("events", { do: "delete", id: e.id }); toast("Событие удалено"); go("events"); }), "sm red"))) : none("Событий пока нет", "Назначь общую игру на одно и то же время каждую неделю: людям проще запомнить и вернуться.")));
}
function eventNew() {
  const f = (v, big) => big ? h("textarea", { value: v, style: "min-height:70px" }) : h("input", { type: "text", value: v, maxLength: 100 }), d = new Date(Date.now() + 864e5); d.setHours(20, 0, 0, 0);
  const ru = f("🎮 Играем вместе"), rt = f("Собираемся в голосовой и играем все вместе. Приходи с друзьями!", 1), en = f("🎮 Game night"), et = f("Meet in voice and play together. Bring your friends!", 1); let weekly = true;
  const day = h("input", { type: "date", value: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` }), time = h("input", { type: "time", value: "20:00" });
  modal("Новое событие", h("div", {}, h("div.row", {}, h("div", {}, h("label.f", {}, "День"), day), h("div", {}, h("label.f", {}, "Время, твоё"), time), check("Каждую неделю", true, v => weekly = v)), h("label.f", { style: "margin-top:12px" }, "По-русски"), ru, h("div", { style: "height:6px" }), rt, h("label.f", { style: "margin-top:12px" }, "По-английски"), en, h("div", { style: "height:6px" }), et, h("p.sub", {}, "Оставь название пустым, если для этого языка событие не нужно. Каждый увидит время в своём часовом поясе.")),
    [["Создать", async () => { await api("events", { do: "create", at: new Date(`${day.value}T${time.value}`).toISOString(), weekly, image: "ready:evening.jpg", ru: { title: ru.value, text: rt.value }, en: { title: en.value, text: et.value } }); toast("Событие создано"); go("events"); }, "main"]], true);
}

// ---------------------------------------------------------------- защита

async function shield() {
  loading("Защита"); const d = await api("shield"); if (!still("shield")) return;
  const row = (ok, t, s, ...x) => h("div.line", {}, h("span", { style: "width:26px;text-align:center" }, ok ? "✅" : "⚠️"), h("div.grow", {}, h("b", {}, t), h("div.sub", {}, s)), x);
  const gate = hours => async () => { await api("gate", { hours }); toast(hours ? "Вход закрыт" : "Вход открыт"); go("shield"); };
  const young = d.joins.filter(j => j.days < 7).length;
  show(head("Защита", "От спамеров, ботов и набегов"), h("div.grid.g2", {},
    h("div.card", {}, h("h2", {}, d.closed ? "🔒 Вход закрыт" : "🔓 Вход открыт"), h("p.sub", {}, d.closed ? `Новые не зайдут до ${when(d.closed)}. Откроется само.` : "Если разом пойдут спамеры, закрой вход: новые не зайдут, а участники не смогут писать друг другу в личку. При явном набеге бот закроет вход на час и напишет тебе."),
      h("div.row", {}, d.closed || d.dms ? btn("Открыть сейчас", gate(0), "main") : [btn("Закрыть на час", () => sure("Закрыть вход на час?", "Приглашения перестанут работать, личные сообщения между участниками тоже. Потом всё откроется само.", "Закрыть вход", gate(1))), btn("На сутки", () => sure("Закрыть вход на сутки?", "Приглашения перестанут работать, личные сообщения между участниками тоже.", "Закрыть вход", gate(24)))])),
    h("div.card", {}, h("h2", {}, "Что включено"), row(d.level >= 2, "Проверка новичков", d.level >= 3 ? "Почта и 10 минут на сервере, прежде чем писать" : d.level === 2 ? "Нужна почта и аккаунт старше 5 минут" : "Слабая"), row(d.pictures, "Проверка картинок", d.pictures ? "Взрослые картинки удаляет Discord" : "Выключена"),
      row(d.rules.length >= 6, "Фильтры: " + d.rules.length, d.rules.map(n => n === "Block Mention Spam" ? "Массовые упоминания" : n).join(", ") || "нет"), row(!d.strong.length, "Опасные права", d.strong.length ? "Управлять сервером могут роли: " + d.strong.join(", ") : "Управлять сервером может только 👑 Developer"),
      row(d.mfa, "Двойная защита команды", d.mfa ? "Модератор без второго кода ничего не сможет" : "Включает только владелец: сначала включи двухфакторный вход у себя, потом Настройки сервера → Настройка безопасности")),
    h("div.card", {}, h("h2", {}, "Кто недавно зашёл", young > 0 && h("span.pill.wait", {}, many(young, "новый аккаунт", "новых аккаунта", "новых аккаунтов"))), d.joins.length ? d.joins.map(j => h("div.line", {}, h("div.grow", {}, h("b", {}, j.name), h("div.sub", {}, `${when(j.at)}, аккаунту ${j.days < 1 ? "меньше дня" : many(j.days, "день", "дня", "дней")}`)), j.days < 7 && h("span.pill.wait", {}, "новый"), btn("Открыть", () => person(j.id), "sm"))) : none("Пока никого", "")),
    h("div.card", {}, h("h2", {}, "Что остановил фильтр"), d.blocked.length ? d.blocked.map(b => h("div.line", {}, h("div.grow", {}, h("b", {}, b.name), h("div.sub.text", {}, b.text || b.rule), h("div.sub", {}, [b.rule, when(b.at)].filter(Boolean).join(", "))), btn("Открыть", () => person(b.user), "sm"))) : none("Нарушений нет", "Мат, спам и чужие приглашения бот останавливает сам."))));
}

// ---------------------------------------------------------------- каналы и роли

async function channels(tab = "channels") {
  await names(true); const again = () => go("channels", tab), C = S.names.channels, icon = { 0: "#", 2: "🔊", 4: "📁", 5: "📢", 15: "💬" };
  const bar = tabs([["channels", "Каналы"], ["roles", "Роли"]], tab, t => go("channels", t));
  if (tab === "roles") return show(head("Роли", "Цвет, название и порядок значков", bar, btn("Новая роль", () => roleEdit(null, again), "main")), h("div.card", {}, S.names.roles.filter(r => r.name !== "@everyone").sort((a, b) => b.position - a.position).map(r => h("div.line", {}, h("span", { style: `width:14px;height:14px;border-radius:50%;background:${color(r.color)}` }), h("div.grow", {}, h("b", {}, r.name), r.managed && h("span.pill", { style: "margin-left:8px" }, "бот"), r.hoist && h("span.sub", {}, "  отдельно в списке")), !r.managed && btn("Изменить", () => roleEdit(r, again), "sm")))));
  const line = c => h("div.line", {}, h("span.sub", { style: "width:24px;text-align:center" }, icon[c.type] || "•"), h("div.grow", {}, h("b", {}, c.name), c.hidden && h("span.pill.wait", { style: "margin-left:8px" }, "скрыт"), c.locked && h("span.pill", { style: "margin-left:8px" }, "только чтение"), h("div.sub", {}, plain(c.topic).slice(0, 120))), btn("Изменить", () => channelEdit(c, again), "sm"));
  const cats = C.filter(c => c.type === 4).sort((a, b) => a.position - b.position), kids = p => C.filter(c => [0, 2, 5, 13, 15].includes(c.type) && (c.parent_id || null) === p).sort((a, b) => (a.type === 2) - (b.type === 2) || a.position - b.position);
  show(head("Каналы", "Названия, описания и доступ", bar, btn("Новый канал", () => channelNew(cats, again), "main")), kids(null).length > 0 && h("div.card", { style: "margin-bottom:16px" }, kids(null).map(line)), h("div.grid.g2", {}, cats.map(k => h("div.card", {}, h("h2", {}, k.name, h("span.grow"), btn("Изменить", () => channelEdit(k, again), "sm")), kids(k.id).length ? kids(k.id).map(line) : h("p.sub", {}, "Папка пустая")))));
}
function channelNew(cats, again) {
  let type = "text", parent = cats[1]?.id || ""; const name = h("input", { type: "text", maxLength: 100 }); let hidden = false;
  modal("Новый канал", h("div", {}, field("Название", name), field("Что это", choose([["text", "Чат"], ["voice", "Голосовой"], ["news", "Новости"], ["forum", "Форум с темами"], ["category", "Папка"]], type, v => type = v)), field("В какой папке", choose([["", "Без папки"], ...cats.map(c => [c.id, c.name])], parent, v => parent = v)), check("Скрыть от игроков", false, v => hidden = v)), [["Создать", async () => { await api("channel", { do: "create", name: name.value, type, parent: parent || null, hidden }); toast("Канал создан"); await names(true); again?.(); }, "main"]]);
}
function channelEdit(c, again) {
  const text = [0, 5, 15].includes(c.type), name = h("input", { type: "text", value: c.name, maxLength: 100 }), topic = h("textarea", { value: c.topic || "", rows: 3, maxLength: 1024 }); let slow = String(c.rate_limit_per_user || 0), locked = c.locked, hidden = c.hidden;
  const steps = [["0", "без паузы"], ["5", "5 секунд"], ["30", "30 секунд"], ["60", "минута"], ["120", "2 минуты"], ["600", "10 минут"], ["3600", "час"]]; if (!steps.some(([v]) => v === slow)) steps.push([slow, slow + " секунд"]);
  const ro = ["staff", "prizes", "modlog", "bot-data", "cat-staff"].some(k => S.names.keys[k] === c.id);
  const m = modal(c.type === 4 ? "Папка" : "Канал", h("div", {}, field("Название", name), text && field("Описание", topic), [0, 15].includes(c.type) && field("Пауза между сообщениями", choose(steps, slow, v => slow = v)), text && !ro && h("div", { style: "margin:10px 0" }, check("Писать может только команда", c.locked, v => locked = v)), !ro && h("div", {}, check("Скрыть от игроков", c.hidden, v => hidden = v)),
    h("div", { style: "margin-top:20px" }, btn("Удалить…", () => { const t = h("input", { type: "text" }); modal("Удалить навсегда?", h("div", {}, h("p", {}, "Пропадут и все сообщения. Чтобы подтвердить, напиши название: ", h("b", {}, c.name)), t), [["Удалить навсегда", async () => { await api("channel", { do: "delete", id: c.id, confirm: t.value }); toast("Удалено"); m.close(); await names(true); again?.(); }, "red"]]); }, "red sm"))),
  [["Сохранить", async () => { const a = { do: "edit", id: c.id, name: name.value }; if (text) a.topic = topic.value; if ([0, 15].includes(c.type)) a.slow = Number(slow); if (text && !ro) a.locked = locked; if (!ro) a.hidden = hidden; await api("channel", a); toast("Сохранено"); await names(true); again?.(); }, "main"]]);
}
function roleEdit(r, again) {
  const name = h("input", { type: "text", value: r?.name || "", maxLength: 100 }), col = h("input", { type: "color", value: "#" + (r?.color || 0xffad33).toString(16).padStart(6, "0"), "aria-label": "Цвет" }); let hoist = !!r?.hoist, men = !!r?.mentionable;
  const m = modal(r ? "Роль" : "Новая роль", h("div", {}, h("div.row.nowrap", { style: "margin-bottom:14px" }, name, col), h("div", { style: "margin-bottom:8px" }, check("Показывать отдельно в списке людей", hoist, v => hoist = v)), check("Разрешить всем упоминать", men, v => men = v), !r && h("p.sub", {}, "Новая роль ничего не разрешает, это просто отличие. Власть дают роли модератора и разработчика."), r && h("div", { style: "margin-top:20px" }, btn("Удалить…", () => { const t = h("input", { type: "text" }); modal("Удалить роль?", h("div", {}, h("p", {}, "Она пропадёт у всех. Чтобы подтвердить, напиши название: ", h("b", {}, r.name)), t), [["Удалить навсегда", async () => { await api("role_edit", { do: "delete", id: r.id, confirm: t.value }); toast("Удалено"); m.close(); again?.(); }, "red"]]); }, "red sm"))),
  [["Сохранить", async () => { await api("role_edit", { do: r ? "edit" : "create", id: r?.id, name: name.value, color: col.value, hoist, mentionable: men }); toast("Сохранено"); await names(true); again?.(); }, "main"]]);
}

// ---------------------------------------------------------------- журнал

const ACTS = { 1: "изменил(а) сервер", 10: "создал(а) канал", 11: "изменил(а) канал", 12: "удалил(а) канал", 13: "настроил(а) доступ к каналу", 14: "изменил(а) доступ к каналу", 15: "убрал(а) доступ к каналу", 20: "выгнал(а)", 21: "удалил(а) неактивных", 22: "заблокировал(а)", 23: "разблокировал(а)", 24: "изменил(а) участника", 25: "изменил(а) роли", 28: "добавил(а) бота", 30: "создал(а) роль", 31: "изменил(а) роль", 32: "удалил(а) роль", 40: "создал(а) приглашение", 42: "удалил(а) приглашение", 72: "удалил(а) сообщение", 73: "удалил(а) много сообщений", 74: "закрепил(а) сообщение", 75: "открепил(а) сообщение", 110: "создал(а) ветку", 111: "изменил(а) ветку", 112: "удалил(а) ветку", 140: "добавил(а) правило фильтра", 141: "изменил(а) правило фильтра", 143: "фильтр остановил сообщение", 145: "фильтр выдал тайм-аут" };
async function journal() {
  loading("Журнал"); const { rows } = await api("log"); if (!still("log")) return;
  show(head("Журнал", "Кто и что менял на сервере"), h("div.card", {}, rows.length ? rows.map(r => h("div.line", {}, h("div.grow", {}, h("b", {}, r.who), " ", ACTS[r.action] || "сделал(а) изменение", r.target && h("span", {}, ": ", String(r.target)), r.reason && h("span.sub", {}, " (" + r.reason + ")")), h("span.sub", {}, when(r.at)))) : none("Пусто", "")));
}

// ================================================================ вход и запуск

function enter() {
  S.status = null; forget(); side(); leave(); leave = () => {}; page = "";
  const code = h("input", { type: "text", placeholder: "ABCD-2345", autocomplete: "one-time-code", maxLength: 12, style: "font-size:22px;letter-spacing:.12em;text-align:center;text-transform:uppercase", "aria-label": "Код" });
  const step2 = h("form", { hidden: true, onsubmit: async e => { e.preventDefault(); const r = await site("/auth/login", { code: code.value }); if (r.ok) return start(); toast((await r.json()).error, true); } }, h("p", {}, "Код пришёл в канал ", h("b", {}, "🤖bot-data"), " на твоём сервере, его видят только админы. Вставь его сюда:"), code, h("div", { style: "margin-top:14px" }, h("button.btn.main", { type: "submit" }, "Войти")));
  show(h("div.card.login", {}, h("img", { src: "/icon.png", alt: "" }), h("h1", {}, "Пульт SNIPE RUSH"), h("p.sub", {}, "Сайт только для владельца. Пароль не нужен: бот пришлёт код в твой Discord."), btn("Получить код", async () => { const r = await site("/auth/code"); if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "Discord сейчас не отвечает."); step2.hidden = false; code.focus(); toast("Код отправлен в bot-data"); }, "main"), step2));
}
async function start() {
  loading("Открываю"); const bar = h("div", { id: "load" }); if (!local) document.body.append(bar);
  const first = async () => { S.status = await api("status"); if (S.status.problem) { const p = S.status.problem; S.status = null; throw new Error(p); } await names(); };
  if (!local && !main.up && !localStorage.getItem(memo("status", {}))) try { // самый первый вход: первый взгляд собирает сервер, мотор докачивается позади
    const r = await site("/first"); if (r.ok && !main.up) for (const [k, v] of Object.entries(await r.json())) localStorage.setItem(memo(k, {}), JSON.stringify(v));
  } catch { /* подождём мотор */ }
  try { await first(); const want = location.hash.slice(1); await go(VIEWS[want] ? want : "home"); } catch (e) { bar.remove(); throw e; }
  // Показали прошлые данные: как только мотор готов, берём свежие. Человека, который уже пишет, не перебиваем.
  if (S.old) main.ready.then(async () => { S.old = false; await first(); side(); if (!$(".shade") && !/^(TEXTAREA|INPUT|SELECT)$/.test(document.activeElement?.tagName)) await go(page, ...(go.args || [])); }).catch(oops).finally(() => bar.remove()); else bar.remove();
  if (start.on) return; start.on = true;
  // Пока пульт открыт, бот работает без ожидания: проверяет ники, команды и новые жалобы.
  const tick = async () => { try { if (!local) auto ||= engine(); const before = S.waiting.help, last = await api("tick", {}, auto); if (S.status) S.status.last = last; const r = await api("threads", { kind: "help" }), q = await api("threads", { kind: "team" }); S.waiting.help = r.threads.filter(t => t.waiting).length; const apps = q.threads.filter(t => t.waiting).length; if (apps > (S.waiting.team || 0)) toast("📋 Новая заявка в команду"); S.waiting.team = apps; side(); if (S.waiting.help > before) toast("🛟 Новая жалоба ждёт ответа"); } catch (e) { if (S.status && !e.login) { S.status.last = { result: "сбой: " + e.message }; side(); } /* попробуем в следующий раз */ } };
  setTimeout(tick, 20000); setInterval(tick, 150000);
}
(async () => {
  if (!local) main = engine();   // мотор заводится сразу, даже пока человек вводит код
  try {
    if (!local && !(await site("/auth/me")).ok) return enter();
    await start();
  } catch (e) { if (!e.login) show(h("div.card.login", {}, h("h1", {}, "Не получилось открыть"), h("p", {}, e.message), btn("Обновить", () => location.reload(), "main"))); }
})();
