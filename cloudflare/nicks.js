// Ник в Roblox: кнопка, проверка с аватаром и напоминания. Ответы складываем в ветку «ники» внутри bot-data,
// оттуда их забирает бот: так кнопка не трогает общую память и не спорит с ним за неё.
const DAY = 864e5, born = id => Number((BigInt(id) >> 22n) + 1420070400000n);
const T = {
  title: { en: "Your Roblox username", ru: "Твой ник в Roblox" },
  hint: { en: "Just the username. Never send a password or a code.", ru: "Только ник. Пароль и код не пиши никому." },
  none: { en: n => `I can't find **${n}** on Roblox. Check the spelling and try again. You need the username, not the display name.`, ru: n => `Не нашёл в Roblox ник **${n}**. Проверь буквы. Нужен именно ник с @ из профиля, а не имя над ним.` },
  down: { en: () => "Roblox isn't answering right now. Please try again in a minute.", ru: () => "Roblox сейчас не отвечает. Попробуй ещё раз через минуту." },
  you: { en: "Is this you?", ru: "Это ты?" },
  yes: { en: "Yes, that's me", ru: "Да, это я" }, no: { en: "No, another one", ru: "Нет, другой" },
  saved: { en: n => `✅ Saved: **${n}**. Rewards will go to this account. New username? Just press the button again.`, ru: n => `✅ Запомнил: **${n}**. Награды придут на этот аккаунт. Сменишь ник, просто нажми кнопку ещё раз.` },
  taken: { en: (n, p) => `**${n}** is already linked to another person here. If it's your account, prove it:\n\n1. Open your profile on Roblox and press Edit.\n2. Put this into About: \`${p}\`\n3. Come back and press **Check**.\n\nYou can remove the phrase afterwards. We never need your password.`,
    ru: (n, p) => `Ник **${n}** уже записан за другим человеком. Если это твой аккаунт, докажи:\n\n1. Открой свой профиль в Roblox и нажми изменить.\n2. Вставь в описание: \`${p}\`\n3. Вернись и нажми **Проверить**.\n\nПотом фразу можно стереть. Пароль нам не нужен.` },
  check: { en: "Check", ru: "Проверить" },
  nope: { en: p => `I don't see the phrase in the profile yet. It should be exactly: \`${p}\`\nRoblox can take a minute to update.`, ru: p => `Пока не вижу фразу в описании профиля. Она должна быть точно такой: \`${p}\`\nRoblox может обновлять профиль около минуты.` },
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

/** Найти человека в Roblox: {id, name, show, face}, null, если такого нет. Roblox не ответил: ошибка. */
export async function look(env, name) {
  name = String(name ?? "").trim().replace(/^@/, "");
  if (!/^\w{3,20}$/.test(name)) return null;
  const r = await fetch((env.ROBLOX_API || "https://users.roblox.com") + "/v1/usernames/users", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ usernames: [name], excludeBannedUsers: true }), signal: AbortSignal.timeout(6000) });
  if (!r.ok) throw new Error("roblox " + r.status);
  const u = (await r.json()).data[0];
  if (!u) return null;
  const face = await fetch((env.ROBLOX_API || "https://thumbnails.roblox.com") + `/v1/users/avatar-headshot?userIds=${u.id}&size=150x150&format=Png&isCircular=false`, { signal: AbortSignal.timeout(4000) })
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
/** Что уже известно: {has(k), asked(k)}. Память бота плюс свежие записи, которые он ещё не забрал. */
export async function book(api, h) {
  const [memory, id] = await Promise.all([api.memory(), note(api, h)]), names = { ...(memory.nicks || {}) }, asked = {};
  for (const m of id ? (await api.ask(`/channels/${id}/messages?limit=100`)).filter(m => m.author.id === h.me).reverse() : []) {
    const g = /^(NICK|ASK) (\{.*\})$/.exec(m.content);
    if (!g) continue;
    const x = JSON.parse(g[2]);
    if (g[1] === "NICK") { for (const k of Object.keys(names)) if (k !== x.k && names[k].id === x.id) delete names[k]; names[x.k] = { id: x.id, name: x.name }; } else for (const k of x.k) asked[k] = born(m.id);
  }
  return { memory, name: k => names[k]?.name, holder: id => Object.keys(names).find(k => names[k].id === Number(id)), asked: (k, now) => now - (asked[k] || 0) < DAY };
}
const write = async (api, h, word, x) => api.call("POST", `/channels/${await note(api, h, true)}/messages`, { content: `${word} ${JSON.stringify(x)}`, allowed_mentions: { parse: [] } });
export const keep = async (api, h, user, u) => write(api, h, "NICK", { k: await api.print(user), id: Number(u.id), name: u.name });

