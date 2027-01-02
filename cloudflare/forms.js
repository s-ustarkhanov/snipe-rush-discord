import { askNick, book, keep, needNick } from "./nicks.js";
// Кнопки и анкеты в Discord: заявки в команду, жалобы. Ответ на кнопку приходит сюда сразу, бот при этом не нужен.
const ACCENT = { mod: 0x4cc38a, helper: 0x5bc8ff, creator: 0xe05cb0, report: 0xff6b6b };
const ICON = { mod: "🛡️", helper: "🤝", creator: "🎥", report: "🛟", staff: "⚠️" };
const field = (id, en, ru, o = {}) => ({ id, t: { en, ru }, ...o });
const AGE = field("age", "Are you 16 or older?", "Тебе есть 16 лет?", { pick: [["yes", "Yes", "Да"], ["no", "No", "Нет"]], hint: { en: "We only ask yes or no. Don't write your age.", ru: "Только да или нет. Сам возраст не пиши." } });
export const FORMS = {
  mod: { title: { en: "Become a moderator", ru: "Стать модератором" }, name: { en: "moderator", ru: "модератор" }, fields: [AGE,
    field("when", "When are you usually online?", "Когда ты обычно в сети?", { max: 200, ph: { en: "Weekdays 17:00 to 21:00, London time", ru: "Будни с 17 до 21 по Москве" } }),
    field("why", "Why do you want to moderate here?", "Почему хочешь быть модератором?", { long: 1, min: 20, max: 700 }),
    field("case", "Two players insult each other. Your steps?", "Двое ругаются в чате. Что сделаешь?", { long: 1, min: 20, max: 700 }),
    field("before", "Have you moderated before? Where?", "Был опыт модерации? Где?", { max: 300, opt: 1 })] },
  helper: { title: { en: "Become a helper", ru: "Стать хелпером" }, name: { en: "helper", ru: "хелпер" }, fields: [
    field("when", "When are you usually online?", "Когда ты обычно в сети?", { max: 200 }),
    field("know", "What do you know best in the game?", "Что ты лучше всего знаешь в игре?", { long: 1, min: 10, max: 500 }),
    field("case", "A newbie asks how to play. Your answer?", "Новичок спросил, как играть. Твой ответ?", { long: 1, min: 20, max: 700 })] },
  creator: { title: { en: "Creators and streamers", ru: "Контент-мейкеры и стримеры" }, name: { en: "creator", ru: "контент-мейкер" }, fields: [
    field("kind", "What do you make?", "Что ты делаешь?", { menu: [["youtuber", "▶️", "YouTube videos", "Видео на YouTube", "YouTuber", "ютубер"], ["streamer", "🔴", "Streams", "Стримы", "streamer", "стример"], ["creator", "🎥", "TikTok, shorts and other", "TikTok, шортсы и другое", "creator", "контент-мейкер"]] }),
    field("link", "Link to your channel", "Ссылка на твой канал", { max: 200, ph: { en: "https://youtube.com/@name", ru: "https://youtube.com/@name" } }),
    field("size", "Followers and average views", "Подписчики и средние просмотры", { max: 200, hint: { en: "Small channels are welcome too.", ru: "Маленьким каналам тоже рады." } }),
    field("plan", "What do you want to make about the game?", "Что хочешь снять про игру?", { long: 1, min: 10, max: 700 }),
    field("nick", "Your Roblox username", "Твой ник в Roblox", { min: 3, max: 20 })] },
  report: { title: { en: "Private report", ru: "Личное обращение" }, fields: [
    field("kind", "What happened?", "Что случилось?", { menu: [["cheat", "🎯", "Cheater in the game", "Читер в игре"], ["rude", "💢", "Insults, threats, spam", "Оскорбления, угрозы, спам"], ["ban", "⚖️", "I disagree with a punishment", "Не согласен с наказанием"],
      ["buy", "🛒", "Purchase or prize didn't arrive", "Не пришла покупка или приз"], ["hole", "🕳️", "Exploit in the game", "Дыра в игре"], ["staff", "⚠️", "Complaint about staff", "Жалоба на команду"], ["other", "💬", "Something else", "Другое"]] }),
    field("who", "Who is it about?", "На кого жалоба?", { max: 100, opt: 1, ph: { en: "Roblox or Discord name", ru: "Ник в Roblox или Discord" } }),
    field("what", "Tell us what happened", "Расскажи, что было", { long: 1, min: 10, max: 1500, hint: { en: "Mode, time, what they did. Never send passwords or codes.", ru: "Режим, время, что было. Пароли и коды не присылай." } }),
    field("file", "Screenshots or a short video", "Скриншоты или короткое видео", { files: 3, opt: 1 })] },
};
const SAY = {
  done: { en: t => `✅ Sent! Everything about it is here: <#${t}>. Only you and the team can see it.`, ru: t => `✅ Отправлено! Всё по нему здесь: <#${t}>. Видишь только ты и команда.` },
  one: { en: t => `You already have an open one: <#${t}>. Add details there.`, ru: t => `У тебя уже есть открытое: <#${t}>. Допиши туда.` },
  young: { en: () => "Moderators need to be 16 or older. You can still apply as a helper, we'd love that!", ru: () => "Модераторами берём с 16 лет. Но можно подать заявку в хелперы, будем рады!" },
  link: { en: () => "The link should start with https:// and lead to your channel. Please try again.", ru: () => "Ссылка должна начинаться с https:// и вести на твой канал. Попробуй ещё раз." },
  fail: { en: () => "Something went wrong and it wasn't sent. Please try again in a minute.", ru: () => "Не получилось отправить. Попробуй ещё раз через минуту." },
  big: { en: () => "Your files are too big for the bot. Please drop them here.", ru: () => "Файлы для бота слишком большие. Кинь их сюда, пожалуйста." },
  hiApply: { en: u => `<@${u}>, thanks! Here is your application. The server owner reads every one and answers here.`, ru: u => `<@${u}>, спасибо! Вот твоя заявка. Их читает владелец сервера и отвечает здесь.` },
  hiReport: { en: u => `<@${u}>, we got it. The team will answer here. You can add more screenshots or details below.`, ru: u => `<@${u}>, приняли. Команда ответит здесь. Ниже можно дописать или добавить скриншоты.` },
  solved: { en: "It's solved", ru: "Вопрос решён" },
  closed: { en: u => `✅ Closed by <@${u}>.`, ru: u => `✅ Закрыл(а) <@${u}>.` },
};
const hex = s => Uint8Array.from(s.match(/../g) || [], x => parseInt(x, 16));
export async function signed(req, body, key) {
  const sig = req.headers.get("X-Signature-Ed25519") || "", at = req.headers.get("X-Signature-Timestamp") || "";
  if (!/^[0-9a-f]{128}$/i.test(sig) || !/^\d{1,12}$/.test(at)) return false;
  const k = await crypto.subtle.importKey("raw", hex(key), { name: "Ed25519" }, false, ["verify"]);
  return crypto.subtle.verify({ name: "Ed25519" }, k, hex(sig), new TextEncoder().encode(at + body));
}
const only = { parse: [] };
const quiet = text => ({ type: 4, data: { flags: 64, content: text, allowed_mentions: only } });
export function form(kind, lang, rest) {
  const f = FORMS[kind];
  return { type: 9, data: { title: f.title[lang], custom_id: ["form", kind, lang, ...rest].join(":"), components: f.fields.map(x => {
    const c = x.pick ? { type: 21, custom_id: x.id, options: x.pick.map(([v, en, ru]) => ({ value: v, label: lang === "ru" ? ru : en })) }
      : x.menu ? { type: 3, custom_id: x.id, options: x.menu.map(([v, e, en, ru]) => ({ value: v, label: lang === "ru" ? ru : en, emoji: { name: e } })) }
      : x.files ? { type: 19, custom_id: x.id, min_values: 0, max_values: x.files }
      : { type: 4, custom_id: x.id, style: x.long ? 2 : 1, min_length: x.min || 1, max_length: x.max, ...(x.ph && { placeholder: x.ph[lang] }) };
    return { type: 18, label: x.t[lang], ...(x.hint && { description: x.hint[lang] }), component: { ...c, required: !x.opt } };
  }) } };
}
function answers(data) {
  const out = {};
  for (const row of data.components || []) {
    const c = row.component || row.components?.[0];
    if (c) out[c.custom_id] = c.values ?? c.value ?? "";
  }
  return out;
}
const clean = s => String(s ?? "").trim().replace(/\n{3,}/g, "\n\n");

