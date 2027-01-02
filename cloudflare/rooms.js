// Комнаты игроков: человек нажимает «Создать комнату», бот делает голосовой канал и слушается его хозяина.
// Хозяин записан в правах комнаты, поэтому отдельная память не нужна. Закрытую комнату видно всем, команда может войти в любую.
const B = { VIEW: 1n << 10n, SEND: 1n << 11n, CONNECT: 1n << 20n, SPEAK: 1n << 21n, OWNER: 1n << 8n /* приоритетный голос, он же метка хозяина */, MSG: 1n << 13n, LONG: 1n << 42n /* хозяин бустер: комната ждёт дольше */ };
const IN = B.VIEW | B.CONNECT, MAX = 20, MIN = 60e3;
const born = id => Number((BigInt(id) >> 22n) + 1420070400000n);
const only = { parse: [] }, L = (lang, en, ru) => lang === "ru" ? ru : en;
export const AIMS = { play: ["🎮", "Play together", "Поиграть вместе"], talk: ["💬", "Hang out and talk", "Пообщаться"], friends: ["👋", "Find friends", "Найти друзей"], clan: ["🏰", "Clan recruiting", "Набор в клан"] };
const ICONS = Object.values(AIMS).map(a => a[0]);
// Название видят все, а фильтр Discord названия от бота не проверяет.
const RUDE = /ху[йеёяюи]|п[иі]зд|бля(?![шх])|[её]б[аиоеуёнл]|ебуч|муд[аи]к|пид[ао]р|гандон|шлюх|шалав|(?<![а-яё])(сук[аи]|хач[иа]?|жиды?|порн|секс|нигер)(?![а-яё])|(?<![а-яё])порн|fuck|shit|cunt|bitch|nigg|\bfag|whore|porn|\bsex|18\+|nude|гитлер|hitler|\bnazi|free ?robux|nitro|discord\.?gg|https?:|\.(com|ru|gg|net|xyz)\b/i;
export const nice = s => String(s ?? "").replace(/[\u0000-\u001f\u200b-\u200f\u202a-\u202e@#:`*_~|<>\\]/g, "").replace(/\s+/g, " ").trim().slice(0, 40);
const rude = s => RUDE.test(s) || RUDE.test(s.replace(/[\s.\-]/g, ""));

export const isRoom = c => c.type === 2 && !!owner(c) && ICONS.some(i => c.name.startsWith(i));
const has = (o, bit) => (BigInt(o.allow) & bit) !== 0n;
export const owner = c => (c.permission_overwrites || []).find(o => o.type === 1 && has(o, B.OWNER))?.id;
const longer = c => has(c.permission_overwrites.find(o => o.id === owner(c)), B.LONG), patience = c => longer(c) ? 30 : 10;
const locked = (c, gid) => (BigInt((c.permission_overwrites || []).find(o => o.id === gid)?.deny || 0) & B.CONNECT) !== 0n;
const ow = (id, type, allow, deny = 0n) => ({ id, type, allow: String(allow), deny: String(deny) });
const user = (id, label, max = 1) => ({ type: 1, components: [{ type: 5, custom_id: id, placeholder: label, min_values: 1, max_values: max }] });
const key = (id, label, emoji, style = 2) => ({ type: 2, style, label, emoji: { name: emoji }, custom_id: id });

export function roomForm(lang, c, vip) {
  const t = (en, ru) => L(lang, en, ru);
  return { type: 9, data: { title: c ? t("Room settings", "Настройки комнаты") : t("Create a room", "Создать комнату"), custom_id: `room:${c ? "save" : "make"}:${lang}`, components: [
    { type: 18, label: t("Name", "Название"), component: { type: 4, custom_id: "name", style: 1, min_length: 2, max_length: 40, required: true, ...(c ? { value: c.name.split(" ").slice(1).join(" ").slice(0, 40) || "Room" } : { placeholder: t("Duels till midnight", "Дуэли до ночи") }) } },
    { type: 18, label: t("What is it for?", "Зачем комната?"), component: { type: 21, custom_id: "aim", required: true, options: Object.entries(AIMS).map(([v, a]) => ({ value: v, label: L(lang, a[1], a[2]), ...(c && c.name.startsWith(a[0]) && { default: true }) })) } },
    { type: 18, label: t("How many people?", "Сколько человек?"), component: { type: 21, custom_id: "size", required: true, options: [3, 5, 10, 25, ...(vip ? [50] : [])].map(n => ({ value: String(n), label: String(n), ...((c ? c.user_limit : 5) === n && { default: true }) })) } },
    ...(c ? [] : [{ type: 18, label: t("Who can join?", "Кто может зайти?"), component: { type: 21, custom_id: "door", required: true, options: [{ value: "open", label: t("Everyone", "Все"), default: true }, { value: "ask", label: t("Only people I let in", "Только те, кого я пущу") }] } }]),
  ] } };
}
function panel(lang, c, gid) {
  const t = (en, ru) => L(lang, en, ru), shut = locked(c, gid);
  return { allowed_mentions: { users: [owner(c)] }, content: t(
    `👑 Room owner: <@${owner(c)}>\n${shut ? "🔒 Closed: people ask to join, the owner lets them in." : "🔓 Open to everyone."}\nThe room disappears ${patience(c)} minutes after the owner leaves. Server rules work here too, and moderators can come in.`,
    `👑 Хозяин комнаты: <@${owner(c)}>\n${shut ? "🔒 Закрыта: просятся войти, хозяин решает." : "🔓 Открыта для всех."}\nКомната исчезнет через ${patience(c)} минут после ухода хозяина. Правила сервера действуют и здесь, модераторы могут зайти.`),
    components: [{ type: 1, components: [shut ? key(`room:open:${lang}`, t("Open", "Открыть"), "🔓", 1) : key(`room:lock:${lang}`, t("Close entry", "Закрыть вход"), "🔒", 1), key(`room:add:${lang}`, t("Let someone in", "Пустить"), "➕"), key(`room:kick:${lang}`, t("Kick and block", "Выгнать"), "🚫"), key(`room:edit:${lang}`, t("Settings", "Настройки"), "✏️"), key(`room:end:${lang}`, t("Delete room", "Удалить"), "🗑️", 4)] }] };
}
function advert(lang, c, gid) {
  const t = (en, ru) => L(lang, en, ru), aim = Object.values(AIMS).find(a => c.name.startsWith(a[0])) || AIMS.talk, shut = locked(c, gid);
  return { allowed_mentions: only, flags: 4096, content: `${aim[0]} **${nice(c.name.split(" ").slice(1).join(" "))}** · ${L(lang, aim[1], aim[2])}\n<#${c.id}> · ${t("owner", "хозяин")} <@${owner(c)}> · ${t("up to", "до")} ${c.user_limit}`,
    components: shut ? [{ type: 1, components: [key(`room:ask:${lang}:${c.id}`, t("Ask to join", "Попроситься"), "🚪", 1)] }] : [] };
}
const board = async (api, h, c) => (await api.ask(`/channels/${c.topicBoard}/messages?limit=50`)).find(m => m.author.id === h.me && m.content.includes(`<#${c.id}>`));

async function rename(api, h, c, lang) { // обновить объявление и табличку с кнопками
  const b = (await api.channels()).find(x => x.parent_id === c.parent_id && x.type === 0 && x.name.includes("🚪"));
  if (b) { c.topicBoard = b.id; const m = await board(api, h, c); if (m) await api.call("PATCH", `/channels/${b.id}/messages/${m.id}`, advert(lang, c, h.gid)); }
  const p = (await api.ask(`/channels/${c.id}/messages?limit=50`)).find(m => m.author.id === h.me && m.content.startsWith("👑"));
  if (p) await api.call("PATCH", `/channels/${c.id}/messages/${p.id}`, panel(lang, c, h.gid));
}
async function wipe(api, h, c) {
  const b = (await api.channels()).find(x => x.parent_id === c.parent_id && x.type === 0 && x.name.includes("🚪"));
  if (b) { c.topicBoard = b.id; const m = await board(api, h, c).catch(() => null); if (m) await api.call("DELETE", `/channels/${b.id}/messages/${m.id}`).catch(() => {}); }
  await api.call("DELETE", `/channels/${c.id}`);
}

/** Возвращает ответ Discord. later(промис) доделывает работу после ответа. */
export async function room(it, api, later, h, me) {
  const [, act, lg, extra] = it.data.custom_id.split(":"), lang = lg === "ru" ? "ru" : "en", t = (en, ru) => L(lang, en, ru);
  const say = text => ({ type: 4, data: { flags: 64, content: text, allowed_mentions: only } });
  const slow = job => { // Discord ждёт ответ три секунды, поэтому сначала «думаю», потом результат
    later(job().catch(() => t("It didn't work. Please try again in a minute.", "Не получилось. Попробуй ещё раз через минуту.")).then(text => api.call("PATCH", `/webhooks/${it.application_id}/${it.token}/messages/@original`, { content: text, allowed_mentions: only, components: [] }).catch(() => {})));
    return { type: 5, data: { flags: 64 } };
  };
  const a = {}, vip = !!h.booster && it.member.roles.includes(h.booster), size = () => Math.min(vip ? 50 : 25, Math.max(3, Number(a.size) || 5)), mark = vip ? B.LONG : 0n;
  for (const r of it.data.components || []) if (r.component) a[r.component.custom_id] = r.component.value ?? r.component.values;

  if (act === "new") return roomForm(lang, null, vip);
  if (act === "make") {
    const name = nice(a.name);
    if (name.length < 2 || rude(name)) return say(t("Please pick another name.", "Выбери другое название."));
    return slow(async () => {
      const all = await api.channels(), mine = all.filter(isRoom), old = mine.find(c => owner(c) === me);
      if (old) return t(`You already have a room: <#${old.id}>.`, `У тебя уже есть комната: <#${old.id}>.`);
      if (mine.length >= MAX) return t("All rooms are taken right now. Join one or try again later.", "Сейчас все комнаты заняты. Зайди в чужую или попробуй позже.");
      const here = all.find(c => c.id === it.channel_id), staff = await api.staff();
      const c = await api.call("POST", `/guilds/${h.gid}/channels`, { name: `${(AIMS[a.aim] || AIMS.play)[0]} ${name}`, type: 2, parent_id: here.parent_id, user_limit: size(),
        permission_overwrites: [ow(h.gid, 0, 0n, a.door === "ask" ? B.CONNECT : 0n), ow(h.me, 1, IN | B.SEND), ow(me, 1, IN | B.SPEAK | B.SEND | B.OWNER | mark), ...staff.map(r => ow(r, 0, IN))] });
      await api.call("POST", `/channels/${c.id}/messages`, panel(lang, c, h.gid));
      await api.call("POST", `/channels/${it.channel_id}/messages`, advert(lang, c, h.gid));
      return t(`✅ Your room is ready: <#${c.id}>. Join within 10 minutes. The buttons are in the room's chat.`, `✅ Комната готова: <#${c.id}>. Зайди в течение 10 минут. Кнопки управления в чате комнаты.`);
    });
  }
  if (act === "ask") return slow(async () => {
    const c = (await api.channels()).find(x => x.id === extra);
    if (!c || !isRoom(c)) return t("This room is already closed.", "Этой комнаты уже нет.");
    const o = c.permission_overwrites.find(x => x.id === me);
    if (o && !has(o, B.CONNECT)) return t("The owner isn't letting you in.", "Хозяин тебя не пускает.");
    if (o || !locked(c, h.gid)) return t(`You can join: <#${c.id}>.`, `Можно заходить: <#${c.id}>.`);
    const asked = (await api.ask(`/channels/${c.id}/messages?limit=30`)).some(m => m.author.id === h.me && m.content.startsWith("🚪") && m.content.includes(`<@${me}>`) && Date.now() - born(m.id) < 10 * MIN);
    if (!asked) await api.call("POST", `/channels/${c.id}/messages`, { content: t(`🚪 <@${owner(c)}>, <@${me}> wants to join.`, `🚪 <@${owner(c)}>, к вам просится <@${me}>.`), allowed_mentions: { users: [owner(c)] },
      components: [{ type: 1, components: [key(`room:yes:${lang}:${me}`, t("Let in", "Пустить"), "✅", 3), key(`room:no:${lang}:${me}`, t("No", "Не пускать"), "✖️", 2)] }] });
    return t("Asked. If the owner lets you in, you'll be able to join the room.", "Попросили. Если хозяин пустит, сможешь зайти.");
  });

  // Дальше кнопки внутри комнаты
  const c = (await api.channels()).find(x => x.id === it.channel_id);
  if (!c || !isRoom(c)) return say(t("This room is already closed.", "Этой комнаты уже нет."));
  const boss = owner(c), chief = boss === me || (BigInt(it.member.permissions || 0) & B.MSG) !== 0n;
  if (act === "take") return slow(async () => {
    if (await api.voice(boss) === c.id) return t("The owner is back.", "Хозяин уже вернулся.");
    if (await api.voice(me) !== c.id) return t("Join the room first, then press again.", "Сначала зайди в комнату, потом нажми ещё раз.");
    if ((await api.channels()).some(x => x.id !== c.id && isRoom(x) && owner(x) === me)) return t("You already own another room.", "У тебя уже есть другая комната.");
    await api.call("PUT", `/channels/${c.id}/permissions/${boss}`, { type: 1, allow: Number(IN | B.SEND), deny: 0 });
    await api.call("PUT", `/channels/${c.id}/permissions/${me}`, { type: 1, allow: Number(IN | B.SPEAK | B.SEND | B.OWNER | mark), deny: 0 });
    await api.call("DELETE", `/channels/${c.id}/messages/${it.message.id}`).catch(() => {});
    c.permission_overwrites = [...c.permission_overwrites.filter(o => o.id !== boss && o.id !== me), ow(boss, 1, IN | B.SEND), ow(me, 1, IN | B.SEND | B.SPEAK | B.OWNER | mark)];
    await rename(api, h, c, lang);
    return t("👑 The room is yours now.", "👑 Теперь комната твоя.");
  });
  if (!chief) return say(t("Only the room owner can do this.", "Это может только хозяин комнаты."));
  if (act === "edit") return roomForm(lang, c, vip);
  if (act === "add") return { type: 4, data: { flags: 64, content: t("Who do you want to let in?", "Кого пустить?"), components: [user(`room:in:${lang}`, t("Pick up to 10 people", "До 10 человек"), 10)] } };
  if (act === "kick") return { type: 4, data: { flags: 64, content: t("Who should leave? They won't be able to come back.", "Кого выгнать? Вернуться не получится, пока не пустишь снова."), components: [user(`room:out:${lang}`, t("Pick a person", "Выбери человека"))] } };
  if (act === "end") { later(wipe(api, h, c)); return say(t("Deleting the room.", "Удаляю комнату.")); }
  return slow(async () => {
    if (act === "save") {
      const name = nice(a.name);
      if (name.length < 2 || rude(name)) return t("Please pick another name.", "Выбери другое название.");
      c.name = `${(AIMS[a.aim] || AIMS.play)[0]} ${name}`; c.user_limit = size();
      const r = await api.call("PATCH", `/channels/${c.id}`, { name: c.name, user_limit: c.user_limit }, true);
      if (r.late) return t("Discord lets a room be renamed twice in 10 minutes. Try again a bit later.", "Discord разрешает менять название два раза за 10 минут. Попробуй чуть позже.");
      await rename(api, h, c, lang); return t("Saved.", "Сохранено.");
    }
    if (act === "lock" || act === "open") {
      await api.call("PUT", `/channels/${c.id}/permissions/${h.gid}`, { type: 0, allow: 0, deny: Number(act === "lock" ? B.CONNECT : 0n) });
      c.permission_overwrites = [...c.permission_overwrites.filter(o => o.id !== h.gid), ow(h.gid, 0, 0n, act === "lock" ? B.CONNECT : 0n)];
      await rename(api, h, c, lang); return act === "lock" ? t("🔒 Closed. Those inside stay.", "🔒 Вход закрыт. Кто внутри, те остаются.") : t("🔓 Open to everyone.", "🔓 Открыто для всех.");
    }
    const ids = act === "yes" || act === "no" ? [extra] : it.data.values || [], bots = it.data.resolved?.users || {};
    if (act === "in" || act === "yes") {
      for (const id of ids) if (id !== boss && !bots[id]?.bot) await api.call("PUT", `/channels/${c.id}/permissions/${id}`, { type: 1, allow: Number(IN | B.SEND), deny: 0 });
      if (act === "yes") await api.call("PATCH", `/channels/${c.id}/messages/${it.message.id}`, { content: t(`✅ <@${extra}>, come in!`, `✅ <@${extra}>, заходи!`), allowed_mentions: { users: [extra] }, components: [] });
      else await api.call("POST", `/channels/${c.id}/messages`, { content: "➕ " + ids.filter(i => !bots[i]?.bot).map(i => `<@${i}>`).join(" ") + t(", you can join this room.", ", можно заходить в эту комнату."), allowed_mentions: { users: ids } });
      return t("Done, they can join.", "Готово, можно заходить.");
    }
    if (act === "no" && ids.length) { await api.call("DELETE", `/channels/${c.id}/messages/${it.message.id}`); return t("Okay, not letting them in.", "Хорошо, не пускаем."); }
    if (act === "out") {
      const id = ids[0], staff = await api.staff(), who = it.data.resolved?.members?.[id];
      if (id === boss || id === h.me) return t("This person can't be kicked.", "Этого человека выгнать нельзя.");
      if (id === h.owner || who?.roles?.some(r => staff.includes(r))) return t("Staff can't be kicked from rooms.", "Команду сервера из комнат не выгоняют.");
      await api.call("PUT", `/channels/${c.id}/permissions/${id}`, { type: 1, allow: 0, deny: Number(B.CONNECT | B.SEND) });
      if (await api.voice(id) === c.id) await api.call("PATCH", `/guilds/${h.gid}/members/${id}`, { channel_id: null });
      return t(`<@${id}> is out and can't come back.`, `<@${id}> больше не зайдёт. Передумаешь, нажми «Пустить».`);
    }
    return t("This button is out of date.", "Эта кнопка устарела.");
  });
}

/** Раз в минуту: хозяин ушёл, предупреждаем, через 10 минут комната исчезает. */
export async function sweep(api, h, now = Date.now()) {
  let gone = 0;
  for (const c of (await api.channels()).filter(isRoom).slice(0, MAX)) try {
    if (now - born(c.id) < 2 * MIN) continue;
    const here = await api.voice(owner(c)) === c.id, last = (await api.ask(`/channels/${c.id}/messages?limit=30`)).filter(m => m.author.id === h.me), warn = last.find(m => m.content.startsWith("⏳"));
    if (here) { if (warn) await api.call("DELETE", `/channels/${c.id}/messages/${warn.id}`); continue; }
    if (warn) { if (now > Number(/<t:(\d+):R>/.exec(warn.content)?.[1]) * 1000) { await wipe(api, h, c); gone++; } continue; }
    const ru = last.some(m => m.content.startsWith("👑 Хозяин")), lang = ru ? "ru" : "en", at = Math.floor((now + patience(c) * MIN) / 1000);
    await api.call("POST", `/channels/${c.id}/messages`, { allowed_mentions: only, content: L(lang, `⏳ The owner isn't here. The room disappears <t:${at}:R>.`, `⏳ Хозяина нет. Комната исчезнет <t:${at}:R>.`),
      components: [{ type: 1, components: [key(`room:take:${lang}`, L(lang, "Make it mine", "Забрать себе"), "👑", 1)] }] });
  } catch { /* комнату могли удалить в эту минуту */ }
  return gone;
}
