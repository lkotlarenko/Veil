/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Books of the demo: reading, marks and the answers for the pages, like addons/books. tests/test_ui_site_books.py compares both.

import { LANGUAGE, LOCALE, number, t } from '../kit/i18n.js';
import { cards } from './cards.js';
import { rounded } from './numbers.js';
import { bookIds, change, choose, describe, fileOf, goal, going, groups, itemOf, judge, namesOf, open, ownText, put, saveShelf, seconds, shelfOf, shelves, show, statistics, statuses, streak, walk } from './shelves.js';
import { next, one, plain, problem, today } from './typed.js';

/** @typedef {import('./shelves.js').State} State */
/** @typedef {import('./shelves.js').Text} Text */
/** @typedef {import('./shelves.js').Mark} Mark */

const COLOURS = ['yellow', 'green', 'blue', 'pink', 'purple'];
const [MAX_MARKS, MAX_QUOTE, MAX_NOTE, MAX_GOAL, MAX_HITS, AROUND] = [500, 4000, 4000, 1000, 200, 60]; // The browser gives a website little room.
const noPlace = () => problem(t('This place in the book does not exist.'));
const keepers = () => [{ id: 'cards', name: t('Cards') }];

// --- Reading ---

/** Remember where somebody is. @param {Text[]} all @param {State} state @param {any} data */
function note(all, state, data) {
  const item = itemOf(state, data.id);
  const { section = 0, letter = 0 } = data;
  const sizes = all[item.id - 1].sections.map(([size]) => size);
  if (!Number.isInteger(section) || !Number.isInteger(letter) || section < 0 || section >= sizes.length || letter < 0 || letter >= 1e8) throw noPlace();
  const percent = Math.min(100, 100 * (sizes.slice(0, section).reduce((sum, size) => sum + size, 0) + Math.min(letter, sizes[section])) / all[item.id - 1].letters);
  const spent = Math.min(Math.max(0, data.seconds || 0), 900);
  const starts = ['', 'want', 'hold'].includes(item.status) && (spent > 0 || percent > 0);
  if (spent) {
    const pages = Math.min(Math.max(0, percent - item.percent) / 100 * all[item.id - 1].letters / 1800, spent / 10);
    const day = state.days.find(one => one.day === today() && one.book === item.id);
    if (day) { day.seconds += spent; day.pages += pages; } else state.days.push({ day: today(), book: item.id, seconds: spent, pages });
  }
  Object.assign(item, { section, letter, percent: rounded(percent, 2), seconds: item.seconds + spent, opened: seconds(), status: starts ? 'reading' : item.status, started: item.started || (starts ? today() : '') });
  return { percent: item.percent, status: item.status };
}

/** Look for words in one book. @param {Text} text @param {string} wanted */
function find(text, wanted) {
  const words = wanted.slice(0, 100).split(/\s+/).filter(Boolean).join(' ');
  if (words.length < 2) throw problem(t('Write at least two letters.'));
  const found = [];
  for (const [section, [, blocks]] of text.sections.entries()) {
    let begin = 0;
    for (const block of walk(blocks)) {
      const own = ownText(block);
      const small = own.toLowerCase().length === own.length ? own.toLowerCase() : own;
      for (let at = small.indexOf(words.toLowerCase()); at >= 0 && found.length < MAX_HITS; at = small.indexOf(words.toLowerCase(), at + words.length)) {
        const end = at + words.length;
        found.push({ section, start: begin + at, finish: begin + end, before: own.slice(Math.max(0, at - AROUND), at), text: own.slice(at, end), after: own.slice(end, end + AROUND) });
      }
      begin += own.length;
    }
  }
  return { found, more: found.length >= MAX_HITS };
}

// --- Marks ---

/** @param {any} value @param {number} most */
const written = (value, most) => (typeof value === 'string' ? value.trim().slice(0, most) : '');
/** @param {any} value */
const place = value => { if (!Number.isInteger(value) || value < 0 || value >= 1e8) throw noPlace(); return value; };
/** @param {State} state @param {unknown} id */
const markOf = (state, id) => one(state.marks, id, () => problem(t('This mark is no longer available.'), 'missing'));
/** @param {State} state @param {number} book */
const marksOf = (state, book) => state.marks.filter(mark => mark.book === book).sort((a, b) => a.section - b.section || a.start - b.start || a.id - b.id);

/** @param {State} state @param {any} data */
function saveMark(state, data) {
  const colour = COLOURS.includes(data.colour) ? data.colour : COLOURS[0];
  if ((data.id ?? null) !== null) { const mark = markOf(state, data.id); return Object.assign(mark, { note: written(data.note, MAX_NOTE), colour: mark.kind === 'highlight' ? colour : '' }); }
  const book = itemOf(state, data.book);
  const kind = data.kind === 'highlight' ? 'highlight' : 'bookmark';
  const [section, start] = [place(data.section), place(data.start)];
  const finish = kind === 'highlight' ? place(data.finish) : start;
  if (kind === 'highlight' && !(finish > start && finish <= start + MAX_QUOTE * 4)) throw problem(t('Choose a shorter passage.'));
  const same = kind === 'bookmark' && state.marks.find(mark => mark.book === book.id && mark.kind === kind && mark.section === section && mark.start === start);
  if (same) return same;
  if (state.marks.length >= MAX_MARKS) throw problem(t('There is room for {most} marks. Delete some first.', { most: number(MAX_MARKS) }));
  const mark = { id: next(state, 'marks'), book: book.id, kind, section, start, finish, quote: written(data.quote, MAX_QUOTE), note: written(data.note, MAX_NOTE), colour: kind === 'highlight' ? colour : '', created: seconds() };
  state.marks.push(mark);
  book.touched = seconds();
  return mark;
}

