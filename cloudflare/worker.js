// Сервер пульта в Cloudflare: вход по коду, дорога к Discord с токеном бота и посты по расписанию минута в минуту.
const API = "https://discord.com/api/v10";
const UA = "DiscordBot (https://discord.com/developers/docs, 1.0) snipe-rush-panel";
const DAY = 86400, WEEK = 7 * DAY;
const te = new TextEncoder();
let home = null; // {me, gid, data}: бот, сервер и закрытый канал bot-data

const json = (v, status = 200, headers = {}) =>
  new Response(JSON.stringify(v), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store", ...headers } });
const hex = b => [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, "0")).join("");
const wait = ms => new Promise(r => setTimeout(r, ms));

async function discord(env, method, path, body, headers = {}) {
  for (let i = 0; ; i++) {
    const r = await fetch((env.DISCORD_API || API) + path, {
      method, body, headers: { ...headers, Authorization: "Bot " + env.DISCORD_TOKEN, "User-Agent": UA } });
    if (r.status !== 429 || i > 2 || body instanceof ReadableStream) return r;
    await wait(Math.min(5, Number(r.headers.get("Retry-After")) || 1) * 1000 + 100);
  }
}
const ask = async (env, path) => {
  const r = await discord(env, "GET", path);
  if (!r.ok) throw new Error("discord " + r.status);
  return r.json();
};
const post = (env, path, body) => discord(env, "POST", path, JSON.stringify(body), { "Content-Type": "application/json" });

async function place(env) {
  if (!home) {
    const me = (await ask(env, "/users/@me")).id;
    const gid = (await ask(env, "/users/@me/guilds"))[0].id;
    const data = (await ask(env, `/guilds/${gid}/channels`)).find(c => c.type === 0 && c.name.endsWith("bot-data"));
    if (!data) throw new Error("no bot-data");
    home = { me, gid, data: data.id };
  }
  return home;
}
const own = async (env, h) => (await ask(env, `/channels/${h.data}/messages?limit=100`)).filter(m => m.author.id === h.me);
const age = id => (Date.now() - Number((BigInt(id) >> 22n) + 1420070400000n)) / 1000;

// ---------------------------------------------------------------- вход

