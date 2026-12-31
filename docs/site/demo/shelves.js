/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The library of the demo, like addons/books/library.py. Its books are texts of this website, see docs/site/demo/books.

import { addDays, addMonths } from '../kit/days.js';
import { LANGUAGE, number, t } from '../kit/i18n.js';
import { rounded } from './numbers.js';
import { keep } from './store.js';
import { line, next, one, plain, problem, today } from './typed.js';

/** A book as the program would prepare it. @typedef {{ file: string, title: string, author: string, letters: number, size: number, contents: [number, string, number, string][], sections: [number, any[]][] }} Text */
/** What somebody did with a book. @typedef {{ id: number, own: Record<string, any>, status: string, rating: number, review: string, started: string, opened: number, touched: number, section: number, letter: number, percent: number, seconds: number, done: string[] }} Item */
/** @typedef {{ id: number, book: number, kind: string, section: number, start: number, finish: number, quote: string, note: string, colour: string, created: number }} Mark */
/** @typedef {{ last: Record<string, number>, items: Item[], shelves: { id: number, name: string, books: number[] }[], marks: Mark[], days: { day: string, book: number, seconds: number, pages: number }[], goals: Record<string, number>, given: Record<string, number> }} State */
/** @typedef {ReturnType<typeof describe>} Book */

export const STATUSES = ['want', 'reading', 'finished', 'hold'];
const [MAX_SHELVES, MAX_ON_SHELF] = [200, 5000];
const order = new Intl.Collator('en', { numeric: true, sensitivity: 'base' }).compare;
export const seconds = () => Date.now() / 1000;

/** @type {Promise<Text[]> | null} */
let texts = null;
/** @type {ReturnType<typeof keep<State>> | null} */
let kept = null;
export async function open() {
  const all = await (texts ??= fetch(`demo/books.${LANGUAGE}.json`).then(reply => reply.json()));
  kept ??= keep('books', () => fresh(all));
  return { texts: all, kept };
}

/** Where the file of a book is on this website. @param {number} id */
export const fileOf = id => `demo/books/${LANGUAGE}/${['1-the-late-lighthouse', '2-small-fables', '3-reading-with-veil'][id - 1]}.md`;

/** Every block of a text, also those inside of others. @param {any[]} blocks @returns {any[]} */
export const walk = blocks => blocks.flatMap(block => [block, ...walk([...(block.b || []), ...(block.items || []).flatMap((/** @type {any} */ item) => item.b), ...(block.rows || []).flat().flatMap((/** @type {any} */ cell) => cell.b)])]);
/** @param {any} block @returns {string} */
export const ownText = block => (block.t === 'pre' ? block.x : (block.r || []).map((/** @type {any} */ run) => (typeof run === 'string' ? run : `${run.x || ''}${run.ruby || ''}`)).join(''));

/** Somebody has read the fables, is in the middle of the story and marked a passage. @param {Text[]} all @returns {State} */
function fresh(all) {
  const day = today();
  /** @type {State} */
  const state = { last: { shelves: 1, marks: 1 }, shelves: [{ id: 1, name: t('Short and sweet'), books: [2, 1] }], marks: [], days: [], goals: { [day.slice(0, 4)]: 12 }, given: {},
    items: all.map((_, index) => ({ id: index + 1, own: {}, status: '', rating: 0, review: '', started: '', opened: 0, touched: 0, section: 0, letter: 0, percent: 0, seconds: 0, done: [] })) };
  const [story, fables] = state.items;
  for (const [index, minutes] of [12, 0, 18, 9, 0, 25, 14, 7, 0, 16, 21].entries()) if (minutes) state.days.push({ day: addDays(day, -index), book: index < 5 ? 1 : 2, seconds: minutes * 60, pages: Math.round(minutes / 2) });
  const spent = (/** @type {number} */ book) => state.days.filter(one => one.book === book).reduce((sum, one) => sum + one.seconds, 0);
  Object.assign(story, { status: 'reading', started: addDays(day, -4), opened: seconds() - 3600, touched: seconds() - 3600, section: 1, percent: rounded(100 * all[0].sections[0][0] / all[0].letters, 2), seconds: spent(1) });
  Object.assign(fables, { status: 'finished', started: addDays(day, -11), opened: seconds() - 6 * 86400, touched: seconds() - 6 * 86400, section: 3, letter: all[1].sections[3][0], percent: 100, seconds: spent(2), rating: 5, done: [addDays(day, -5)] });
  let at = 0;
  let within = '';
  for (const block of walk(all[0].sections[0][1])) {
    if (within) { state.marks.push({ id: 1, book: 1, kind: 'highlight', section: 0, start: at, finish: at + ownText(block).length, quote: ownText(block), note: t('What a nice way to say good evening.'), colour: 'yellow', created: seconds() - 7200 }); break; }
    at += ownText(block).length;
    if (block.t === 'quote') within = 'quote';
  }
  return state;
}