/** The marked passages of all books, the newest first. @param {Text[]} all @param {State} state @param {string} [search] */
function allMarks(all, state, search = '') {
  const wanted = plain(search).split(/\s+/).filter(Boolean).slice(0, 8);
  return state.marks.filter(mark => mark.kind === 'highlight').sort((a, b) => b.created - a.created || b.id - a.id)
    .map(mark => { const { title, author } = namesOf(all, itemOf(state, mark.book)); return { ...mark, title, author }; })
    .filter(mark => { const text = plain(`${mark.quote}\n${mark.note}\n${mark.title}\n${mark.author}`); return wanted.every(word => text.includes(word)); });
}

/** Signs that would mean something in Markdown stay what they are. @param {string} text */
const safe = text => text.replace(/[\\`*_[\]<>#]/g, sign => `\\${sign}`);

/** All passages of a book as Markdown. @param {Text[]} all @param {State} state @param {unknown} id */
function asNote(all, state, id) {
  const item = itemOf(state, id);
  const { title, author } = namesOf(all, item);
  const passages = marksOf(state, item.id).filter(mark => mark.kind === 'highlight');
  if (!passages.length) throw problem(t('There are no marked passages in this book yet.'));
  const lines = [`# ${safe(title)}`, ...(author ? [`*${safe(author)}*`] : [])];
  let chapter = '';
  for (const mark of passages) {
    const name = all[item.id - 1].contents.filter(([, , at]) => at <= mark.section).at(-1)?.[1] || '';
    if (name && name !== chapter) { lines.push(`## ${safe(name)}`); chapter = name; }
    lines.push(mark.quote.split('\n').filter(text => text.trim()).map(text => `> ${safe(text)}`).join('\n'), ...(mark.note ? [safe(mark.note)] : []));
  }
  const day = new Date(`${today()}T12:00`).toLocaleDateString(LOCALE, { year: 'numeric', month: 'long', day: 'numeric' });
  return { title, text: `${[...lines, t('From Books, {day}', { day })].join('\n\n')}\n` };
}

/** Give a passage to Cards. @param {Text[]} all @param {State} state @param {any} data */
async function makeCard(all, state, data) {
  const mark = markOf(state, data.id);
  const fields = [data.front, data.back].map(text => written(text, 5000));
  if (!fields.every(Boolean)) throw problem(t('Write something on both sides of the card.'));
  const count = { added: 0, changed: 0, same: 0, own: 0 };
  const none = new URLSearchParams();
  const known = state.given[mark.id] && await Promise.resolve().then(() => cards(`note/${state.given[mark.id]}`, none, undefined)).catch(() => null);
  if (known) {
    if (known.fields.join('\n') === fields.join('\n')) return { ...count, same: 1 };
    cards('change', none, { id: known.id, fields, tags: known.tags });
    return { ...count, changed: 1 };
  }
  const { title } = namesOf(all, itemOf(state, mark.book));
  const { decks } = await cards('overview', none, undefined);
  const deck = decks.find((/** @type {any} */ item) => item.name === title)?.id || cards('deck', none, { name: title }).id;
  state.given[mark.id] = cards('add', none, { kind: 1, deck, fields, tags: [] }).id;
  return { ...count, added: 1 };
}

// --- Answers ---

/** @type {Record<string, (all: Text[], state: State, query: URLSearchParams, id: string) => any>} */
const SHOWN = {
  library: (all, state) => ({ chosen: true, scan: null, books: all.length, size: all.reduce((sum, text) => sum + text.size, 0), going: going(all, state), newest: choose(all, state, { sort: 'newest' }).slice(0, 12), statuses: statuses(state), goal: goal(state), streak: streak(state),
    month: state.days.filter(day => day.day >= `${today().slice(0, 7)}-01`).reduce((sum, day) => sum + day.seconds, 0) }),
  books: (all, state, query) => {
    const [view, of, search, sort] = ['view', 'of', 'search', 'sort'].map(name => query.get(name) || undefined);
    const found = choose(all, state, { view, of, search, sort });
    const from = Number(query.get('from')) || 0;
    return { books: found.slice(from, from + Math.min(Math.max(Number(query.get('limit') ?? 100), 1), 200)), total: found.length, ...(view === 'shelf' && { name: shelfOf(state, of).name }), ...(view === 'place' && { name: t('Example books') }) };
  },
  authors: (all, state, query) => groups(all, state, 'author', query.get('search') || ''),
  series: (all, state, query) => groups(all, state, 'series', query.get('search') || ''),
  places: (all, _, query) => (query.get('inside') ? { items: [], name: t('Example books') } : { items: [{ id: '1', name: t('Example books'), books: all.length }], name: '' }),
  book: (all, state, _, id) => ({ book: show(all, state, id) }),
  shelves: (_, state) => ({ shelves: shelves(state).map(({ id, name, books }) => ({ id, name, books: books.length, covers: [] })) }),
  section: (all, state, query, id) => { const part = all[itemOf(state, id).id - 1].sections[Number(query.get('at') ?? -1)]; if (!part) throw problem(t('This part of the book does not exist.'), 'missing'); return { content: part[1] }; },
  find: (all, state, query, id) => find(all[itemOf(state, id).id - 1], query.get('words') || ''),
  marks: (all, state, query, id) => {
    if (id) return { marks: marksOf(state, itemOf(state, id).id) };
    const [found, from] = [allMarks(all, state, query.get('search') || ''), Number(query.get('from')) || 0];
    return { marks: found.slice(from, from + 100), total: found.length, keepers: keepers() };
  },
  note: (all, state, _, id) => asNote(all, state, id),
  statistics: (all, state, query) => statistics(all, state, query.get('span') || 'month'),
};

/** @type {Record<string, (all: Text[], state: State, data: any) => any>} */
const DONE = {
  'book/change': (all, state, data) => { change(state, data); return { book: show(all, state, data.id) }; },
  'book/judge': (all, state, data) => { judge(state, data); return { book: show(all, state, data.id) }; },
  'book/remove': (all, state, { books }) => { for (const id of bookIds(books)) throw problem(t('“{name}” is in one of your folders. Veil never deletes anything there.', { name: namesOf(all, itemOf(state, id)).title })); },
  'book/forget': (_, state, { id }) => { itemOf(state, id); throw problem(t('The file of this book is still there.')); },
  'shelf/save': (_, state, data) => ({ id: saveShelf(state, data) }),
  'shelf/put': (_, state, { id, books }) => ({ added: put(state, id, books) }),
  'shelf/take': (_, state, { id, books }) => { const away = bookIds(books); const shelf = state.shelves.find(item => item.id === id); if (shelf) shelf.books = shelf.books.filter(book => !away.includes(book)); return {}; },
  'shelf/delete': (_, state, { id }) => { const shelf = shelfOf(state, id); state.shelves = state.shelves.filter(item => item !== shelf); return {}; },
  open: (all, state, { id }) => {
    const item = itemOf(state, id);
    const { contents, sections } = all[item.id - 1];
    return { book: describe(all, item), text: true, contents, letters: sections.map(([size]) => size), sizes: [], at: { section: item.section, letter: item.letter }, marks: marksOf(state, item.id), language: LANGUAGE, keepers: keepers() };
  },
  place: note,
  'mark/save': (_, state, data) => ({ mark: saveMark(state, data) }),
  'mark/delete': (_, state, { id }) => { const mark = markOf(state, id); state.marks = state.marks.filter(item => item !== mark); return {}; },
  card: makeCard,
  goal: (_, state, { books }) => {
    if (!Number.isInteger(books) || books < 0 || books > MAX_GOAL) throw problem(t('Choose a number up to {most}.', { most: number(MAX_GOAL) }));
    if (books) state.goals[goal(state).year] = books; else delete state.goals[goal(state).year];
    return { goal: goal(state) };
  },
  forget: (_, state) => { state.days = []; for (const item of state.items) item.seconds = 0; return {}; },
};

/** @type {import('./api.js').Tool} */
export function books(path, query, data) {
  const [name, id = ''] = path.split('/');
  if (data ? !Object.hasOwn(DONE, path) : !Object.hasOwn(SHOWN, name)) return undefined; // Files need the program.
  return open().then(async ({ texts, kept }) => {
    const state = structuredClone(kept.read()); // What fails half-way changes nothing.
    if (!data) return SHOWN[name](texts, state, query, id);
    const answer = await DONE[path](texts, state, data);
    if (path !== 'open') kept.write(state);
    return answer;
  });
}

/** Files of this website take the place of those that the program would send. @param {string} path */
export const bookFile = path => { const [, id] = /^download\/(\d+)$/.exec(path) || []; return id ? fileOf(Number(id)) : ''; };

/** @param {(...texts: string[]) => boolean} fits */
export async function findBooks(fits) {
  const { texts, kept } = await open();
  const state = kept.read();
  return [...shelves(state).filter(shelf => fits(shelf.name)).map(shelf => ({ title: shelf.name, text: t('Shelf'), icon: 'library', path: `shelf/${shelf.id}` })),
    ...choose(texts, state, {}).filter(book => fits(book.title, book.author, book.series)).map(book => ({ title: book.title, text: book.author || t('Book'), icon: 'book-open-text', path: `book/${book.id}` })),
    ...allMarks(texts, state).filter(mark => fits(mark.quote, mark.note)).map(mark => ({ title: mark.quote.slice(0, 200), text: mark.title, icon: 'highlighter', path: `read/${mark.book}/mark/${mark.id}` }))];
}
