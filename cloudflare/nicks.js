// Ник в Roblox: кнопка, проверка с аватаром и напоминания. Ответы складываем в ветку «ники» внутри bot-data,
// оттуда их забирает бот: так кнопка не трогает общую память и не спорит с ним за неё.
import { settings } from "./seek.js";
const DAY = 864e5, born = id => Number((BigInt(id) >> 22n) + 1420070400000n);
const T = {
  title: { en: "Your Roblox username", ru: "Твой ник в Roblox" },
  hint: { en: "Just the username. Never send a password or a code.", ru: "Только ник. Пароль и код не пиши никому." },
  none: { en: n => `I can't find **${n}** on Roblox. Check the spelling and try again. You need the username, not the display name.`, ru: n => `Не нашёл в Roblox ник **${n}**. Проверь буквы. Нужен именно ник с @ из профиля, а не имя над ним.` },
  down: { en: () => "Roblox isn't answering right now. Please try again in a minute.", ru: () => "Roblox сейчас не отвечает. Попробуй ещё раз через минуту." },
  wait: { en: n => `Roblox is busy right now. I'll check **${n}** myself within 10 minutes and save it, you don't need to do anything.`, ru: n => `Roblox сейчас занят. Я проверю **${n}** без тебя в течение 10 минут и запомню, ничего делать не нужно.` },
  you: { en: "Is this you?", ru: "Это ты?" },
  can: { en: "You can turn this off right after.", ru: "Отключить можно сразу после этого." },
  yes: { en: "Yes, that's me", ru: "Да, это я" }, no: { en: "No, another one", ru: "Нет, другой" },
  saved: { en: n => `✅ Saved: **${n}**. Rewards will go to this account. New username? Just press the button again.`, ru: n => `✅ Запомнил: **${n}**. Награды придут на этот аккаунт. Сменишь ник, просто нажми кнопку ещё раз.` },
  taken: { en: n => `**${n}** is already linked to another person here. If it's your account, prove it:\n\n1. Open Roblox and change anything on your avatar, like a shirt or a hat.\n2. Come back within 15 minutes and press **Check**.\n\nYou can change it back afterwards. We never need your password.`,
    ru: n => `Ник **${n}** уже записан за другим человеком. Если это твой аккаунт, докажи:\n\n1. Открой Roblox и поменяй что угодно в аватаре, например футболку или шапку.\n2. Вернись в течение 15 минут и нажми **Проверить**.\n\nПотом можно вернуть как было. Пароль нам не нужен.` },
  check: { en: "Check", ru: "Проверить" },
  nope: { en: () => "The avatar looks the same so far. Change something on it in Roblox, save and press **Check** again.", ru: () => "Аватар пока такой же. Поменяй в нём что-нибудь в Roblox, сохрани и нажми **Проверить** ещё раз." },
  late: { en: () => "15 minutes have passed, so let's start over.", ru: () => "Прошло больше 15 минут, начнём заново." },
  button: { en: "Add my Roblox username", ru: "Указать ник в Roblox" },
  clip: { en: "nice clip! If we pick it, the reward goes to your Roblox account. Which one is yours?", ru: "клип принят! Если выберем его, награда придёт в игру. Какой у тебя ник в Roblox?" },
  work: { en: "your entry is in! Add your Roblox username so the prize can reach you.", ru: "работа принята! Укажи ник в Roblox, чтобы приз дошёл." },
  join: { en: "you're in the giveaway! Add your Roblox username so the prize can reach you.", ru: "вы в розыгрыше! Укажите ник в Roblox, чтобы приз дошёл." },
  need: { en: "One more thing: add your Roblox username, it helps us sort this out faster.", ru: "И ещё: укажи ник в Roblox, так разберёмся быстрее." },
};
export const askNick = lang => ({ type: 1, components: [{ type: 2, style: 3, label: T.button[lang], emoji: { name: "🏷️" }, custom_id: "nick:open:" + lang }] });
export const needNick = lang => T.need[lang];
export const nickForm = lang => ({ type: 9, data: { title: T.title[lang], custom_id: "nick:ask:" + lang, components: [{ type: 18, label: T.title[lang], description: T.hint[lang],
  component: { type: 4, custom_id: "nick", style: 1, min_length: 3, max_length: 21, required: true, placeholder: "Builderman" } }] } });