// --- Books ---

/** @param {State} state @param {unknown} id */
export const itemOf = (state, id) => one(state.items, id, () => problem(t('This book is no longer available.'), 'missing'));

/** What somebody corrected comes before what the book says. @param {Text[]} all @param {Item} item */
export function namesOf(all, { id, own }) {
  const { title, author } = { ...all[id - 1], ...own };
  const series = own.series || '';
  return { title, author, series, place: series ? own.place || 0 : 0, year: own.year || 0 };
}

/** @param {Text[]} all @param {Item} item */
export function describe(all, item) {
  const { id, status, rating, percent, opened, done } = item;
  return { id, ...namesOf(all, item), cover: false, pages: 0, letters: all[id - 1].letters, kind: 'MD', text: true, status, rating, percent, seconds: item.seconds, opened, done: done.length > 0, broken: '', away: false, version: 1 };
}

/** @param {Text[]} all @param {State} state @param {unknown} id */
export function show(all, state, id) {
  const item = itemOf(state, id);
  /** @type {Record<string, number>} */
  const marks = {};
  for (const mark of state.marks) if (mark.book === item.id) marks[mark.kind] = (marks[mark.kind] || 0) + 1;
  return { ...describe(all, item), about: '', publisher: '', language: LANGUAGE, size: all[item.id - 1].size, review: item.review, started: item.started, finished: [...item.done].sort(), marks, changed: Object.keys(item.own).sort(), own: false, today: today(), place_name: t('Example books'),
    shelves: shelves(state).filter(shelf => shelf.books.includes(item.id)).map(({ id: shelf, name }) => ({ id: shelf, name })) };
}

/** Correct what is known about a book. An empty text brings back what the book says. @param {State} state @param {any} data */
export function change(state, data) {
  const item = itemOf(state, data.id);
  const own = { ...item.own };
  for (const key of ['title', 'author', 'series']) if (key in data) own[key] = line(data[key], 300);
  for (const [key, most] of /** @type {[string, number][]} */ ([['place', 100_000], ['year', 2999]])) if (key in data) own[key] = data[key] > 0 && data[key] <= most ? rounded(data[key], 2) : 0;
  item.own = Object.fromEntries(Object.entries(own).filter(([, value]) => value));
  item.touched = seconds();
}

/** @param {any} value */
function pastDay(value) {
  if (value === '') return '';
  const day = String(value).slice(0, 10);
  if (Number.isNaN(Date.parse(day)) || new Date(Date.parse(day)).toISOString().slice(0, 10) !== day) throw problem(t('Choose a day.'));
  if (day < '1900' || day > today()) throw problem(t('Choose a day that is not in the future.'));
  return day;
}