// api: { ask, call(method, path, body), upload(path, body, files), place() }
export async function interact(it, api, later) {
  if (it.type === 1) return { type: 1 };
  const user = it.member?.user || it.user, id = String(it.data?.custom_id || ""), early = id.split(":");
  if (it.type === 3 && early[0] === "open" && FORMS[early[1]] && it.member) return form(early[1], early[2] === "ru" ? "ru" : "en", early.slice(3)); // сразу, пока Discord не устал ждать
  const h = await api.place();
  if (!it.member || it.guild_id !== h.gid) return quiet("This only works on our server.");
  const [act, kind, lg, ...rest] = id.split(":"), lang = lg === "ru" ? "ru" : "en";
  if (it.type === 3 && act === "solved") {
    later(api.call("PATCH", `/channels/${it.channel_id}`, { archived: true }));
    return { type: 4, data: { content: SAY.closed[kind === "ru" ? "ru" : "en"](user.id), allowed_mentions: only } };
  }
  if (it.type === 3 && act === "color") {
    const ru = kind === "ru", t = (en, r) => ru ? r : en, want = it.data.values?.[0];
    if (!h.booster || !it.member.roles.includes(h.booster)) return quiet(t("Name colors are for server boosters.", "Цвет ника выбирают те, кто забустил сервер."));
    later((async () => {
      for (const id of h.colors) if (id !== want && it.member.roles.includes(id)) await api.call("DELETE", `/guilds/${h.gid}/members/${user.id}/roles/${id}`);
      if (h.colors.includes(want)) await api.call("PUT", `/guilds/${h.gid}/members/${user.id}/roles/${want}`);
      await api.painted(user.id, h.colors.includes(want) ? want : null);
      return t("🎨 Done, take a look at your name.", "🎨 Готово, посмотри на свой ник.");
    })().catch(() => SAY.fail[ru ? "ru" : "en"]()).then(content => api.call("PATCH", `/webhooks/${it.application_id}/${it.token}/messages/@original`, { content })));
    return { type: 5, data: { flags: 64 } };
  }
  if (it.type === 5 && act === "form" && FORMS[kind]) {
    const a = answers(it.data);
    if (kind === "mod" && a.age !== "yes") return quiet(SAY.young[lang]());   // ответ никуда не записывается
    if (kind === "creator" && !/^https:\/\/[\w-]+(\.[\w-]+)+(\/\S*)?$/.test(clean(a.link))) return quiet(SAY.link[lang]());
    later(accept(it, api, h, user, kind, lang, a, rest).catch(() => SAY.fail[lang]()).then(x =>
      api.call("PATCH", `/webhooks/${it.application_id}/${it.token}/messages/@original`, { ...(x.content ? x : { content: x }), allowed_mentions: only })));
    return { type: 5, data: { flags: 64 } };
  }
  return quiet(SAY.fail[lang]());
}

