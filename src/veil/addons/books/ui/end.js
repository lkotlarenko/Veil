/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What appears behind the last page of a book.

import { t } from '../../kit/i18n.js';
import { bookTile, stars } from './parts.js';

/** @param {import('./parts.js').Host} host @param {import('./parts.js').Book} book @param {() => void} leave */
export async function endCard(host, book, leave) {
  const { h, button } = host;
  /** The next book of the same series. @type {import('./parts.js').Book | undefined} */
  let next;
  if (book.series) {
    try {
      const { books } = await host.api(`books?${new URLSearchParams({ view: 'series', of: book.series, sort: 'series' })}`);
      const at = books.findIndex((/** @type {{ id: number }} */ one) => one.id === book.id);
      next = at >= 0 ? books[at + 1] : undefined;
    } catch { /* The end of the book is there without it. */ }
  }
  const review = host.textField({ label: t('What did you think of it?'), help: t('Only you see this, unless you share it.'), multiline: true, rows: 3, maxLength: 20_000, autocapitalize: 'sentences' });
  let rating = book.rating;
  const known = book.status === 'finished';
  const done = button({ label: known ? t('Save') : t('Mark as finished'), icon: 'circle-check', kind: 'primary', first: true, onClick: () => { void host.attempt(async () => {
    await host.api('book/judge', { id: book.id, status: 'finished', rating, ...(review.input.value.trim() ? { review: review.input.value } : {}) });
    book.status = 'finished';
    dialog.close();
    leave();
    host.toast(t`“${book.title}” is finished.`);
  }); } });
  const dialog = host.openDialog({ title: t('The end'), content: [
    h('p', {}, t`You have reached the last page of “${book.title}”.`), stars(host, rating, value => { rating = value; }), review.element,
    next && h('section', { class: 'stack stack-tight' }, h('h3', {}, t('Next in this series')), h('div', { class: 'bk-tiles', on: { click: () => { dialog.close(); leave(); } } }, bookTile(host, next))),
    h('div', { class: 'dialog-actions' }, button({ label: t('Keep reading'), onClick: () => dialog.close() }), done)] });
  dialog.body.classList.add('fill');
  await dialog.closed;
}