/** The reading status, the stars, the review and the days. @param {State} state @param {any} data */
export function judge(state, data) {
  const item = itemOf(state, data.id);
  item.touched = seconds();
  if ((data.status ?? null) !== null) {
    if (!['', ...STATUSES].includes(data.status)) throw problem(t('This is not possible.'));
    if (data.status === 'reading' && !item.started) item.started = today();
    if (data.status === 'finished' && item.status !== 'finished' && !item.done.includes(today())) item.done.push(today());
    item.status = data.status;
  }
  if (Number.isInteger(data.rating) && data.rating >= 0 && data.rating <= 5) item.rating = data.rating;
  if (typeof data.review === 'string') item.review = data.review.trim().slice(0, 5000);
  if ((data.started ?? null) !== null) item.started = pastDay(data.started);
  if ((data.finished ?? null) !== null) {
    if (!Array.isArray(data.finished) || data.finished.length > 100) throw problem(t('This is not possible.'));
    item.done = [...new Set(data.finished.map(pastDay))].filter(Boolean);
  }
}

// --- Finding ---

/** @type {Record<string, (a: Book, b: Book) => number>} */
const SORTS = {
  title: (a, b) => order(a.title, b.title),
  author: (a, b) => Number(!a.author) - Number(!b.author) || order(a.author, b.author) || order(a.series, b.series) || a.place - b.place || order(a.title, b.title),
  newest: (a, b) => b.id - a.id,
  opened: (a, b) => b.opened - a.opened || b.id - a.id,
  rating: (a, b) => b.rating - a.rating || order(a.title, b.title),
  year: (a, b) => Number(!a.year) - Number(!b.year) || b.year - a.year || order(a.title, b.title),
  series: (a, b) => a.place - b.place || order(a.title, b.title),
};

/** @param {Text[]} all @param {State} state @param {{ view?: string, of?: string, search?: string, sort?: string }} choice */
export function choose(all, state, { view = 'all', of = '', search = '', sort = 'title' }) {
  const wanted = plain(search).split(/\s+/).filter(Boolean).slice(0, 8);
  const shelf = view === 'shelf' ? state.shelves.find(one => one.id === Number(of))?.books || [] : [];
  const found = state.items.map(item => describe(all, item)).filter(book => wanted.every(word => plain(`${book.title}\n${book.author}\n${book.series}`).includes(word))
    && (view === 'author' ? book.author === of : view === 'series' ? book.series === of : view === 'status' ? book.status === (of === 'none' ? '' : of) : view === 'shelf' ? shelf.includes(book.id) : view !== 'place' || of === '1'));
  return found.sort(view === 'shelf' && sort === 'own' ? (a, b) => shelf.indexOf(a.id) - shelf.indexOf(b.id) : (a, b) => (SORTS[sort] || SORTS.title)(a, b) || a.id - b.id);
}

/** @param {Text[]} all @param {State} state */
export const going = (all, state) => state.items.filter(item => item.status === 'reading').sort((a, b) => b.opened - a.opened || b.touched - a.touched).map(item => describe(all, item)).slice(0, 12);

/** The authors or the series. @param {Text[]} all @param {State} state @param {'author' | 'series'} column @param {string} search */
export function groups(all, state, column, search) {
  const books = choose(all, state, { search }).filter(book => book[column]);
  const names = [...new Set(books.map(book => book[column]))].sort(order);
  const items = names.map(name => { const own = books.filter(book => book[column] === name); return { name, books: own.length, done: own.filter(book => book.done).length, author: own.map(book => book.author).sort().at(-1), covers: [] }; });
  return { items, total: items.length };
}

/** @param {State} state */
export function statuses(state) {
  /** @type {Record<string, number>} */
  const found = {};
  for (const { status } of state.items) if (status) found[status] = (found[status] || 0) + 1;
  return found;
}

// --- Shelves ---

