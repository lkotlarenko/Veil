/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A small version of the server side of Cards: writing, learning, browsing and statistics.
// Packages, pictures, gaps and own options need the desktop app.

import { VeilError } from '../kit/api.js';
import { LANGUAGE, t } from '../kit/i18n.js';
import { dayOf, daysText, plan, startOf, waits } from './schedule.js';
import { keep, notHere } from './store.js';

/**
 * @typedef {string | [string, Record<string, any>, any[]]} Node
 * @typedef {{ id: number, kind: number, fields: string[], tags: string[] }} Note
 * @typedef {import('./schedule.js').Plan & { id: number, note: number, deck: number, number: number, revision: number, flag: number, suspended: boolean, buried: number }} Card
 * @typedef {{ card: number, deck: number, at: number, rating: number, state: number, days: number, took: number, before: Card, buried: number[] }} Review
 */

const KINDS = [{ id: 1, name: t('Basic') }, { id: 2, name: t('Basic and reversed') }, { id: 4, name: t('Type the answer') }].map(kind => ({ ...kind, gaps: false, fields: [t('Front'), t('Back')], own: true }));
const STATES = ['new', 'learning', 'review', 'learning'];
const FRESH = { state: 0, due: 0, step: 0, days: 0, memory: null, last: null, reps: 0, lapses: 0, suspended: false, buried: 0 };
const NEW_A_DAY = 20;
const REVIEWS_A_DAY = 200;
const AHEAD = 1200;
const UNDO_STEPS = 200;
const PAGE = 50;
/** @type {[string, string[], number, [string, string][]][]} */
const SAMPLES = [
  [t('Capitals'), ['geographyt('], 2, [[')Portugalt(', ')Lisbont('], [')Norwayt(', ')Oslot('], [')Japant(', ')Tokyot('], [')Canadat(', ')Ottawat('], [')Kenyat(', ')Nairobit('], [')Australiat(', ')Canberrat(']]],
  [')Small factst(', [')sciencet('], 1, [[')How many bones does an adult have?t(', ')206t('], [')Which planet is closest to the **sun**?t(', ')Mercuryt('], [')What do bees make from nectar?t(', ')Honeyt('], [')How long does light take from the sun to the earth?t(', ')About *8 minutes*t(']]],
  [')Spellingt(', [], 4, [[')A place with many books that you can borrowt(', ')libraryt('], [')The day after Tuesdayt(', ')Wednesday']]],
];
const seconds = () => Date.now() / 1000;
const gone = () => new VeilError(t('This card no longer exists.'), 'gone');

const kept = keep('cards', () => {
  const start = { next: 1, decks: /** @type {{ id: number, name: string, pinned?: boolean }[]} */ ([]), notes: /** @type {Note[]} */ ([]), cards: /** @type {Card[]} */ ([]), reviews: /** @type {Review[]} */ ([]) };
  for (const [name, tags, kind, pairs] of SAMPLES) {
    const deck = start.next++;
    start.decks.push({ id: deck, name });
    for (const fields of pairs) insert(start, deck, kind, fields, tags);
  }
  return start;
});

/** @param {{ next: number, notes: Note[], cards: Card[] }} all @param {number} deck @param {number} kind @param {string[]} fields @param {string[]} tags */
function insert(all, deck, kind, fields, tags) {
  const note = all.next++;
  all.notes.push({ id: note, kind, fields, tags });
  const count = kind === 2 && fields[1].trim() ? 2 : 1;
  for (let number = 1; number <= count; number += 1) all.cards.push({ ...FRESH, id: all.next++, note, deck, number, revision: 0, flag: 0 });
  return { id: note, cards: count };
}

/** Bold, italic and lines. Everything else stays a text. @param {string} text @returns {Node[]} */
function written(text) {
  const lines = text.trim().split('\n').map(line => line.split(/(\*\*[^*]+\*\*|\*[^*]+\*)/).filter(Boolean).map(part => {
    if (/^\*\*.+\*\*$/.test(part)) return /** @type {Node} */ (['b', {}, [part.slice(2, -2)]]);
    return /^\*.+\*$/.test(part) ? /** @type {Node} */ (['i', {}, [part.slice(1, -1)]]) : part;
  }));
  return text.trim() ? [['div', {}, lines.flatMap((line, index) => (index ? [['br', {}, []], ...line] : line))]] : [];
}