async function accept(it, api, h, user, kind, lang, a, rest) {
  const f = FORMS[kind], report = kind === "report", what = report && [].concat(a.kind)[0], staff = what === "staff";
  const parent = staff && /^\d{15,21}$/.test(rest[0] || "") ? rest[0] : it.channel_id;   // жалобу на команду видит только владелец
  const made = kind === "creator" && f.fields[0].menu.find(m => m[0] === [].concat(a.kind)[0]);
  const icon = made ? made[1] : report ? f.fields[0].menu.find(m => m[0] === what)?.[1] || ICON.report : ICON[kind];
  const word = made ? made[lang === "ru" ? 5 : 4] : report ? f.fields[0].menu.find(m => m[0] === what)?.[lang === "ru" ? 3 : 2] || f.title[lang] : f.name[lang];
  const tail = ` · ${user.username}`, name = `${icon} ${word}`.slice(0, 99 - tail.length) + tail;
  const mine = (await api.ask(`/guilds/${h.gid}/threads/active`)).threads.filter(t => t.owner_id === h.me && t.name.endsWith(tail) && [it.channel_id, parent].includes(t.parent_id));
  if (report ? mine.length >= 3 : mine.some(t => t.name === name)) return SAY.one[lang](mine[0].id);
  const t = await api.call("POST", `/channels/${parent}/threads`, { name, type: 12, invitable: false, auto_archive_duration: 10080 });
  await api.call("PUT", `/channels/${t.id}/thread-members/${user.id}`);
  const show = f.fields.filter(x => !x.files && !x.pick && clean(a[x.id])).map(x => {
    const v = [].concat(a[x.id])[0], m = x.menu?.find(m => m[0] === v);
    return `**${x.t[lang]}**\n${m ? m[lang === "ru" ? 3 : 2] : clean(v)}`;
  });
  // Ник в Roblox: из анкеты, иначе тот, что бот уже знает. Не нашли: попросим кнопкой.
  let known = null;
  try {
    const u = a.nick && await api.roblox(clean(a.nick));
    const b = await book(api, h), mine = await api.print(user.id), who = u && b.holder(u.id);
    if (u && (!who || who === mine)) { await keep(api, h, user.id, u); known = u.name; } else known = b.name(mine); // чужой ник из анкеты не записываем: попросим доказать кнопкой
  } catch { /* Roblox или память не ответили: анкета важнее */ }
  if (known && !a.nick) show.push(`**${lang === "ru" ? "Ник в Roblox" : "Roblox username"}**\n${known}`);
  const body = { content: SAY[report ? "hiReport" : "hiApply"][lang](user.id), allowed_mentions: { users: [user.id] },
    embeds: [{ description: show.join("\n\n").slice(0, 4000), color: ACCENT[kind] }],
    ...(report && { components: [{ type: 1, components: [{ type: 2, style: 2, label: SAY.solved[lang], emoji: { name: "✅" }, custom_id: "solved:" + lang }] }] }) };
  await api.call("POST", `/channels/${t.id}/messages`, body);
  const files = [].concat(a.file || []).map(i => it.data.resolved?.attachments?.[i]).filter(Boolean);
  if (files.length) {
    const sum = files.reduce((n, x) => n + x.size, 0);
    const sent = sum < 9.5e6 && await api.upload(`/channels/${t.id}/messages`, files).catch(() => false);
    if (!sent) await api.call("POST", `/channels/${t.id}/messages`, { content: SAY.big[lang](), allowed_mentions: only });
  }
  await api.tell({ name, word: `${icon} ${word}`, lang, thread: t.id, secret: !report || staff }).catch(() => {});
  return known || staff ? SAY.done[lang](t.id) : { content: SAY.done[lang](t.id) + "\n\n" + needNick(lang), components: [askNick(lang)] };
}

// ---------------------------------------------------------------- набег: много новых аккаунтов разом

const born = id => Number((BigInt(id) >> 22n) + 1420070400000n);
export function raid(messages, now = Date.now()) {
  const joins = messages.filter(m => m.type === 7 && now - born(m.id) < 5 * 60e3);
  const young = joins.filter(m => now - born(m.author.id) < 7 * 864e5);
  return joins.length >= 10 && young.length >= joins.length * 0.6 ? { joins: joins.length, young: young.length } : null;
}
