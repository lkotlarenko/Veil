/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What several pages of Books need: covers, books in a list, and what can be done with them.

import { LOCALE, many, number, t } from '../../kit/i18n.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ id: number, title: string, author: string, series: string, place: number, year: number, cover: boolean, pages: number, letters: number, kind: string, text: boolean, status: string, rating: number,
 *   percent: number, seconds: number, opened: number, done: boolean, broken: string, away: boolean, version: number }} Book
 * @typedef {Book & { about: string, publisher: string, language: string, size: number, review: string, started: string, finished: string[], shelves: { id: number, name: string }[], marks: Record<string, number>, changed: string[], own: boolean, place_name: string, today: string }} FullBook
 * @typedef {{ id: number, book: number, kind: string, section: number, start: number, finish: number, quote: string, note: string, colour: string, created: number, title?: string, author?: string }} Mark
 * @typedef {{ id: string, name: string }} Keeper
 * ``load`` gets the rest of the address. ``changed`` is called when something changed on the server.
 * @typedef {{ element: HTMLElement, load: (rest: string[]) => Promise<void> | void, changed?: () => void }} View
 */

/** @type {[string, string, string][]} */
export const STATUSES = [['want', t('Want to read'), 'bookmark'], ['reading', t('Reading'), 'book-open-text'], ['finished', t('Finished'), 'circle-check'], ['hold', t('On hold'), 'pause']];
/** @param {string} status */
export const statusName = status => STATUSES.find(([name]) => name === status)?.[1] || t('No status');
/** @type {[string, string][]} */
export const COLOURS = [['yellow', t('Yellow')], ['green', t('Green')], ['blue', t('Blue')], ['pink', t('Pink')], ['purple', t('Purple')]];

/** How long somebody read, in words. @param {number} seconds */
export function lasting(seconds) {
  const minutes = Math.max(seconds > 0 ? 1 : 0, Math.round(seconds / 60));
  return minutes < 60 ? t`${number(minutes)} min` : t`${number(Math.floor(minutes / 60))} h ${minutes % 60} min`;
}

/** @param {number} count */
export const bookCount = count => many(count, '{n} book', '{n} books');
/** @param {number} percent */
export const percentText = percent => `${number(Math.floor(percent))} %`;
/** @param {string} day such as 2026-12-25 */
export function dayText(day) {
  const [year, month, date] = day.split('-').map(Number);
  return new Date(year, month - 1, date).toLocaleDateString(LOCALE, { day: 'numeric', month: 'long', year: 'numeric' });
}
/** @param {Book} book */
export const seriesText = book => (book.series ? (book.place ? t`${book.series}, book ${number(book.place)}` : book.series) : '');

/** @param {Host} host @param {{ id: number, version: number }} book @param {boolean} [large] */
export const coverUrl = (host, { id, version }, large = false) => host.url(`cover/${id}`, { ...(large ? { size: 'large' } : {}), v: String(version) });

/** The cover of a book. Books without one get a simple one with their name. @param {Host} host @param {Book} book @param {boolean} [large] */
export function coverOf(host, book, large = false) {
  const { h, icon } = host;
  const plain = () => h('span', { class: 'bk-plain', 'aria-hidden': 'true' }, icon('book-open-text'), h('span', { class: 'bk-plain-title' }, book.title), book.author && h('span', { class: 'bk-plain-author' }, book.author));
  const box = h('span', { class: 'bk-cover' }, book.cover && !book.away ? h('img', { src: coverUrl(host, book, large), alt: '', loading: 'lazy', decoding: 'async', draggable: false, on: { error: (/** @type {Event} */ event) => /** @type {Element} */ (event.target).replaceWith(plain()) } }) : plain());
  if (book.status === 'finished' || book.done) box.append(h('span', { class: 'bk-badge' }, icon('check')));
  return box;
}

/** @param {Host} host @param {{ percent: number, title: string }} book */
export const progressOf = ({ h }, book) => h('progress', { class: 'progress', max: 100, value: book.percent, 'aria-label': t`Read: ${percentText(book.percent)}` });

/** A line that says how far somebody is. @param {Book} book */
export const standing = book => (book.away ? t('Not connected at the moment') : book.broken ? t('Cannot be opened') : book.status === 'reading' ? percentText(book.percent) : book.status ? statusName(book.status) : book.kind);