/** @param {number} kind @param {string[]} fields @param {number} number */
function sides(kind, fields, number) {
  const [front, back] = (number === 2 ? [...fields].reverse() : fields).map(written);
  /** @type {Node} */
  const typed = ['span', { look: 'typed' }, []];
  /** @type {Node} */
  const line = ['hr', {}, []];
  return kind === 4 ? { front: [...front, typed], back: [...front, line, typed], typed: true } : { front, back: [...front, line, ...back], typed: false };
}

function open() {
  const all = kept.read();
  const now = seconds();
  const note = (/** @type {number} */ id) => { const found = all.notes.find(item => item.id === id); if (!found) throw gone(); return found; };
  const card = (/** @type {number} */ id) => { const found = all.cards.find(item => item.id === id); if (!found) throw gone(); return found; };
  const deck = (/** @type {number} */ id) => { const found = all.decks.find(item => item.id === id); if (!found) throw new VeilError(t('This deck no longer exists.'), 'gone'); return found; };
  const show = (/** @type {Card} */ item) => { const { kind, fields } = note(item.note); return sides(kind, fields, item.number); };
  const today = all.reviews.filter(item => dayOf(item.at) === dayOf(now));
  const free = (/** @type {number} */ id) => all.cards.filter(item => item.deck === id && !item.suspended && item.buried <= now);
  const learning = (/** @type {Card} */ item, ahead = 0) => item.state % 2 === 1 && item.due <= now + ahead;
  const counts = (/** @type {number} */ id) => {
    const done = (/** @type {number} */ state) => today.filter(item => item.deck === id && item.state === state).length;
    const cards = free(id);
    return {
      new: Math.min(cards.filter(item => item.state === 0).length, Math.max(0, NEW_A_DAY - done(0))), learning: cards.filter(item => learning(item, AHEAD)).length,
      review: Math.min(cards.filter(item => item.state === 2 && item.due <= now).length, Math.max(0, REVIEWS_A_DAY - done(2))),
    };
  };
  return { all, now, note, card, deck, show, today, free, learning, counts };
}

/** @param {ReturnType<typeof open>} desk @param {number} id @param {number} wanted */
function next({ all, now, card, deck, show, free, learning, counts }, id, wanted) {
  const { name } = deck(id);
  const left = counts(id);
  const cards = free(id).sort((a, b) => a.due - b.due || a.id - b.id);
  const found = wanted ? card(wanted) : cards.find(item => learning(item)) || (left.review ? cards.find(item => item.state === 2 && item.due <= now) : undefined)
    || (left.new ? cards.find(item => item.state === 0) : undefined) || cards.find(item => learning(item, AHEAD));
  const base = { deck: { id, name }, counts: left, undo: all.reviews.length > 0 };
  if (!found) {
    const soon = cards.filter(item => item.state % 2 === 1).map(item => item.due).find(due => due < startOf(dayOf(now) + 1));
    return { ...base, card: null, later: { wait: soon ? Math.max(1, Math.round(soon - now)) : null, new: cards.filter(item => item.state === 0).length, review: cards.filter(item => item.state === 2 && item.due <= now).length, cards: cards.length } };
  }
  return { ...base, card: { id: found.id, note: found.note, revision: found.revision, flag: found.flag, state: STATES[found.state], waits: waits(found, now), sound: true, ...show(found) } };
}

/** @param {ReturnType<typeof open>} desk @param {{ id: number, revision: number, rating: number, took: number }} given */
function take({ all, now, card }, { id, revision, rating, took }) {
  const found = card(id);
  if (found.revision !== revision) throw new VeilError(t('This card was already answered.'), 'changed');
  const until = startOf(dayOf(now) + 1);
  // The other direction of the same card would be too easy now.
  const others = all.cards.filter(item => item.note === found.note && item.id !== id && item.state % 2 === 0 && item.buried < until && !item.suspended);
  others.forEach(item => { item.buried = until; });
  all.reviews.push({ card: id, deck: found.deck, at: now, rating, state: found.state, days: found.days, took: Math.min(took, 60000), before: { ...found }, buried: others.map(item => item.id) });
  all.reviews.splice(0, all.reviews.length - UNDO_STEPS * 10);
  Object.assign(found, plan(found, rating, now), { revision: revision + 1, buried: 0 });
  return { leech: false, stopped: false };
}