/** Фраза для описания профиля: у каждого человека и аккаунта своя. Обычные слова, чтобы фильтр Roblox их не закрыл. */
const WORDS = "apple river snow tiger cloud piano lemon garden rocket winter silver forest pencil orange island candle button planet rabbit window summer bridge cookie dragon ladder mirror pocket ribbon saddle tunnel valley wagon".split(" ");
export const phrase = async (api, user, id) => { const p = await api.print(`${user}|${id}`); return [0, 2, 4, 6].map(i => WORDS[parseInt(p.slice(i, i + 2), 16) % 32]).join(" "); };

// ---------------------------------------------------------------- кнопки

const prove = (lang, id, name) => ({ type: 1, components: [{ type: 2, style: 3, label: T.check[lang], emoji: { name: "🔎" }, custom_id: `nick:own:${lang}:${id}:${name}` }, { type: 2, style: 2, label: T.no[lang], custom_id: "nick:open:" + lang }] });
export function nick(it, api, later, h) {
  const [, act, lg, id, name] = it.data.custom_id.split(":"), lang = lg === "ru" ? "ru" : "en", user = it.member.user.id;
  const edit = body => api.call("PATCH", `/webhooks/${it.application_id}/${it.token}/messages/@original`, { content: "", embeds: [], components: [], allowed_mentions: { parse: [] }, ...body });
  const fail = () => edit({ content: T.down[lang](), components: [askNick(lang)] });
  if (act === "ask" && it.type === 5) {
    const typed = String((it.data.components?.[0]?.component || {}).value || "").trim().slice(0, 21).replace(/[^\w@ а-яё-]/gi, "");
    later((async () => {
      const u = await api.roblox(typed);
      if (!u) return edit({ content: T.none[lang](typed.replace(/^@/, "") || "?"), components: [askNick(lang)] });
      return edit({ embeds: [{ title: T.you[lang], description: `**${u.show}**\n@${u.name}`, url: `https://www.roblox.com/users/${u.id}/profile`, color: 0x7de3ff, ...(u.face && { thumbnail: { url: u.face } }) }],
        components: [{ type: 1, components: [{ type: 2, style: 3, label: T.yes[lang], emoji: { name: "✅" }, custom_id: `nick:yes:${lang}:${u.id}:${u.name}` }, { type: 2, style: 2, label: T.no[lang], custom_id: "nick:open:" + lang }] }] });
    })().catch(fail));
    return { type: 5, data: { flags: 64 } };
  }
  if (act === "yes" && /^\d+$/.test(id)) {
    later((async () => {
      const mine = await api.print(user), who = (await book(api, h)).holder(id);
      if (who && who !== mine) return edit({ content: T.taken[lang](name, await phrase(api, user, id)), components: [prove(lang, id, name)] });
      await keep(api, h, user, { id, name });
      return edit({ content: T.saved[lang](name) });
    })().catch(fail));
    return { type: 6 };
  }
  if (act === "own" && /^\d+$/.test(id)) {
    later((async () => {
      const p = await phrase(api, user, id), about = (await api.about(id)).toLowerCase().replace(/\s+/g, " ");
      if (!about.includes(p)) return edit({ content: T.nope[lang](p), components: [prove(lang, id, name)] });
      await keep(api, h, user, { id, name });
      return edit({ content: T.saved[lang](name) });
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
