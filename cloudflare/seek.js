// Найти игрока по нику в Roblox. Чужой Discord бот никогда не показывает сам: тот, кого ищут, получает запрос в закрытой ветке
// и решает. Тому, кто ищет, ответ всегда один и тот же, поэтому узнать, есть ли человек на сервере, так нельзя.
import { askNick, book, write } from "./nicks.js";
const DAY = 864e5, LIMIT = 5;
const T = {
  title: { en: "Find a player", ru: "Найти игрока" }, label: { en: "Their Roblox username", ru: "Ник игрока в Roblox" },
  hint: { en: "They will see your Discord name and your Roblox username.", ru: "Игрок увидит твоё имя в Discord и твой ник в Roblox." },
  first: { en: "Add your own Roblox username first, so the other player can see who is asking.", ru: "Сначала укажи свой ник в Roblox, чтобы другой игрок понял, кто его ищет." },
  bad: { en: "That doesn't look like a Roblox username: 3 to 20 letters, numbers or _.", ru: "Это не похоже на ник в Roblox: нужно от 3 до 20 английских букв, цифр или _." },
  self: { en: "That's your own username 🙂", ru: "Это твой собственный ник 🙂" },
  many: { en: `You can send ${LIMIT} requests a day. Try again tomorrow.`, ru: `В день можно отправить ${LIMIT} запросов. Попробуй завтра.` },
  sent: { en: n => `🔎 If **${n}** is on this server and can be found, they've got your request. When they accept, I'll mention you in a private chat with them. No answer means they'd rather not, please don't push.`, ru: n => `🔎 Если **${n}** есть на сервере и поиск не отключён, запрос уже у этого игрока. Когда его примут, я позову тебя в закрытый чат на двоих. Нет ответа, значит человек не хочет, не настаивай.` },
  ask: { en: (to, from, name, nick) => `🔎 <@${to}>, **${name}** (<@${from}>) is looking for you. Roblox username: **${nick}**.\n\nIf you accept, they will see your Discord and you can talk here. If you decline, they won't be told.\n\nA username doesn't prove it's really someone you know. Not sure who this is? Decline. Never share your address, phone or passwords. Moderators can read this chat.`,
    ru: (to, from, name, nick) => `🔎 <@${to}>, тебя ищет **${name}** (<@${from}>). Ник в Roblox: **${nick}**.\n\nЕсли примешь, этот человек увидит твой Discord, и вы сможете переписываться здесь. Если отклонишь, ему об этом не скажут.\n\nНик не доказывает, что это правда твой знакомый. Не знаешь, кто это? Отклони. Адрес, телефон и пароли не пиши никому. Этот чат могут читать модераторы.` },
  yes: { en: "Accept", ru: "Принять" }, no: { en: "Decline", ru: "Отклонить" }, stop: { en: "Turn off search for me", ru: "Больше не присылать" },
  meet: { en: (a, b) => `🤝 <@${a}>, <@${b}> accepted your request. Say hi! You can also make a voice room together.`, ru: (a, b) => `🤝 <@${a}>, <@${b}> принимает твой запрос. Поздоровайся! Можно ещё создать общую голосовую комнату.` },
  ok: { en: "✅ Accepted", ru: "✅ Запрос принят" }, room: { en: "Create a room", ru: "Создать комнату" },
  declined: { en: "Declined. This person can't send you requests any more, and they won't be told.", ru: "Отклонено. Этот человек больше не сможет присылать тебе запросы, и ему об этом не скажут." },
  stopped: { en: "Done: nobody can find you by your username now. You can turn it back on with the **Search settings** button.", ru: "Готово: по нику тебя больше никто не найдёт. Включить обратно можно кнопкой **Настройки поиска** в канале, где ищут команду." },
  gone: { en: "This person has already left the server.", ru: "Этот человек уже вышел с сервера." },
  notyou: { en: "Only the person who got the request can answer it.", ru: "Ответить может только тот, кому пришёл запрос." },
  fail: { en: "Something went wrong. Please try again in a minute.", ru: "Не получилось. Попробуй ещё раз через минуту." },
  on: { en: "🔎 Players on this server can send you a request by your Roblox username. They see your Discord only if you accept.", ru: "🔎 Игроки этого сервера могут прислать тебе запрос по нику в Roblox. Твой Discord они увидят, только если ты примешь." },
  off: { en: "🔒 Search is off: nobody can send you a request by your username.", ru: "🔒 Поиск отключён: по нику тебе никто не пришлёт запрос." },
  none: { en: "You haven't added your username with the button yet, so nobody can find you by it.", ru: "Ты ещё не указывал(а) ник кнопкой, поэтому по нему тебя никто не найдёт." },
  turnoff: { en: "Turn off", ru: "Отключить" }, turnon: { en: "Turn on", ru: "Включить" },
};
const b = (label, custom_id, style, name) => ({ type: 2, style, label, custom_id, ...(name && { emoji: { name } }) }), row = (...components) => ({ type: 1, components });
/** Строка «можно ли меня найти» с кнопкой: её видно там же, где человек указал ник. */
export const settings = (lang, on) => ({ text: T[on ? "on" : "off"][lang], row: row(on ? b(T.turnoff[lang], "seek:off:" + lang, 2, "🔒") : b(T.turnon[lang], "seek:on:" + lang, 2, "🔎")) });
export const seekForm = lang => ({ type: 9, data: { title: T.title[lang], custom_id: "seek:ask:" + lang, components: [{ type: 18, label: T.label[lang], description: T.hint[lang],
  component: { type: 4, custom_id: "nick", style: 1, min_length: 3, max_length: 21, required: true, placeholder: "Builderman" } }] } });