async function sign(env, text) {
  const key = await crypto.subtle.importKey("raw", await crypto.subtle.digest("SHA-256", te.encode("panel|" + env.DISCORD_TOKEN)),
    { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return hex(await crypto.subtle.sign("HMAC", key, te.encode(text)));
}
function same(a, b) { // сравнение за одинаковое время
  let d = a.length ^ b.length;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i % (b.length || 1));
  return d === 0;
}
async function inside(req, env) {
  const c = /(?:^|;\s*)panel=(\d+)\.([0-9a-f]{64})/.exec(req.headers.get("Cookie") || "");
  return !!c && Number(c[1]) > Date.now() / 1000 && same(await sign(env, c[1]), c[2]);
}
const cookie = (v, age) => ({ "Set-Cookie": `panel=${v}; Path=/; Max-Age=${age}; HttpOnly; Secure; SameSite=Strict` });

async function sendCode(env) {
  const h = await place(env), old = (await own(env, h)).filter(m => m.content.startsWith("🔑"));
  if (old.some(m => age(m.id) < 60)) return json({ sent: true });
  for (const m of old) if (age(m.id) > 300) await discord(env, "DELETE", `/channels/${h.data}/messages/${m.id}`);
  const abc = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789", raw = crypto.getRandomValues(new Uint8Array(8));
  const code = [...raw].map(x => abc[x % 32]).join("").replace(/(.{4})/, "$1-");
  const r = await post(env, `/channels/${h.data}/messages`, { allowed_mentions: { parse: [] },
    content: `🔑 Код для входа на сайт: **${code}**\nДействует 5 минут. Никому его не отправляй. Не ты входишь? Просто не обращай внимания.` });
  return r.ok ? json({ sent: true }) : json({ error: "Discord не принял сообщение с кодом." }, 502);
}
async function login(req, env) {
  const given = String((await req.json()).code || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
  const h = await place(env);
  for (const m of await own(env, h)) {
    const c = /^🔑.*\*\*([A-Z0-9]{4})-([A-Z0-9]{4})\*\*/.exec(m.content);
    if (c && age(m.id) < 300 && same(given, c[1] + c[2])) {
      const gone = await discord(env, "DELETE", `/channels/${h.data}/messages/${m.id}`);
      if (!gone.ok) break; // этим кодом уже вошли
      const exp = String(Math.floor(Date.now() / 1000) + 30 * DAY);
      return json({ ok: true }, 200, cookie(exp + "." + await sign(env, exp), 30 * DAY));
    }
  }
  await wait(700);
  return json({ error: "Код не подошёл. Проверь буквы или попроси новый." }, 403);
}

// ---------------------------------------------------------------- дорога к Discord

const ALLOWED = [/^\/guilds\/(\d+)(\/|\?|$)/, /^\/channels\/\d+(\/|\?|$)/, /^\/users\/(@me(\/guilds)?|\d+)$/, /^\/applications\/@me$/];
function allowed(path, h) {
  if (path.includes("..") || path.includes("//") || path.includes("\\")) return false;
  const g = ALLOWED[0].exec(path);
  if (g) return g[1] === h.gid;
  return ALLOWED.some(r => r.test(path));
}
async function proxy(req, env, path) {
  if (!allowed(path, await place(env))) return json({ message: "Этого пульт не делает.", code: 0 }, 403);
  const headers = {};
  for (const k of ["Content-Type", "X-Audit-Log-Reason"]) if (req.headers.get(k)) headers[k] = req.headers.get(k);
  const body = ["GET", "HEAD"].includes(req.method) ? undefined : await req.arrayBuffer();
  const r = await discord(env, req.method, path, body && body.byteLength ? body : undefined, headers);
  const out = { "Content-Type": r.headers.get("Content-Type") || "application/json", "Cache-Control": "no-store" };
  if (r.headers.get("Retry-After")) out["Retry-After"] = r.headers.get("Retry-After");
  return new Response(r.status === 204 ? null : r.body, { status: r.status, headers: out });
}
async function batch(req, env) {
  const h = await place(env), { paths } = await req.json(), out = new Array(Math.min(paths.length, 45));
  let n = 0;
  await Promise.all(Array.from({ length: 6 }, async () => {
    while (n < out.length) {
      const i = n++;
      if (!allowed(paths[i], h)) { out[i] = { status: 403 }; continue; }
      const r = await discord(env, "GET", paths[i]);
      out[i] = { status: r.status, body: r.ok ? await r.json() : await r.text().then(() => null) };
    }
  }));
  return json(out);
}
async function prints(req, env) {
  const { ids } = await req.json();
  return json(await Promise.all(ids.slice(0, 200).map(async id =>
    hex(await crypto.subtle.digest("SHA-256", te.encode(env.DISCORD_TOKEN + id))).slice(0, 16))));
}
async function robloxUser(req, env) {
  const { name } = await req.json();
  const r = await fetch((env.ROBLOX_API || "https://users.roblox.com") + "/v1/usernames/users", { method: "POST",
    headers: { "Content-Type": "application/json" }, body: JSON.stringify({ usernames: [String(name)], excludeBannedUsers: true }) });
  if (!r.ok) return json({ error: "roblox" }, 502);
  const u = (await r.json()).data[0];
  return json(u ? { id: u.id, name: u.name } : null);
}

// ---------------------------------------------------------------- посты по расписанию

async function publishDue(env, now = Date.now() / 1000) {
  const h = await place(env);
  let n = 0;
  for (const m of (await own(env, h)).reverse()) {
    const due = /^QUEUE <t:(\d+):f>/.exec(m.content || "");
    if (!due || Number(due[1]) > now || now - Number(due[1]) > DAY / 2) continue; // очень старые разберёт бот
    const files = Object.fromEntries(m.attachments.map(a => [a.filename, a.url]));
    const item = await (await fetch(files["post.json"])).json();
    if (!item.send) continue;
    const name = Object.keys(files).find(f => f !== "post.json"), pic = name && await (await fetch(files[name])).blob();
    // Удалить сообщение получится только у одного, поэтому пост не выйдет дважды.
    if (!(await discord(env, "DELETE", `/channels/${h.data}/messages/${m.id}`)).ok) continue;
    const back = (body, extra) => {
      const f = new FormData();
      f.append("payload_json", JSON.stringify(body));
      extra.forEach(([n, b], i) => f.append(`files[${i}]`, b, n));
      return f;
    };
    const failed = [];
    for (const s of item.send) {
      const withPic = pic && (s.body.attachments || []).length;
      let r = await discord(env, "POST", `/channels/${s.channel}/messages`, back(s.body, withPic ? [[name, pic]] : []));
      if (r.status >= 500) { await wait(1500); r = await discord(env, "POST", `/channels/${s.channel}/messages`, back(s.body, withPic ? [[name, pic]] : [])); }
      if (r.ok) n++; else failed.push(s);
    }
    const again = async (at, it, word) => {
      const all = [["post.json", new Blob([JSON.stringify(it)], { type: "application/json" })], ...(pic ? [[name, pic]] : [])];
      await discord(env, "POST", `/channels/${h.data}/messages`, back({ content: m.content.replace(/^QUEUE <t:\d+:f>/, `${word} <t:${at}:f>`),
        allowed_mentions: { parse: [] }, attachments: all.map(([f], i) => ({ id: String(i), filename: f })) }, all));
    };
    if (failed.length) await again(4102444800, { ...item, draft: true, at: "2100-01-01T00:00:00+00:00", send: undefined }, "DRAFT");
    if (item.repeat) {
      const step = item.repeat === "week" ? WEEK : DAY;
      let at = Number(due[1]);
      while (at <= now) at += step;
      await again(at, { ...item, at: new Date(at * 1000).toISOString().replace(/\.\d+Z$/, "+00:00") }, "QUEUE");
    }
  }
  return n;
}

// ---------------------------------------------------------------- адреса

export default {
  async fetch(req, env) {
    const url = new URL(req.url), p = url.pathname;
    try {
      if (p.startsWith("/auth/") || p.startsWith("/d/") || ["/batch", "/print", "/roblox/user"].includes(p)) {
        // Чужой сайт не сможет нажимать кнопки за владельца.
        const origin = req.headers.get("Origin");
        if (req.headers.get("X-Panel") !== "1" || (origin && origin !== url.origin)) return new Response("no", { status: 403 });
        if (p === "/auth/code" && req.method === "POST") return await sendCode(env);
        if (p === "/auth/login" && req.method === "POST") return await login(req, env);
        if (p === "/auth/logout") return json({ ok: true }, 200, cookie("", 0));
        if (!await inside(req, env)) return new Response("login", { status: 401 });
        if (p === "/auth/me") return json({ ok: true });
        if (p === "/batch") return await batch(req, env);
        if (p === "/print") return await prints(req, env);
        if (p === "/roblox/user") return await robloxUser(req, env);
        return await proxy(req, env, p.slice(2) + url.search);
      }
      return env.ASSETS.fetch(req);
    } catch (e) {
      home = null;
      return json({ message: "Discord сейчас не отвечает.", error: "Discord сейчас не отвечает. Попробуй через минуту.", code: 0 }, 502);
    }
  },
  async scheduled(event, env, ctx) {
    ctx.waitUntil(publishDue(env));
  },
};
export { publishDue };