/** A book with its cover. @param {Host} host @param {Book} book */
export function bookTile(host, book) {
  const { h } = host;
  return h('button', { type: 'button', class: 'bk-tile', data: { item: `book/${book.id}` }, on: { click: () => host.go(`book/${book.id}`) } }, coverOf(host, book),
    h('span', { class: 'bk-tile-text' }, h('span', { class: 'bk-tile-title' }, book.title), book.author && h('span', { class: 'soft small bk-tile-author' }, book.author), h('span', { class: `small ${book.broken || book.away ? 'problem' : 'soft'}` }, standing(book))));
}

/** A book as a line, for the list. @param {Host} host @param {Book} book @param {HTMLElement} [more] */
export function bookRow(host, book, more) {
  const { h } = host;
  return h('li', { class: 'bk-row' }, h('button', { type: 'button', class: 'bk-row-open', data: { item: `book/${book.id}` }, on: { click: () => host.go(`book/${book.id}`) } }, coverOf(host, book),
    h('span', { class: 'bk-tile-text grow' }, h('span', { class: 'bk-row-title' }, book.title), h('span', { class: 'soft small' }, [book.author, seriesText(book), book.year || ''].filter(Boolean).join(' · ')), h('span', { class: `small ${book.broken || book.away ? 'problem' : 'soft'}` }, [standing(book), book.rating ? t`${book.rating} of 5 stars` : ''].filter(Boolean).join(' · ')))), more);
}

/** Up to three covers behind each other, for a series or a shelf. @param {Host} host @param {{ id: number, version: number }[]} covers @param {string} sign */
export function stackOf(host, covers, sign) {
  const { h, icon } = host;
  return h('span', { class: 'bk-stack' }, covers.length ? covers.slice(0, 3).reverse().map(cover => h('img', { src: coverUrl(host, cover), alt: '', loading: 'lazy', decoding: 'async', draggable: false })) : h('span', { class: 'bk-stack-none' }, icon(sign)));
}

/** The file of a book for other addons. @param {Host} host @param {Book} book */
export const fileOf = (host, book) => ({ id: book.id, name: `${book.title}.${book.kind.toLowerCase()}`, kind: book.text ? 'ebook' : 'book', size: 0, thumb: book.cover ? coverUrl(host, book) : '' });

/**
 * Stars that can be pressed. The same star again takes the rating back.
 * @param {Host} host @param {number} value @param {(value: number) => void} changed
 */
export function stars(host, value, changed) {
  const { h, icon } = host;
  let now = value;
  const buttons = [1, 2, 3, 4, 5].map(star => h('button', { type: 'button', class: 'button quiet icon-only bk-star', 'aria-label': many(star, 'One star', '{n} stars'), on: { click: () => { now = now === star ? 0 : star; show(); changed(now); } } }, icon('star')));
  const show = () => buttons.forEach((button, index) => { button.setAttribute('aria-pressed', String(now === index + 1)); button.classList.toggle('on', index < now); });
  show();
  return h('div', { class: 'bk-stars', role: 'group', 'aria-label': t('Your rating') }, buttons);
}

/** Put books on a shelf, also on a new one. @param {Host} host @param {number[]} books */
export async function putOnShelf(host, books) {
  await host.attempt(async () => {
    const { shelves } = await host.api('shelves');
    const chosen = await host.choose(t('Put on a shelf'), [{ value: 0, label: t('New shelf…'), icon: 'plus' }, ...shelves.map((/** @type {{ id: number, name: string, books: number }} */ shelf) => ({ value: shelf.id, label: shelf.name, note: bookCount(shelf.books), icon: 'library' }))]);
    if (chosen === undefined) return;
    if (!chosen) {
      await host.askText({ title: t('New shelf'), label: t('Name'), confirm: t('Save'), maxLength: 120 }, async name => { await host.api('shelf/save', { name, books }); host.toast(t`On the shelf “${name.trim()}”.`); });
      return;
    }
    const { added } = await host.api('shelf/put', { id: chosen, books });
    host.toast(added ? t`On the shelf “${shelves.find((/** @type {{ id: number }} */ shelf) => shelf.id === chosen).name}”.` : t('It is on this shelf already.'));
  });
}

/** Everything that somebody marked in a book, as a note or a file. @param {Host} host @param {number} book */
export async function exportMarks(host, book) {
  await host.attempt(async () => {
    const { title, text } = await host.api(`note/${book}`);
    const name = `${title.replace(/[\\/:*?"<>|\u0000-\u001f]/g, ' ').trim().slice(0, 80) || t('Marked passages')}.md`;
    await host.shareFile({ name, kind: 'text', content: new Blob([text], { type: 'text/markdown' }) });
  });
}

