/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The first page of Books: what somebody reads now, the goal of the year, and what is new.

import { many, number, t } from '../../kit/i18n.js';
import { bookTile, coverOf, lasting, percentText, progressOf } from './parts.js';

/** @typedef {import('./parts.js').Book} Book @typedef {{ year: number, goal: number, done: number }} Goal */

/** Ask how many books somebody wants to read this year. @param {import('./parts.js').Host} host @param {Goal} goal @returns {Promise<boolean>} */
const askGoal = (host, goal) => host.askText({ title: t`Your goal for ${goal.year}`, label: t('Books'), value: String(goal.goal || 12), confirm: t('Save'), maxLength: 4, help: t('How many books do you want to read this year? Enter 0 to remove the goal.') }, async text => {
  if (!/^\d{1,4}$/.test(text.trim())) throw new Error(t('Write a number, such as 12.'));
  await host.api('goal', { books: Number(text) });
});

/** @param {import('./parts.js').Host} host @param {Goal} goal @param {() => void} changed */
export function goalCard(host, goal, changed) {
  const { h, button } = host;
  const edit = button({ label: goal.goal ? t('Change the goal') : t('Set a goal'), icon: 'target', kind: goal.goal ? 'quiet' : '', onClick: async () => { if (await askGoal(host, goal)) changed(); } });
  return h('section', { class: 'card stack stack-tight bk-goal' }, h('h2', {}, t`Books in ${goal.year}`),
    goal.goal ? [h('p', { class: 'bk-large' }, t`${number(goal.done)} of ${number(goal.goal)}`), h('progress', { class: 'progress', max: goal.goal, value: Math.min(goal.done, goal.goal), 'aria-label': t('Reading goal') }), h('p', { class: 'soft small' }, goal.done >= goal.goal ? t('You reached your goal.') : many(goal.goal - goal.done, 'One book to go.', '{n} books to go.'))]
      : [h('p', { class: 'bk-large' }, number(goal.done)), h('p', { class: 'soft small' }, t('How many books do you want to read this year?'))], h('div', {}, edit));
}

/** @param {import('./parts.js').Host} host @param {{ choose: () => Promise<void>, follow: (job: any) => void }} shell @returns {import('./parts.js').View} */
export function createHome(host, { choose, follow }) {
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill bk-page' });
  /** @param {Book} book */
  const going = book => h('article', { class: 'bk-going' }, h('button', { type: 'button', class: 'bk-going-open', disabled: book.away, on: { click: () => host.go(`read/${book.id}`) } }, coverOf(host, book), h('span', { class: 'bk-tile-text' }, h('span', { class: 'bk-tile-title' }, book.title), book.author && h('span', { class: 'soft small bk-tile-author' }, book.author), progressOf(host, book), h('span', { class: 'soft small' }, percentText(book.percent)))),
    button({ label: t('About this book'), about: book.title, icon: 'info', iconOnly: true, kind: 'quiet', onClick: () => host.go(`book/${book.id}`) }));
  const begin = async () => {
    const found = await host.api('library');
    if (found.scan) follow(found.scan);
    if (!found.books && !found.going.length) {
      fill(element, host.isOwner && !found.chosen ? host.emptyState({ icon: 'book-open-text', title: t('Where are your books?'), text: t('Choose the folder with your e-books. Books only reads it. You can also add single files with the plus above.'), action: { label: t('Choose a folder'), icon: 'folder-plus', run: () => { void choose(); } } })
        : host.emptyState({ icon: 'book-open-text', title: t('No books yet'), text: t('Books reads EPUB, FB2, MOBI, AZW3, PDF, CBZ, text and Markdown files. Add some with the plus above. Books with copy protection cannot be opened.') }));
      return;
    }
    const again = () => { void host.attempt(begin); };
    fill(element,
      found.going.length > 0 && h('section', { class: 'stack fill' }, h('h2', {}, t('Continue reading')), h('div', { class: 'bk-goings' }, found.going.map(going))),
      h('div', { class: 'bk-cards' }, goalCard(host, found.goal, again), h('section', { class: 'card stack stack-tight' }, h('h2', {}, t('This month')), h('p', { class: 'bk-large' }, lasting(found.month)), h('p', { class: 'soft small' }, found.streak > 1 ? t`You have read on ${number(found.streak)} days in a row.` : t('Read a little every day, and your days in a row appear here.')), h('div', {}, button({ label: t('Statistics'), icon: 'chart-column', kind: 'quiet', onClick: () => host.go('statistics') })))),
      h('section', { class: 'stack fill' }, h('div', { class: 'row row-apart' }, h('h2', {}, t('Recently added')), button({ label: t('All books'), icon: 'library', kind: 'quiet', onClick: () => host.go('library') })), h('div', { class: 'bk-tiles' }, found.newest.map((/** @type {Book} */ book) => bookTile(host, book)))));
  };
  return { element, load: async () => { if (!element.childElementCount) host.showLoading(element); await begin(); }, changed: () => { void host.attempt(begin); } };
}
