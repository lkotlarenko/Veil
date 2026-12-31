/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Everything about one book.

import { many, number, t } from '../../kit/i18n.js';
import { STATUSES, coverOf, dayText, exportMarks, fileOf, lasting, percentText, progressOf, putOnShelf, seriesText, stars } from './parts.js';

/** @typedef {import('./parts.js').FullBook} FullBook */

/** Correct what a book says about itself. @param {import('./parts.js').Host} host @param {FullBook} book */
async function editDetails(host, book) {
  const { h, button } = host;
  const fields = {
    title: host.textField({ label: t('Title'), value: book.title, maxLength: 300, first: true, autocapitalize: 'sentences' }), author: host.textField({ label: t('Author'), value: book.author, maxLength: 300, autocapitalize: 'words' }),
    series: host.textField({ label: t('Series'), value: book.series, maxLength: 300, autocapitalize: 'sentences' }), place: host.textField({ label: t('Place in the series'), value: book.place ? String(book.place) : '', maxLength: 8, inputMode: 'decimal' }), year: host.textField({ label: t('Year'), value: book.year ? String(book.year) : '', maxLength: 4, inputMode: 'numeric' }),
  };
  const problem = h('p', { class: 'problem', role: 'alert' });
  const dialog = host.openDialog({ title: t('Edit the details'), content: [h('form', { class: 'stack fill', on: { submit: async (/** @type {Event} */ event) => {
    event.preventDefault();
    const amount = (/** @type {{ input: { value: string } }} */ field) => Number(field.input.value.replace(',', '.')) || 0;
    try {
      await host.api('book/change', { id: book.id, title: fields.title.input.value, author: fields.author.input.value, series: fields.series.input.value, place: amount(fields.place), year: Math.round(amount(fields.year)) });
      dialog.close();
    } catch (error) { problem.textContent = host.explain(error); }
  } } }, h('p', { class: 'soft small' }, t('This only changes what Veil shows. The file stays as it is. Clear a field to restore the value from the book.')), Object.values(fields).map(field => field.element), problem, h('div', { class: 'dialog-actions' }, button({ label: t('Save'), type: 'submit', kind: 'primary' })))] });
  dialog.body.classList.add('fill');
  await dialog.closed;
}

