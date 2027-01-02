// Сервер пульта в Cloudflare: вход по коду, дорога к Discord с токеном бота и посты по расписанию минута в минуту.
import { interact, raid, signed } from "./forms.js";
import { nick, nickForm, nudge, look, calm } from "./nicks.js";
import { seek, seekForm } from "./seek.js";
import { room, sweep } from "./rooms.js";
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
  if (!home || Date.now() - home.at > 6e5) { // каналы могли добавить или переименовать
    const [{ id: me }, [{ id: gid }]] = await Promise.all([ask(env, "/users/@me"), ask(env, "/users/@me/guilds")]);
    const [all, g] = await Promise.all([ask(env, `/guilds/${gid}/channels`), ask(env, `/guilds/${gid}`)]), find = n => all.find(c => c.type === 0 && c.name.endsWith(n))?.id;
    const data = find("bot-data");
    if (!data) throw new Error("no bot-data");
    home = { at: Date.now(), me, gid, data, owner: g.owner_id, joins: g.system_channel_id, log: find("automod-log"), crew: { ru: find("чат-команды"), en: find("team-chat") }, boosts: { ru: find("бусты"), en: find("boosts") },
      booster: g.roles.find(r => r.tags && "premium_subscriber" in r.tags)?.id, colors: g.roles.filter(r => r.name.startsWith("🎨 ")).map(r => r.id), lounge: find("booster-lounge"), nick: find("roblox-nick"), clips: { ru: find("клипы"), en: find("clips") }, entries: { ru: all.find(c => c.type === 15 && c.name.endsWith("работы"))?.id, en: all.find(c => c.type === 15 && c.name.endsWith("entries"))?.id },
      power: g.roles.filter(r => !r.managed && r.id !== gid && BigInt(r.permissions) >> 13n & 1n).map(r => r.id) };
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
  return json(await Promise.all(ids.slice(0, 200).map(id => mark(env, id))));
}
const mark = async (env, id) => hex(await crypto.subtle.digest("SHA-256", te.encode(env.DISCORD_TOKEN + id))).slice(0, 16);
async function robloxUser(req, env) {
  const { name } = await req.json();
  const r = await calm((env.ROBLOX_API || "https://users.roblox.com") + "/v1/usernames/users", { method: "POST",
    headers: { "Content-Type": "application/json" }, body: JSON.stringify({ usernames: [String(name)], excludeBannedUsers: true }) });
  if (!r.ok) return json({ error: "roblox" }, 502);
  const u = (await r.json()).data[0];
  return json(u ? { id: u.id, name: u.name } : null);
}