/** Запрос к Roblox. Адреса Cloudflare у многих сайтов общие, и Roblox иногда отвечает «слишком часто»: пробуем ещё. */
export async function calm(url, o = {}) {
  for (let i = 0; ; i++) {
    const r = await fetch(url, { ...o, signal: AbortSignal.timeout(6000) }).catch(e => ({ ok: false, status: e.name }));
    if (r.ok || i === 3) return r;
    await new Promise(ok => setTimeout(ok, url.startsWith("http://127.") ? 5 : [700, 2000, 4500][i]));
  }
}
/** Найти человека в Roblox: {id, name, show, face}, null, если такого нет. Roblox не ответил: ошибка. */
export async function look(env, name) {
  name = String(name ?? "").trim().replace(/^@/, "");
  if (!/^\w{3,20}$/.test(name)) return null;
  const r = await calm((env.ROBLOX_API || "https://users.roblox.com") + "/v1/usernames/users", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ usernames: [name], excludeBannedUsers: true }) });
  if (!r.ok) throw new Error("roblox " + r.status);
  const u = (await r.json()).data[0];
  if (!u) return null;
  const face = await calm((env.ROBLOX_API || "https://thumbnails.roblox.com") + `/v1/users/avatar-headshot?userIds=${u.id}&size=150x150&format=Png&isCircular=false`)
    .then(r => r.json()).then(x => x.data[0].imageUrl).catch(() => null);
  return { id: u.id, name: u.name, show: u.displayName, face: /^https:\/\/[\w.-]+\.rbxcdn\.com\//.test(face || "") ? face : null };
}

// ---------------------------------------------------------------- тетрадь с никами

const ROOM = "ники";
async function note(api, h, make) {
  if (h.nicks) return h.nicks;
  const on = (await api.ask(`/guilds/${h.gid}/threads/active`)).threads, mine = t => t.parent_id === h.data && t.name === ROOM && t.owner_id === h.me;
  const t = on.find(mine) || (await api.ask(`/channels/${h.data}/threads/archived/public?limit=50`)).threads.find(mine) || (make && await api.call("POST", `/channels/${h.data}/threads`, { name: ROOM, type: 11, auto_archive_duration: 10080 }));
  return h.nicks = t?.id;
}
/** Что уже известно: ники, кого можно искать, кто кому отказал. Память бота плюс свежие записи, которые он ещё не забрал. */
export async function book(api, h) {
  const [memory, id] = await Promise.all([api.memory(), note(api, h)]), names = { ...(memory.nicks || {}) }, asked = {}, seeks = [], no = new Set(Object.entries(memory.find_no || {}).flatMap(([k, v]) => v.map(f => k + f))), done = BigInt(memory.nick_note || 0);
  const rows = id ? await api.ask(`/channels/${id}/messages?limit=100`) : [];
  if (rows.length === 100 && Date.now() - born(rows[99].id) < DAY) rows.push(...await api.ask(`/channels/${id}/messages?limit=100&before=${rows[99].id}`));
  for (const m of rows.filter(m => m.author.id === h.me).reverse()) {
    const g = /^(NICK|ASK|SEEK|ON|OFF|NO) (\{.*\})$/.exec(m.content);
    if (!g) continue;
    const x = JSON.parse(g[2]), old = names[x.k];
    if (g[1] === "SEEK") { seeks.push({ ...x, at: born(m.id) }); continue; }
    if (g[1] !== "ASK" && BigInt(m.id) <= done) continue; // бот это уже забрал в память
    if (g[1] === "NO") no.add(x.k + x.from);
    else if (g[1] === "ON") { if (old) names[x.k] = { id: old.id, name: old.name, u: x.u, l: x.l }; }
    else if (g[1] === "OFF") { if (old) names[x.k] = { id: old.id, name: old.name, off: 1 }; }
    else if (g[1] === "NICK") { for (const k of Object.keys(names)) if (k !== x.k && names[k].id === x.id) delete names[k]; names[x.k] = { id: x.id, name: x.name, ...(old?.off ? { off: 1 } : x.u ? { u: x.u, l: x.l } : old?.u ? { u: old.u, l: old.l } : {}) }; } else for (const k of x.k) asked[k] = born(m.id);
  }
  return { memory, seeks, refused: (k, from) => no.has(k + from), find: k => names[k]?.off ? false : names[k]?.u ? true : null, // null: ник есть, но про поиск человек не знает
    open: nick => { const k = Object.keys(names).find(k => names[k].u && names[k].name.toLowerCase() === nick.toLowerCase()); return k && { k, u: names[k].u, l: names[k].l }; },
    name: k => names[k]?.name, holder: id => Object.keys(names).find(k => names[k].id === Number(id)), asked: (k, now) => now - (asked[k] || 0) < DAY };
}
export const write = async (api, h, word, x) => api.call("POST", `/channels/${await note(api, h, true)}/messages`, { content: `${word} ${JSON.stringify(x)}`, allowed_mentions: { parse: [] } });
// lang есть, только когда человек указал ник кнопкой и прочитал там про поиск: лишь тогда его можно искать.
export const keep = async (api, h, user, u, lang) => write(api, h, "NICK", { k: await api.print(user), id: Number(u.id), name: u.name, ...(lang && { u: user, l: lang }) });