const plain = s => String(s).replace(/[*_~|`>\\[\]()<@#]/g, "").trim().slice(0, 32) || "?";

export function seek(it, api, later, h) {
  const [, act, lg, from, to] = it.data.custom_id.split(":"), lang = lg === "ru" ? "ru" : "en", user = it.member.user, me = user.id;
  const edit = body => api.call("PATCH", `/webhooks/${it.application_id}/${it.token}/messages/@original`, { components: [], allowed_mentions: { parse: [] }, ...body });
  const run = (type, job) => { later(job().catch(e => { console.error(String(e.message)); return type === 5 && edit({ content: T.fail[lang] }); })); return type === 5 ? { type: 5, data: { flags: 64 } } : { type: 6 }; };
  if (act === "ask" && it.type === 5) return run(5, async () => {
    const typed = String((it.data.components?.[0]?.component || {}).value || "").trim().replace(/^@/, ""), k = await api.print(me), book_ = await book(api, h), mine = book_.name(k);
    if (!mine) return edit({ content: T.first[lang], components: [askNick(lang)] });
    if (!/^\w{3,20}$/.test(typed)) return edit({ content: T.bad[lang] });
    if (typed.toLowerCase() === mine.toLowerCase()) return edit({ content: T.self[lang] });
    const now = Date.now(), today = book_.seeks.filter(s => now - s.at < DAY);
    if (today.filter(s => s.k === k).length >= LIMIT) return edit({ content: T.many[lang] });
    const who = book_.open(typed), send = who && !book_.refused(who.k, k) && !book_.seeks.some(s => s.k === k && s.to === who.k) && today.filter(s => s.to === who.k).length < LIMIT;
    await write(api, h, "SEEK", { k, to: send ? who.k : "" }); // пишем и впустую: иначе лимит выдал бы, нашёлся ли человек
    if (send) await knock(api, h, who, { id: me, nick: mine, name: plain(it.member.nick || user.global_name || user.username) }).catch(e => console.error(String(e.message)));
    return edit({ content: T.sent[lang](typed) });
  });
  if (["me", "on", "off"].includes(act)) return run(act === "me" ? 5 : 6, async () => {
    const k = await api.print(me), now = (await book(api, h)).find(k);
    if (act === "me" ? now === null : !(now !== null || act === "off")) return edit({ content: T.none[lang], components: [askNick(lang)] });
    if (act !== "me") await write(api, h, act === "on" ? "ON" : "OFF", act === "on" ? { k, u: me, l: lang } : { k });
    const s = settings(lang, act === "me" ? now : act === "on");
    return edit({ content: s.text, embeds: [], components: [s.row] });
  });
  if (["yes", "no", "stop"].includes(act) && /^\d{15,21}$/.test(from) && to) {
    if (me !== to) return { type: 4, data: { flags: 64, content: T.notyou[lang] } }; // модератор видит ветку, но решает не он
    return run(6, async () => {
      const close = async text => { await edit({ content: text }); await api.call("PATCH", `/channels/${it.channel_id}`, { archived: true, locked: true }); };
      if (act === "yes") {
        try { await api.call("PUT", `/channels/${it.channel_id}/thread-members/${from}`); } catch { return close(T.gone[lang]); }
        await edit({ content: T.ok[lang] });
        return api.call("POST", `/channels/${it.channel_id}/messages`, { content: T.meet[lang](from, to), components: [row(b(T.room[lang], "room:new:" + lang, 3, "🚪"))], allowed_mentions: { users: [from] } });
      }
      if (act === "stop") await write(api, h, "OFF", { k: await api.print(me) });
      await write(api, h, "NO", { k: await api.print(me), from: await api.print(from) });
      return close(T[act === "stop" ? "stopped" : "declined"][lang]);
    });
  }
  return { type: 4, data: { flags: 64, content: T.fail[lang] } };
}

/** Закрытая ветка в канале с никами: в ней только тот, кого ищут. Тот, кто ищет, попадёт в неё после «Принять». */
async function knock(api, h, who, x) {
  const lang = who.l === "ru" ? "ru" : "en";
  if (!h.nick || who.u === x.id) return;
  await api.ask(`/guilds/${h.gid}/members/${who.u}`); // уже вышел: ошибка, и ветки не будет
  const t = await api.call("POST", `/channels/${h.nick}/threads`, { name: `🔎 ${x.nick}`, type: 12, invitable: false, auto_archive_duration: 4320 });
  await api.call("PUT", `/channels/${t.id}/thread-members/${who.u}`);
  const id = a => `seek:${a}:${lang}:${x.id}:${who.u}`;
  await api.call("POST", `/channels/${t.id}/messages`, { content: T.ask[lang](who.u, x.id, x.name, x.nick), allowed_mentions: { users: [who.u] },
    components: [row(b(T.yes[lang], id("yes"), 3, "✅"), b(T.no[lang], id("no"), 2), b(T.stop[lang], id("stop"), 2, "🔒"))] });
}