/** @param {ReturnType<typeof open>} desk */
function undo({ all, card }) {
  const last = all.reviews.pop();
  if (!last) throw new VeilError(t('There is no answer to undo.'), '');
  const found = card(last.card);
  Object.assign(found, last.before, { revision: found.revision + 1 });
  all.cards.forEach(item => { if (last.buried.includes(item.id)) item.buried = 0; });
  return { card: found.id, deck: found.deck };
}

/** @param {ReturnType<typeof open>} desk @param {Card} item */
function when({ now }, item) {
  if (item.suspended) return t('Paused');
  if (item.buried > now) return t('Tomorrow');
  if (item.state === 0) return t('New');
  if (item.due <= now) return t('Due now');
  if (item.state !== 2) return item.due < startOf(dayOf(now) + 1) ? t('Due today') : t('Due soon');
  return t`In ${daysText(Math.max(1, dayOf(item.due + 1) - dayOf(now)))}`;
}

/** @param {ReturnType<typeof open>} desk @param {Record<string, any>} query @returns {Card[]} */
function matching({ all, now, note }, query) {
  const words = String(query.search || '').toLowerCase().split(/\s+/).filter(Boolean);
  const state = (/** @type {Card} */ item) => (item.suspended ? 'suspended' : item.buried > now ? 'buried' : STATES[item.state]);
  const fits = (/** @type {Card} */ item) => {
    const { fields, tags } = note(item.note);
    const text = [...fields, ...tags].join(' ').toLowerCase();
    return (!Number(query.deck) || item.deck === Number(query.deck)) && (!query.tag || tags.includes(query.tag)) && words.every(word => text.includes(word))
      && (!query.state || state(item) === query.state || (query.state === 'due' && !item.suspended && item.state !== 0 && item.due <= now) || (query.state === 'flagged' && item.flag > 0));
  };
  /** @type {Record<string, (a: Card, b: Card) => number>} */
  const orders = { oldest: (a, b) => a.id - b.id, due: (a, b) => a.due - b.due || a.id - b.id, hard: (a, b) => b.lapses - a.lapses || a.id - b.id, text: (a, b) => note(a.note).fields[0].localeCompare(note(b.note).fields[0]) || a.id - b.id };
  return all.cards.filter(fits).sort(orders[query.order] || ((a, b) => b.note - a.note || a.number - b.number));
}

/** @param {ReturnType<typeof open>} desk @param {URLSearchParams} query */
function find(desk, query) {
  const found = matching(desk, Object.fromEntries(query));
  const start = Number(query.get('start')) || 0;
  return { total: found.length, items: found.slice(start, start + PAGE).map(item => {
    const { fields, tags, kind } = desk.note(item.note);
    return {
      id: item.id, note: item.note, title: fields[0].replaceAll('*', '').split('\n')[0], deck: desk.deck(item.deck).name, tags, flag: item.flag, when: when(desk, item),
      state: item.suspended ? 'suspended' : item.buried > desk.now ? 'buried' : STATES[item.state], number: kind === 2 ? item.number : 0, lapses: item.lapses,
    };
  }) };
}

/** @param {ReturnType<typeof open>} desk @param {Record<string, any>} data */
function change(desk, data) {
  const { all, now, note } = desk;
  const chosen = data.all ? matching(desk, data.query) : all.cards.filter(item => data.ids.includes(item.id));
  const notes = [...new Set(chosen.map(item => item.note))];
  const words = String(data.tags || '').split(/\s+/).filter(Boolean);
  /** @type {Record<string, () => void>} */
  const actions = {
    delete: () => { all.notes = all.notes.filter(item => !notes.includes(item.id)); all.cards = all.cards.filter(item => !notes.includes(item.note)); all.reviews = []; },
    tag: () => notes.map(note).forEach(item => { item.tags = [...new Set([...item.tags, ...words])]; }),
    untag: () => notes.map(note).forEach(item => { item.tags = item.tags.filter(tag => !words.includes(tag)); }),
    move: () => chosen.forEach(item => { item.deck = desk.deck(data.deck).id; }),
    flag: () => chosen.forEach(item => { item.flag = data.flag; }),
    bury: () => chosen.forEach(item => { item.buried = startOf(dayOf(now) + 1); }),
    suspend: () => chosen.forEach(item => { item.suspended = true; item.revision += 1; }),
    resume: () => chosen.forEach(item => { Object.assign(item, { suspended: false, buried: 0, revision: item.revision + 1 }); }),
    reset: () => chosen.forEach(item => { Object.assign(item, FRESH, { revision: item.revision + 1 }); }),
  };
  actions[data.action]();
  return { count: data.action === 'delete' ? notes.length : chosen.length };
}