/** Первый взгляд на сервер без Python: чтобы самый первый вход не ждал, пока браузер скачает мотор. */
async function first(env) {
  const h = await place(env), g = `/guilds/${h.gid}`;
  const [me, guild, channels, roles, active, memory] = await Promise.all([ask(env, "/users/@me"), ask(env, g + "?with_counts=true"), ask(env, g + "/channels"), ask(env, g + "/roles"),
    ask(env, g + "/threads/active"), own(env, h).then(async ms => { const m = ms.find(m => m.content.startsWith("STATE")); return m ? (await fetch(m.attachments[0].url)).json() : {}; })]);
  const keys = memory.channels || {}, off = (c, bit) => (c.permission_overwrites || []).some(o => o.id === h.gid && BigInt(o.deny) >> bit & 1n);
  const some = (o, ks) => Object.fromEntries(ks.map(k => [k, o[k] ?? null])), count = k => ({ open: active.threads.filter(t => [keys[k + ".en"], keys[k + ".ru"]].includes(t.parent_id)).length, waiting: [] });
  return { status: { connected: true, last: { result: "" }, keys, guild: { id: h.gid, name: guild.name, icon: guild.icon, owner: guild.owner_id, members: guild.approximate_member_count, online: guild.approximate_presence_count, boosts: guild.premium_subscription_count || 0 }, bot: { id: me.id, name: me.username, avatar: me.avatar } },
    names: { keys, channels: channels.map(c => ({ ...some(c, ["id", "name", "type", "parent_id", "position", "topic", "rate_limit_per_user"]), locked: off(c, 11n), hidden: off(c, 10n) })),
      roles: roles.map(r => some(r, ["id", "name", "color", "position", "managed", "hoist", "mentionable"])) },
    overview: { help: count("help"), team: count("team"), bugs: count("bugs"), ideas: count("ideas"), recent: [], blocked: [], queue: [], earned: 0, contest: null } };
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

// ---------------------------------------------------------------- кнопки Discord, комнаты и защита

const PUBLIC_KEY = "2483f4127d719ded756bf5e961f4b14919ee4df8d2c1f63702111d0a5be487d3"; // открытый ключ бота: им проверяем, что пишет сам Discord
let health;
function hands(env, site) {
  let channels;
  const call = async (method, path, body, soft) => {
    const r = await discord(env, method, path, body === undefined ? undefined : JSON.stringify(body), { "Content-Type": "application/json", "X-Audit-Log-Reason": "Asked with a button" });
    if (soft && r.status === 429) return { late: true };
    if (!r.ok) throw new Error(`${method} ${path.replace(/webhooks.*/, "webhooks")} ${r.status} ${(await r.text()).slice(0, 300)}`);
    return r.status === 204 ? null : r.json();
  };
  return { call, ask: p => ask(env, p), place: () => place(env),
    channels: async () => channels ||= await ask(env, `/guilds/${(await place(env)).gid}/channels`),
    staff: async () => (await place(env)).power,
    voice: async id => { const r = await discord(env, "GET", `/guilds/${(await place(env)).gid}/voice-states/${id}`); return r.ok ? (await r.json()).channel_id : null; },
    upload: async (path, files) => {
      const f = new FormData(), names = files.map((x, i) => `${i + 1}-` + x.filename.replace(/[^\w.-]/g, "_").slice(-60));
      f.append("payload_json", JSON.stringify({ attachments: names.map((n, i) => ({ id: String(i), filename: n })), allowed_mentions: { parse: [] } }));
      for (const [i, x] of files.entries()) f.append(`files[${i}]`, await (await fetch(x.url)).blob(), names[i]);
      return (await discord(env, "POST", path, f)).ok;
    },
    painted: (id, color) => paint(env, { [id]: color }),
    roblox: name => look(env, name),
    wears: async id => { // отпечаток аватара: что надето и какого цвета
      const r = await calm((env.ROBLOX_API || "https://avatar.roblox.com") + `/v1/users/${id}/avatar`);
      if (!r.ok) throw new Error("avatar " + r.status);
      const a = await r.json();
      if (!Array.isArray(a.assets)) throw new Error("avatar empty");
      return mark(env, JSON.stringify([a.assets.map(x => x.id).sort(), a.bodyColors || a.bodyColor3s, a.scales])).then(x => x.slice(0, 10));
    },
    moved: text => alarm(env, text),
    print: id => mark(env, id),
    memory: async () => { const m = (await own(env, await place(env))).find(m => m.content.startsWith("STATE")); return m ? (await fetch(m.attachments[0].url)).json() : {}; },
    tell: async ({ name, word, lang, thread, secret }) => {
      const h = await place(env), text = `**${name}**\nhttps://discord.com/channels/${h.gid}/${thread}`;
      await alarm(env, `📬 Новое обращение: ${text}\nОтветить можно на сайте: ${site}`);
      // Команде того же языка: без имени игрока, потому что хелперам сама жалоба не видна.
      if (!secret && h.crew[lang]) await post(env, `/channels/${h.crew[lang]}/messages`, { allowed_mentions: { parse: [] },
        content: lang === "ru" ? `📬 Новая жалоба: **${word}**. Модераторы, загляните: <#${thread}>` : `📬 New report: **${word}**. Moderators, please take a look: <#${thread}>` });
    } };
}
async function alarm(env, content) { // личное сообщение владельцу: телефон пришлёт уведомление
  const h = await place(env), dm = await post(env, "/users/@me/channels", { recipient_id: h.owner });
  if (dm.ok) await post(env, `/channels/${(await dm.json()).id}/messages`, { content, allowed_mentions: { parse: [] } });
}
async function pressed(req, env, ctx, site) {
  const body = await req.text();
  if (body.length > 2e5 || !await signed(req, body, env.PUBLIC_KEY || PUBLIC_KEY).catch(() => false)) return new Response("bad signature", { status: 401 });
  const it = JSON.parse(body), api = hands(env, site), later = p => ctx.waitUntil(Promise.resolve(p).catch(e => console.error(String(e.message))));
  if (it.type !== 1 && String(it.data?.custom_id).startsWith("room:") && it.member) {
    const h = await place(env);
    if (it.guild_id === h.gid) return json(await room(it, api, later, h, it.member.user.id));
  }
  if (String(it.data?.custom_id).startsWith("nick:") && it.member) {
    if (it.data.custom_id.startsWith("nick:open:")) return json(nickForm(it.data.custom_id.endsWith("ru") || it.locale === "ru" ? "ru" : "en")); // анкету открываем сразу: Discord ждёт три секунды
    const h = await place(env);
    if (it.guild_id === h.gid) return json(nick(it, api, later, h));
  }
  if (String(it.data?.custom_id).startsWith("seek:") && it.member) {
    const ru = it.locale === "ru" || it.data.custom_id.endsWith("ru");
    if (it.data.custom_id.startsWith("seek:new:")) return json(seekForm(ru ? "ru" : "en"));
    if (it.data.custom_id === "seek:me:en" && ru) it.data.custom_id = "seek:me:ru";
    const h = await place(env);
    if (it.guild_id === h.gid) return json(seek(it, api, later, h));
  }
  return json(await interact(it, api, later));
}
// ---------------------------------------------------------------- бусты: спасибо каждому и роль

const STEPS = [2, 7, 14];
async function dress(env, h, guild) { // роль бустеров появляется у Discord сама с первым бустом: даём ей имя, цвет, место и показ экрана
  const r = guild.roles.find(r => r.tags && "premium_subscriber" in r.tags);
  if (!r || r.name === "💜 Booster") return;
  const send = (path, body) => discord(env, "PATCH", path, JSON.stringify(body), { "Content-Type": "application/json", "X-Audit-Log-Reason": "Booster role" });
  // Под цветами ника: иначе розовый цвет самой роли перекроет выбранный.
  const helper = guild.roles.filter(x => x.name.startsWith("🎨 ")).sort((a, b) => a.position - b.position)[0] || guild.roles.find(x => x.name.endsWith("Helper"));
  if (h.lounge) await discord(env, "PUT", `/channels/${h.lounge}/permissions/${r.id}`, JSON.stringify({ type: 0, allow: 117760, deny: 0 }), { "Content-Type": "application/json" });
  if (helper && r.position < helper.position) await send(`/guilds/${h.gid}/roles`, [...guild.roles.filter(x => x.position > r.position && x.position < helper.position)
    .map(x => ({ id: x.id, position: Math.max(1, x.position - 1) })), { id: r.id, position: helper.position - 1 }]);
  await send(`/guilds/${h.gid}/roles/${r.id}`, { name: "💜 Booster", color: 0xf47fff, hoist: true });
  home = null; // теперь знаем роль бустеров
}
// Кто какой цвет выбрал: когда буст закончится, цвет снимаем. Записка лежит в bot-data.
async function paint(env, changes) {
  const h = await place(env), m = (await own(env, h)).find(m => m.content.startsWith("COLORS ")), list = { ...JSON.parse(m?.content.slice(7) || "{}"), ...changes };
  for (const k of Object.keys(list)) if (!list[k]) delete list[k];
  const content = "COLORS " + JSON.stringify(Object.fromEntries(Object.entries(list).slice(-45)));
  if (m) await discord(env, "PATCH", `/channels/${h.data}/messages/${m.id}`, JSON.stringify({ content }), { "Content-Type": "application/json" });
  else await post(env, `/channels/${h.data}/messages`, { content, allowed_mentions: { parse: [] } });
}
async function fade(env) {
  const h = await place(env), m = (await own(env, h)).find(m => m.content.startsWith("COLORS ")), gone = {};
  for (const [id, color] of Object.entries(JSON.parse(m?.content.slice(7) || "{}")).slice(0, 30)) {
    const r = await discord(env, "GET", `/guilds/${h.gid}/members/${id}`);
    if (r.status === 404) gone[id] = null;
    else if (r.ok && !(await r.json()).roles.includes(h.booster) && (await discord(env, "DELETE", `/guilds/${h.gid}/members/${id}/roles/${color}`)).ok) gone[id] = null;
  }
  if (Object.keys(gone).length) await paint(env, gone);
  return Object.keys(gone).length;
}
async function thanks(env, h, messages, now = Date.now()) {
  let n = 0;
  for (const m of messages.filter(m => m.type >= 8 && m.type <= 11 && now - Number((BigInt(m.id) >> 22n) + 1420070400000n) < DAY * 1000).reverse()) {
    if ((m.reactions || []).some(r => r.me && r.emoji.name === "💜")) continue; // уже поблагодарили
    if (!(await discord(env, "PUT", `/channels/${h.joins}/messages/${m.id}/reactions/${encodeURIComponent("💜")}/@me`)).ok) continue;
    const g = await ask(env, `/guilds/${h.gid}`), have = g.premium_subscription_count || 0, next = STEPS.find(s => s > have);
    for (const lang of ["en", "ru"]) if (h.boosts[lang]) {
      const ru = lang === "ru", left = next - have, form = left % 10 === 1 && left % 100 !== 11 ? "буст" : left % 10 > 1 && left % 10 < 5 && (left % 100 < 12 || left % 100 > 14) ? "буста" : "бустов";
      await post(env, `/channels/${h.boosts[lang]}/messages`, { flags: 1 << 15, allowed_mentions: { users: [m.author.id] }, components: [{ type: 17, accent_color: 0xf47fff, components: [
        { type: 10, content: ru ? `## 💜 Спасибо за буст!\n<@${m.author.id}> помогает серверу стать лучше. Роль **Booster** уже твоя.` : `## 💜 Thank you for the boost!\n<@${m.author.id}> is making this server better. The **Booster** role is yours.` },
        { type: 14, divider: true, spacing: 1 },
        { type: 10, content: (next ? "🟪".repeat(Math.round(have / next * 10)) + "⬜".repeat(10 - Math.round(have / next * 10)) + "\n" : "") + (ru ? `Сейчас бустов: **${have}**` + (next ? `, до уровня ${STEPS.indexOf(next) + 1} ещё **${left}** ${form}.` : ". Это самый высокий уровень!")
          : `Boosts now: **${have}**` + (next ? `, **${left}** more to level ${STEPS.indexOf(next) + 1}.` : ". That's the top level!")) }] }] });
    }
    await dress(env, h, g); n++;
  }
  return n;
}
async function guard(env, now = Date.now()) {
  const h = await place(env);
  if (!h.joins) return null;
  const news = await ask(env, `/channels/${h.joins}/messages?limit=50`);
  await thanks(env, h, news, now).catch(e => console.error(String(e.message)));
  const found = raid(news, now);
  if (!found) return null;
  const g = await ask(env, `/guilds/${h.gid}`);
  if (Date.parse(g.incidents_data?.invites_disabled_until || 0) > now) return null; // уже закрыто
  const until = new Date(now + 36e5).toISOString();
  const r = await discord(env, "PUT", `/guilds/${h.gid}/incident-actions`, JSON.stringify({ invites_disabled_until: until, dms_disabled_until: until }), { "Content-Type": "application/json" });
  const text = `🚨 **Похоже на набег:** за 5 минут зашло ${found.joins}, из них ${found.young} с аккаунтами младше недели.\n` + (r.ok ? "Я закрыл вход и личные сообщения между участниками на 1 час. Открыть раньше можно на сайте, раздел «Защита»." : "Закрыть вход не получилось, закрой его сам: Настройки сервера → Приглашения → Приостановить.");
  if (h.log) await post(env, `/channels/${h.log}/messages`, { content: text, allowed_mentions: { parse: [] } });
  await alarm(env, text);
  return found;
}

// ---------------------------------------------------------------- адреса

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url), p = url.pathname;
    try {
      if (p === "/health") { // достаёт ли сайт до Roblox: проверяем на аккаунте самого Roblox, не чаще раза в минуту
        if (!health || Date.now() - health.at > 6e4) health = { at: Date.now(), roblox: await look(env, "Roblox").then(async u => u ? (u.face ? "ник и аватар" : "ник без аватара") + ", отпечаток " + await hands(env, "").wears(u.id) : "не найден").catch(e => String(e.message).slice(0, 60)) };
        return json({ roblox: health.roblox });
      }
      if (p === "/interactions") return req.method === "POST" ? await pressed(req, env, ctx, url.origin) : new Response("no", { status: 405 });
      if (p.startsWith("/auth/") || p.startsWith("/d/") || ["/batch", "/first", "/print", "/roblox/user"].includes(p)) {
        // Чужой сайт не сможет нажимать кнопки за владельца.
        const origin = req.headers.get("Origin");
        if (req.headers.get("X-Panel") !== "1" || (origin && origin !== url.origin)) return new Response("no", { status: 403 });
        if (p === "/auth/code" && req.method === "POST") return await sendCode(env);
        if (p === "/auth/login" && req.method === "POST") return await login(req, env);
        if (p === "/auth/logout") return json({ ok: true }, 200, cookie("", 0));
        if (!await inside(req, env)) return new Response("login", { status: 401 });
        if (p === "/auth/me") return json({ ok: true });
        if (p === "/first") return json(await first(env));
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
    for (const job of [publishDue(env), guard(env), place(env).then(h => sweep(hands(env, ""), h)), place(env).then(h => nudge(hands(env, ""), h)), ...(new Date().getUTCMinutes() === 7 ? [fade(env)] : [])])
      ctx.waitUntil(job.catch(e => { home = null; console.error(String(e.message)); }));
  },
};
export { publishDue, guard, hands, fade };