/** Ask what stands on both sides of a card, and give it to an addon for learning. @param {Host} host @param {Mark} mark @param {Keeper[]} keepers */
export async function makeCard(host, mark, keepers) {
  const { h, button } = host;
  if (!keepers.length) { host.toast(t('Switch on an addon for cards in the settings first.')); return; }
  const to = keepers.length === 1 ? keepers[0] : await host.choose(t('Make a card'), keepers.map(keeper => ({ value: keeper, label: keeper.name, icon: 'layers' })));
  if (!to) return;
  const front = host.textField({ label: t('Front'), help: t('For example a question.'), multiline: true, rows: 3, first: true, value: mark.note, maxLength: 5000, autocapitalize: 'sentences' });
  const back = host.textField({ label: t('Back'), multiline: true, rows: 5, value: mark.quote, maxLength: 5000, autocapitalize: 'sentences' });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const dialog = host.openDialog({ title: t('Make a card'), content: [h('form', { class: 'stack fill', on: { submit: async (/** @type {Event} */ event) => {
    event.preventDefault();
    try {
      const { same, own } = await host.api('card', { id: mark.id, to: to.id, front: front.input.value, back: back.input.value });
      dialog.close();
      host.toast(own ? t`You changed this card in ${to.name}. It stays as it is.` : same ? t`This card is in ${to.name} already.` : t`Saved in ${to.name}.`);
    } catch (error) { problem.textContent = host.explain(error); }
  } } }, front.element, back.element, problem, h('div', { class: 'dialog-actions' }, button({ label: t('Save the card'), type: 'submit', kind: 'primary' })))] });
  dialog.body.classList.add('fill');
  await dialog.closed;
}

/** The colours for marked passages. @param {Host} host @param {string} now @param {(colour: string) => void} choose */
export function colourChoice(host, now, choose) {
  const { h, icon } = host;
  const group = h('div', { class: 'bk-colours', role: 'group', 'aria-label': t('Colour') }, COLOURS.map(([name, label]) => h('button', { type: 'button', class: 'bk-colour', title: label, 'aria-label': label, 'aria-pressed': now ? String(name === now) : null, data: { colour: name }, on: { click: (/** @type {Event} */ event) => {
    if (now) for (const one of group.children) one.setAttribute('aria-pressed', String(one === event.currentTarget));
    choose(name);
  } } }, h('span', {}, icon('check')))));
  return group;
}

/**
 * A marked passage: its colour, a note, and what can be done with it.
 * @param {Host} host @param {Mark} mark @param {{ keepers: Keeper[], open?: () => void }} options
 * @returns {Promise<Mark | null | undefined>} the changed mark, null if it was deleted
 */
export async function editMark(host, mark, { keepers, open }) {
  const { h, button } = host;
  /** @type {Mark | null | undefined} */
  let result;
  let colour = mark.colour;
  const note = host.textField({ label: t('Your note'), multiline: true, rows: 4, value: mark.note, maxLength: 20_000, autocapitalize: 'sentences', first: !open });
  const problem = h('p', { class: 'problem', role: 'alert' });
  /** @param {() => void} then */
  const save = async then => {
    try { result = (await host.api('mark/save', { id: mark.id, note: note.input.value, colour })).mark; dialog.close(); then(); } catch (error) { problem.textContent = host.explain(error); }
  };
  const dialog = host.openDialog({ title: t('Marked passage'), content: [h('form', { class: 'stack fill', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); void save(() => {}); } } },
    h('blockquote', { class: 'bk-quote', data: { colour } }, mark.quote), colourChoice(host, colour, next => { colour = next; /** @type {HTMLElement} */ (dialog.body.querySelector('.bk-quote')).dataset.colour = next; }), note.element, problem,
    h('div', { class: 'row' }, open && button({ label: t('Open in the book'), icon: 'book-open-text', first: true, onClick: () => { dialog.close(); open(); } }), button({ label: t('Copy'), icon: 'copy', onClick: () => { void host.copyText(mark.quote); } }),
      keepers.length > 0 && button({ label: t('Make a card'), icon: 'layers', onClick: () => { void save(() => { void makeCard(host, result || mark, keepers); }); } }),
      button({ label: t('Delete'), icon: 'trash', onClick: async () => {
        if (note.input.value.trim() && !await host.ask({ title: t('Delete this mark?'), text: t('Its note is deleted, too.'), confirm: t('Delete') })) return;
        if (await host.attempt(() => host.api('mark/delete', { id: mark.id }))) { result = null; dialog.close(); }
      } })),
    h('div', { class: 'dialog-actions' }, button({ label: t('Save'), type: 'submit', kind: 'primary' })))] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  return result;
}