/** @param {ReturnType<typeof open>} desk @param {number} id */
function stats({ all, now, deck, today }, id) {
  if (id) deck(id);
  const reviews = all.reviews.filter(item => !id || item.deck === id);
  const cards = all.cards.filter(item => !id || item.deck === id);
  const day = dayOf(now);
  /** @type {Map<number, number>} */
  const days = new Map();
  for (const item of reviews) days.set(dayOf(item.at), (days.get(dayOf(item.at)) || 0) + 1);
  const iso = (/** @type {number} */ value) => new Date(value * 864e5).toISOString().slice(0, 10);
  const first = day - 364 - (new Date((day - 364) * 864e5).getUTCDay() + 6) % 7;
  let streak = 0;
  for (let at = days.has(day) ? day : day - 1; days.has(at); at -= 1) streak += 1;
  let longest = 0;
  for (const at of days.keys()) { let run = 0; while (days.has(at + run)) run += 1; longest = Math.max(longest, run); }
  const share = (/** @type {Review[]} */ list) => (list.length ? Math.round(1000 * list.filter(item => item.rating > 1).length / list.length) / 10 : null);
  const month = reviews.filter(item => item.state === 2 && dayOf(item.at) > day - 30);
  const forecast = Array(30).fill(0);
  for (const item of cards) { const at = Math.max(0, dayOf(item.due + 1) - day); if (item.state && !item.suspended && at < 30) forecast[at] += 1; }
  const time = (/** @type {Review[]} */ list) => Math.floor(list.reduce((sum, item) => sum + item.took, 0) / 1000);
  const own = today.filter(item => !id || item.deck === id);
  const count = (/** @type {(item: Card) => boolean} */ fits) => cards.filter(fits).length;
  return {
    today: iso(day), first: iso(first), days: Array.from({ length: day - first + 1 }, (_, index) => days.get(first + index) || 0), streak, longest,
    answers: reviews.length, seconds: time(reviews), today_answers: own.length, today_seconds: time(own),
    retention: { all: share(month), young: share(month.filter(item => item.days < 21)), mature: share(month.filter(item => item.days >= 21)), reviews: month.length }, forecast,
    cards: { total: cards.length, new: count(item => item.state === 0), learning: count(item => item.state % 2 === 1), young: count(item => item.state === 2 && item.days < 21), mature: count(item => item.state === 2 && item.days >= 21), suspended: count(item => item.suspended) },
  };
}

/** @param {string} typed @param {string} wanted */
function compare(typed, wanted) {
  const [mine, right] = [typed, wanted].map(text => text.trim().replace(/\s+/g, ' ').normalize('NFC'));
  let start = 0;
  while (start < Math.min(mine.length, right.length) && mine[start] === right[start]) start += 1;
  let end = 0;
  while (end < Math.min(mine.length, right.length) - start && mine.at(-1 - end) === right.at(-1 - end)) end += 1;
  const parts = (/** @type {string} */ text, /** @type {string} */ name) => [['same', text.slice(0, start)], [name, text.slice(start, text.length - end)], ['same', text.slice(text.length - end)]].filter(([, part]) => part);
  return { right: mine === right, typed: parts(mine, 'wrong'), wanted: parts(right, 'missing') };
}

/** @param {any} fields */
function checked(fields) {
  if (!fields[0].trim()) throw new VeilError(t('Write something in “Front” first.'), '');
  return fields;
}

/** @param {{ name: string }[]} decks @param {string} name */
function deckName(decks, name) {
  const text = name.trim().slice(0, 100);
  if (!text) throw new VeilError(t('Give the deck a name.'), '');
  if (decks.some(item => item.name.toLowerCase() === text.toLowerCase())) throw new VeilError(t('There is already a deck with this name.'), '');
  return text;
}