/** @param {State} state */
export const shelves = state => [...state.shelves].sort((a, b) => order(a.name, b.name) || a.id - b.id);
/** @param {State} state @param {unknown} id */
export const shelfOf = (state, id) => one(state.shelves, id, () => problem(t('This shelf is no longer available.'), 'missing'));
/** @param {any} value @returns {number[]} */
export function bookIds(value) {
  if (!Array.isArray(value) || !value.length || value.length > MAX_ON_SHELF || !value.every(id => Number.isInteger(id) && id > 0)) throw problem(t('Choose up to {most} books.', { most: number(MAX_ON_SHELF) }));
  return [...new Set(value)];
}
/** Put books at the end of a shelf. @param {State} state @param {unknown} id @param {any} books */
export function put(state, id, books) {
  const shelf = shelfOf(state, id);
  const added = bookIds(books).filter(book => state.items.some(item => item.id === book) && !shelf.books.includes(book));
  shelf.books.push(...added);
  return added.length;
}
/** @param {State} state @param {any} data */
export function saveShelf(state, data) {
  const name = line(data.name, 120, t('Give the shelf a name.'));
  let shelf = data.id ? shelfOf(state, data.id) : null;
  if (!shelf) {
    if (state.shelves.length >= MAX_SHELVES) throw problem(t('You can have up to {most} shelves.', { most: number(MAX_SHELVES) }));
    state.shelves.push(shelf = { id: next(state, 'shelves'), name, books: [] });
  }
  shelf.name = name;
  if (data.books?.length) put(state, shelf.id, data.books);
  return shelf.id;
}

// --- The time somebody reads ---

/** @param {State} state */
export function streak(state) {
  const days = new Set(state.days.map(one => one.day));
  let day = days.has(today()) ? today() : addDays(today(), -1);
  let count = 0;
  for (; days.has(day); day = addDays(day, -1)) count += 1;
  return count;
}

/** @param {State} state */
export function goal(state) {
  const year = Number(today().slice(0, 4));
  return { year, goal: state.goals[year] || 0, done: state.items.flatMap(item => item.done).filter(day => day.startsWith(`${year}-`)).length };
}

/** @template T @param {T[]} list @param {(item: T) => string | number} key @param {(item: T) => number} value */
function sums(list, key, value) {
  /** @type {Map<string | number, number>} */
  const found = new Map();
  for (const item of list) found.set(key(item), (found.get(key(item)) || 0) + value(item));
  return found;
}

/** @param {Text[]} all @param {State} state @param {string} span */
export function statistics(all, state, span) {
  const days = { week: 7, month: 30, year: 365, all: 0 }[span] ?? 30;
  const since = days ? addDays(today(), 1 - days) : '';
  const read = state.days.filter(one => one.day >= since);
  const finished = state.items.flatMap(item => item.done).filter(day => day >= since);
  const byDay = sums(read, one => one.day, one => one.seconds);
  const byMonth = sums(read, one => one.day.slice(0, 7), one => one.seconds);
  const ended = sums(finished, day => day.slice(0, 7), () => 1);
  const short = days > 0 && days <= 31;
  const month = `${today().slice(0, 7)}-01`;
  const first = days ? '' : [...read.map(one => one.day), ...finished, today()].sort()[0].slice(0, 7);
  const names = short ? Array.from({ length: days }, (_, index) => addDays(since, index)) : Array.from({ length: days ? 12 : 36 }, (_, index) => addMonths(month, -index).slice(0, 7)).filter(name => name >= first).reverse();
  const top = [...sums(read, one => one.book, one => one.seconds)].sort((a, b) => b[1] - a[1]).slice(0, 10);
  const authors = [...sums(read, one => namesOf(all, itemOf(state, one.book)).author, one => one.seconds)].filter(([name]) => name).sort((a, b) => b[1] - a[1]).slice(0, 10);
  return { seconds: read.reduce((sum, one) => sum + one.seconds, 0), days: byDay.size, streak: streak(state), finished: finished.length, goal: goal(state), library: { books: all.length, size: all.reduce((sum, text) => sum + text.size, 0) },
    columns: names.map(name => ({ name, seconds: (short ? byDay : byMonth).get(name) || 0 })), months: short ? [] : names.map(name => ({ name, books: ended.get(name) || 0 })),
    books: top.map(([book, time]) => ({ ...describe(all, itemOf(state, book)), seconds: time })), authors: authors.map(([name, time]) => ({ name, seconds: time })) };
}