/** When somebody read a book. @param {import('./parts.js').Host} host @param {FullBook} book */
async function editDays(host, book) {
  const { h, button, fill } = host;
  let { started } = book;
  let finished = [...book.finished];
  const place = h('div', { class: 'stack fill' });
  const { today } = book;
  const draw = () => fill(place, h('div', { class: 'row' }, h('p', { class: 'grow' }, t('Started')), button({ label: started ? dayText(started) : t('Choose a day'), icon: 'calendar', onClick: async () => { const day = await host.askDay({ title: t('Started'), value: started || today, today }); if (day) { started = day; draw(); } } }), started && button({ label: t('Remove'), about: t('Started'), icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { started = ''; draw(); } })),
    finished.map((day, index) => h('div', { class: 'row' }, h('p', { class: 'grow' }, t('Finished')), h('span', {}, dayText(day)), button({ label: t('Remove'), about: dayText(day), icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { finished = finished.filter((_, at) => at !== index); draw(); } }))),
    h('div', {}, button({ label: t('Add a day on which you finished it'), icon: 'plus', onClick: async () => { const day = await host.askDay({ title: t('Finished'), value: today, today }); if (day && !finished.includes(day)) { finished = [...finished, day].toSorted(); draw(); } } })));
  draw();
  const dialog = host.openDialog({ title: t('When you read it'), content: [place, h('div', { class: 'dialog-actions' }, button({ label: t('Save'), kind: 'primary', onClick: async () => { if (await host.attempt(() => host.api('book/judge', { id: book.id, started, finished }))) dialog.close(); } }))] });
  dialog.body.classList.add('fill');
  await dialog.closed;
}

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createBook(host) {
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill bk-page' });
  let id = 0;
  const begin = async () => {
    const wanted = id;
    /** @type {FullBook} */
    let book;
    try { book = (await host.api(`book/${id}`)).book; } catch (error) {
      if (wanted === id) fill(element, host.emptyState({ icon: 'book-open-text', title: t('This book is no longer available'), text: host.explain(error), action: { label: t('Go to the library'), icon: 'library', run: () => host.go('library') } }));
      return;
    }
    if (wanted !== id) return;
    const started = book.percent > 0 && book.status !== 'finished';
    const passages = book.marks.highlight || 0;
    /** @param {Record<string, unknown>} change */
    const judge = change => host.attempt(() => host.api('book/judge', { id: book.id, ...change }));
    const status = h('div', { class: 'choice', role: 'group', 'aria-label': t('Reading status') }, STATUSES.map(([name, label]) => h('button', { type: 'button', 'aria-pressed': String(book.status === name), on: { click: () => { void judge({ status: book.status === name ? '' : name }); } } }, label)));
    /** @type {{ value: string, label: string, note?: string, icon: string, danger?: boolean }[]} */
    const more = [];
    if (!book.away) {
      more.push({ value: 'save', label: t('Save on this device'), icon: 'download' });
      if (host.canShare) more.push({ value: 'share', label: t('Share with others here'), icon: 'users-round' });
      for (const other of host.openers(book.text ? 'ebook' : 'book')) more.push({ value: `open:${other.id}`, label: other.action, note: t`Opens ${other.name}.`, icon: other.icon });
    }
    more.push({ value: 'edit', label: t('Edit the details'), icon: 'pencil' }, { value: 'days', label: t('When you read it'), icon: 'calendar' });
    if (book.own) more.push({ value: 'delete', label: t('Delete the book'), icon: 'trash', danger: true }); else if (book.away) more.push({ value: 'forget', label: t('Remove from the list'), icon: 'trash', danger: true });
    const menu = async () => {
      const chosen = await host.choose(book.title, more);
      if (chosen === 'save') h('a', { href: host.url(`download/${book.id}`), download: '' }).click();
      else if (chosen === 'share') await host.share('book', book.id, book.title);
      else if (chosen === 'edit') await editDetails(host, book);
      else if (chosen === 'days') await editDays(host, book);
      else if (chosen?.startsWith('open:')) host.openIn(chosen.slice(5), [{ ...fileOf(host, book), size: book.size }]);
      else if (chosen === 'delete' && await host.ask({ title: t`Delete “${book.title}”?`, text: t('The copy in Veil, your place, marks and review are deleted. This cannot be undone.'), confirm: t('Delete') })) { if (await host.attempt(() => host.api('book/remove', { books: [book.id] }))) host.go('library'); }
      else if (chosen === 'forget' && await host.ask({ title: t`Remove “${book.title}”?`, text: t('Your place, marks and review for this book are deleted. This cannot be undone.'), confirm: t('Remove') })) { if (await host.attempt(() => host.api('book/forget', { id: book.id }))) host.go('library'); }
    };
    /** @type {[string, string | number | false][]} */
    const facts = [[t('Read'), book.seconds > 0 && lasting(book.seconds)], [t('Started'), book.started && dayText(book.started)], [t('Finished'), book.finished.map(dayText).join(' · ')], [t('Pages'), book.pages > 0 && number(book.pages)], [t('Length'), book.text && book.letters > 0 && t`about ${lasting(book.letters / 17)}`],
      [t('Publisher'), book.publisher], [t('Year'), book.year || ''], [t('Kind'), book.kind], [t('Size'), host.sizeText(book.size)], [t('Folder'), book.place_name]];
    const review = h('p', { class: 'bk-review' }, book.review);
    fill(element, h('header', { class: 'bk-head' }, coverOf(host, book, true), h('div', { class: 'stack stack-tight' }, h('h2', { class: 'bk-title' }, book.title),
      book.author && h('div', {}, button({ label: book.author, icon: 'user', kind: 'quiet', onClick: () => host.go(`authors/${encodeURIComponent(book.author)}`) })), book.series && h('div', {}, button({ label: seriesText(book), icon: 'layers', kind: 'quiet', onClick: () => host.go(`series/${encodeURIComponent(book.series)}`) })),
      book.away && h('p', { class: 'problem' }, t('The folder with this book is not connected, or the file was moved.')), book.broken && h('p', { class: 'problem' }, book.broken),
      started && h('div', { class: 'row' }, h('div', { class: 'grow' }, progressOf(host, book)), h('span', { class: 'soft small' }, percentText(book.percent))),
      h('div', { class: 'row' }, button({ label: started ? t('Continue') : t('Read'), icon: 'book-open-text', kind: 'primary', first: true, disabled: book.away, onClick: () => host.go(`read/${book.id}`) }), button({ label: t('Add to shelf'), icon: 'library', onClick: () => { void putOnShelf(host, [book.id]); } }), button({ label: t('More'), about: book.title, icon: 'ellipsis', iconOnly: true, onClick: () => { void menu(); } })))),
    status, h('section', { class: 'card stack stack-tight' }, h('h3', {}, t('Your opinion')), stars(host, book.rating, rating => { void judge({ rating }); }), book.review && review, h('div', {}, button({ label: book.review ? t('Change the review') : t('Write a review'), icon: 'pencil', kind: 'quiet', onClick: () => { void host.askText({ title: t('Your review'), label: t('What did you think of it?'), value: book.review, confirm: t('Save'), multiline: true, maxLength: 20_000 }, async text => { await host.api('book/judge', { id: book.id, review: text }); }); } }))),
    passages > 0 && h('section', { class: 'card row' }, h('p', { class: 'grow' }, many(passages, '{n} marked passage', '{n} marked passages')), button({ label: t('Show'), icon: 'highlighter', onClick: () => host.go(`marks/${encodeURIComponent(book.title)}`) }), button({ label: t('Save as a note or a file'), icon: 'share-2', disabled: book.away, onClick: () => { void exportMarks(host, book.id); } })),
    book.shelves.length > 0 && h('section', { class: 'stack stack-tight' }, h('h3', {}, t('On these shelves')), h('div', { class: 'row' }, book.shelves.map(shelf => button({ label: shelf.name, icon: 'library', onClick: () => host.go(`shelf/${shelf.id}`) })))),
    book.about && h('section', { class: 'stack stack-tight' }, h('h3', {}, t('About this book')), h('p', { class: 'bk-about' }, book.about)),
    h('dl', { class: 'facts' }, facts.filter(([, value]) => value).flatMap(([label, value]) => [h('dt', {}, label), h('dd', {}, String(value))])));
  };
  return { element, load: async ([first = '']) => { const next = Number(first) || 0; if (next !== id) host.showLoading(element); id = next; await begin(); }, changed: () => { void host.attempt(begin); } };
}