/** @type {Record<string, (desk: ReturnType<typeof open>, id: number, data: any, query: URLSearchParams) => any>} */
const ANSWERS = {
  overview: ({ all, today, counts }) => ({
    decks: [...all.decks].sort((a, b) => Number(!!b.pinned) - Number(!!a.pinned) || a.name.localeCompare(b.name)).map(({ id, name, pinned }) => {
      const last = Math.max(0, ...all.reviews.filter(item => item.deck === id).map(item => item.at));
      return { id, name, short: name, depth: 0, inside: 0, pinned: !!pinned, cards: all.cards.filter(item => item.deck === id).length, studied: last ? dayOf(seconds()) - dayOf(last) : null, ...counts(id) };
    }),
    today: { answers: today.length, seconds: Math.floor(today.reduce((sum, item) => sum + item.took, 0) / 1000) },
  }),
  next: (desk, id, _, query) => next(desk, id, Number(query.get('card'))),
  answer: (desk, _, data) => take(desk, data),
  undo,
  check: ({ card, note }, _, { id, typed }) => compare(typed, note(card(id).note).fields[1]),
  deck: ({ all }, _, { name }) => { const id = all.next++; all.decks.push({ id, name: deckName(all.decks, name) }); return { id }; },
  pin: ({ deck }, _, { id, pinned }) => { deck(id).pinned = pinned === true; return {}; },
  'deck-tags': ({ all, note }) => ({ tags: Object.fromEntries(all.decks.map(({ id }) => [id, [...new Set(all.cards.filter(item => item.deck === id).flatMap(item => note(item.note).tags))]])) }),
  rename: ({ all, deck }, _, { id, name }) => { deck(id).name = deckName(all.decks.filter(item => item.id !== id), name); return {}; },
  delete: ({ all }, _, { id }) => {
    const cards = all.cards.filter(item => item.deck === id);
    all.decks = all.decks.filter(item => item.id !== id);
    all.cards = all.cards.filter(item => item.deck !== id);
    all.notes = all.notes.filter(item => all.cards.some(card => card.note === item.id));
    all.reviews = all.reviews.filter(item => item.deck !== id);
    return { cards: cards.length };
  },
  kinds: ({ all }) => ({ kinds: KINDS, tags: [...new Set(all.notes.flatMap(item => item.tags))].sort() }),
  preview: (_, __, { kind, fields }) => ({ cards: (fields[0].trim() ? (kind === 2 && fields[1].trim() ? [1, 2] : [1]) : []).map(number => sides(kind, fields, number)) }),
  add: ({ all, deck }, _, { kind, deck: id, fields, tags }) => insert(all, deck(id).id, kind, checked(fields), [...tags]),
  note: ({ all, note }, id) => {
    const { kind, fields, tags } = note(id);
    const cards = all.cards.filter(item => item.note === id);
    return { id, model: KINDS.find(item => item.id === kind), tags, fields, deck: cards[0]?.deck || 0, cards: cards.length };
  },
  change: ({ note }, _, { id, fields, tags }) => { Object.assign(note(id), { fields: checked(fields), tags: [...tags] }); return {}; },
  find: (desk, _, __, query) => find(desk, query),
  card: ({ card, show }, id) => show(card(id)),
  chosen: (desk, _, data) => change(desk, data),
  stats: (desk, _, __, query) => stats(desk, Number(query.get('deck'))),
};

/** @typedef {{ id: string, name: string, text: string, icon: string, cards: [string, string][] }} Ready */
/** The small decks that come with Veil. @type {Promise<Ready[]> | undefined} */
let starters;

/** @param {string} [wanted] the one to add */
async function ready(wanted) {
  /** @type {Ready[]} */
  const list = await (starters ??= fetch(`demo/starters.${LANGUAGE}.json`).then(reply => reply.json()));
  const { all } = open();
  if (!wanted) return { items: list.map(({ cards: { length }, ...one }) => ({ ...one, cards: length, here: all.decks.some(item => item.name === one.name) })) };
  const found = list.find(item => item.id === wanted);
  if (!found) throw gone();
  const deck = all.next++;
  all.decks.push({ id: deck, name: found.name });
  for (const pair of found.cards) insert(all, deck, 1, pair, []);
  kept.write(all);
  return { name: found.name, cards: found.cards.length };
}

/** @type {import('./api.js').Tool} */
export function cards(path, query, data) {
  const [name, id] = path.split('/');
  if (name === 'starters' || name === 'starter') return ready(data?.id);
  if (!Object.hasOwn(ANSWERS, name)) throw notHere();
  const desk = open();
  const reply = ANSWERS[name](desk, Number(id), data, query);
  if (data) kept.write(desk.all);
  return reply;
}