// Чей аккаунт: поменять аватар может только хозяин. Описание профиля Roblox с ноября 2026 наружу не отдаёт.
const stamp = now => Math.floor(now / 6e4).toString(36);

// ---------------------------------------------------------------- кнопки

const prove = (lang, id, name, was, at) => ({ type: 1, components: [{ type: 2, style: 3, label: T.check[lang], emoji: { name: "🔎" }, custom_id: `nick:own:${lang}:${id}:${name}:${was}:${at}` }, { type: 2, style: 2, label: T.no[lang], custom_id: "nick:open:" + lang }] });
export function nick(it, api, later, h) {
  const [, act, lg, id, name, was, at] = it.data.custom_id.split(":"), lang = lg === "ru" ? "ru" : "en", user = it.member.user.id;
  const edit = body => api.call("PATCH", `/webhooks/${it.application_id}/${it.token}/messages/@original`, { content: "", embeds: [], components: [], allowed_mentions: { parse: [] }, ...body });
  const done = async on => { // ник записан; если поиск раньше отключали, он так и останется отключён
    await keep(api, h, user, { id, name }, lang);
    const s = settings(lang, on);
    return edit({ content: T.saved[lang](name) + "\n\n" + s.text, components: [s.row] });
  };
  const fail = () => edit({ content: T.down[lang](), components: [askNick(lang)] });
  if (act === "ask" && it.type === 5) {
    const typed = String((it.data.components?.[0]?.component || {}).value || "").trim().slice(0, 21).replace(/[^\w@ а-яё-]/gi, "");
    later((async () => {
      let u;
      try { u = await api.roblox(typed); } catch (e) { // отложим: бот проверит ник со своей стороны
        console.error(String(e.message)); const n = typed.replace(/^@/, "");
        if (!/^\w{3,20}$/.test(n)) throw e;
        await write(api, h, "TRY", { k: await api.print(user), u: user, name: n, lang });
        return edit({ content: T.wait[lang](n) });
      }
      if (!u) return edit({ content: T.none[lang](typed.replace(/^@/, "") || "?"), components: [askNick(lang)] });
      return edit({ content: settings(lang, true).text + " " + T.can[lang], embeds: [{ title: T.you[lang], description: `**${u.show}**\n@${u.name}`, url: `https://www.roblox.com/users/${u.id}/profile`, color: 0x7de3ff, ...(u.face && { thumbnail: { url: u.face } }) }],
        components: [{ type: 1, components: [{ type: 2, style: 3, label: T.yes[lang], emoji: { name: "✅" }, custom_id: `nick:yes:${lang}:${u.id}:${u.name}` }, { type: 2, style: 2, label: T.no[lang], custom_id: "nick:open:" + lang }] }] });
    })().catch(fail));
    return { type: 5, data: { flags: 64 } };
  }
  if (act === "yes" && /^\d+$/.test(id)) {
    later((async () => {
      const mine = await api.print(user), b = await book(api, h), who = b.holder(id);
      if (who && who !== mine) return edit({ content: T.taken[lang](name), components: [prove(lang, id, name, await api.wears(id), stamp(Date.now()))] });
      return done(b.find(mine) !== false);
    })().catch(fail));
    return { type: 6 };
  }
  if (act === "own" && /^\d+$/.test(id)) {
    later((async () => {
      if (Date.now() / 6e4 - parseInt(at, 36) > 16) return edit({ content: T.late[lang](), components: [askNick(lang)] });
      if (await api.wears(id) === was) return edit({ content: T.nope[lang](), components: [prove(lang, id, name, was, at)] });
      await api.moved(`🏷️ Ник **${name}** в Roblox перешёл к <@${user}>: человек доказал, что аккаунт его.`).catch(() => {});
      return done((await book(api, h)).find(await api.print(user)) !== false);
    })().catch(fail));
    return { type: 6 };
  }
  return { type: 4, data: { flags: 64, content: T.down[lang]() } };
}

// ---------------------------------------------------------------- напоминания: раз в минуту, одному человеку не чаще раза в сутки

export async function nudge(api, h, now = Date.now()) {
  const fresh = m => now - born(m.id) < 15 * 6e4, all = [];
  for (const lang of ["en", "ru"]) {
    if (h.clips[lang]) for (const m of await api.ask(`/channels/${h.clips[lang]}/messages?limit=15`))
      if (m.author.id === h.me && now - born(m.id) > 18e5 && JSON.stringify(m.components || "").includes("nick:open")) await api.call("DELETE", `/channels/${h.clips[lang]}/messages/${m.id}`); // напоминание своё сделало
      else if (!m.author.bot && fresh(m) && [0, 19].includes(m.type) && (m.attachments.length || /https?:\/\//.test(m.content))) all.push({ user: m.author.id, lang, why: "clip", at: h.clips[lang], reply: m.id });
  }
  const forums = Object.entries(h.entries).filter(([, id]) => id);
  if (forums.length) for (const t of (await api.ask(`/guilds/${h.gid}/threads/active`)).threads) {
    const f = forums.find(([, id]) => id === t.parent_id);
    if (f && fresh(t) && t.owner_id !== h.me) all.push({ user: t.owner_id, lang: f[0], why: "work", at: t.id });
  }
  let b;
  if (new Date(now).getUTCMinutes() % 5 === 0) { // розыгрыш: кто нажал 🎉 на посте
    b = await book(api, h);
    for (const c of (b.memory.contests || []).filter(c => c.kind === "giveaway" && !c.done && Date.parse(c.end) > now)) for (const p of c.posts)
      for (const u of await api.ask(`/channels/${p.channel}/messages/${p.post}/reactions/${encodeURIComponent("🎉")}?limit=100`)) if (!u.bot) all.push({ user: u.id, lang: p.lang, why: "join", at: h.nick });
  }
  if (!all.length) return 0;
  b ||= await book(api, h);
  const seen = new Set(), todo = [];
  for (const x of all) {
    x.k = await api.print(x.user);
    if (seen.has(x.k) || b.name(x.k) || b.asked(x.k, now) || !x.at) continue;
    seen.add(x.k); todo.push(x);
  }
  if (!todo.length) return 0;
  await write(api, h, "ASK", { k: todo.slice(0, 60).map(x => x.k) }); // сначала запись: лучше промолчать, чем спросить дважды
  const say = (x, who) => api.call("POST", `/channels/${x.at}/messages`, { content: `${who.map(u => `<@${u}>`).join(" ")}, ${T[x.why][x.lang]}`, components: [askNick(x.lang)], allowed_mentions: { users: who },
    ...(x.reply && { message_reference: { message_id: x.reply, fail_if_not_exists: false } }) });
  const one = todo.slice(0, 60);
  for (const x of one.filter(x => x.why !== "join")) await say(x, [x.user]).catch(e => console.error(String(e.message)));
  for (const lang of ["en", "ru"]) { const g = one.filter(x => x.why === "join" && x.lang === lang); if (g.length) await say(g[0], g.map(x => x.user)); }
  return one.length;
}
