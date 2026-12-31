/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Where decks come from: small ones that Veil brings along, and a guide to those that other people share.

import { LANGUAGE, many, t } from '../../kit/i18n.js';

const SHARED = 'https://ankiweb.net/shared/decks';
/** What people look for, and the word that finds the most there. @type {[string, [string, string][]][]} */
const TOPICS = [
  [t('Languages'), [[t('English'), 'english'], [t('Spanish'), 'spanish'], [t('Portuguese'), 'portuguese'], [t('French'), 'french'], [t('German'), 'german'], [t('Italian'), 'italian'], [t('Japanese'), 'japanese'], [t('Korean'), 'korean'], [t('Chinese'), 'chinese'], [t('Russian'), 'russian'], [t('Arabic'), 'arabic']]],
  [t('School and university'), [[t('Geography'), 'geography'], [t('History'), 'history'], [t('Biology'), 'biology'], [t('Chemistry'), 'chemistry'], [t('Physics'), 'physics'], [t('Mathematics'), 'math'], [t('Anatomy'), 'anatomy'], [t('Law'), 'law'], [t('Music'), 'music'], [t('Programming'), 'programming']]],
];

/** @typedef {{ id: string, name: string, text: string, icon: string, cards: number, here: boolean }} Starter */

/** @param {import('./parts.js').Host} host @param {() => void} bring opens the import @param {(close: () => void) => void} opened @returns {Promise<boolean>} whether there are new cards */
export async function findDecks(host, bring, opened) {
  const { h, fill, icon, button } = host;
  let changed = false;
  const own = h('ul', { class: 'list' });
  /** @param {Starter} starter @returns {HTMLElement} */
  const row = starter => {
    const add = button({ label: t('Add'), icon: 'plus', about: starter.name, disabled: starter.here, onClick: () => host.attempt(async () => {
      add.disabled = true;
      try {
        const made = await host.api('starter', { id: starter.id });
        changed = true;
        host.toast(t`“${made.name}” is in your decks, with ${many(made.cards, '{n} card', '{n} cards')}.`);
        const now = row({ ...starter, here: true });
        item.replaceWith(now);
        (/** @type {HTMLElement | null} */ (own.querySelector('button:not(:disabled)')) || other).focus();
      } catch (error) { add.disabled = false; throw error; }
    }) });
    const item = h('li', {}, icon(starter.icon), h('span', { class: 'grow stack stack-none' }, h('strong', {}, starter.name), h('span', { class: 'soft small' }, starter.text), h('span', { class: 'soft small' }, many(starter.cards, '{n} card', '{n} cards'))),
      starter.here ? h('span', { class: 'row small cd-here' }, icon('check'), t('In your decks')) : add);
    return item;
  };
  /** @param {string} words */
  const address = words => `${SHARED}?${new URLSearchParams({ search: words })}`;
  const words = host.textField({ label: t('Look for a topic'), type: 'search', enterKeyHint: 'search', maxLength: 100 });
  const other = h('a', { class: 'button', href: SHARED, target: '_blank', rel: 'noopener noreferrer' }, icon('external-link'), t('Search on AnkiWeb'));
  words.input.addEventListener('input', () => { other.href = words.input.value.trim() ? address(words.input.value.trim()) : SHARED; });
  const guide = h('section', { class: 'stack fill' }, h('h3', {}, t('Decks that other people share')),
    h('p', { class: 'soft' }, t('On AnkiWeb, people give away decks about almost everything. These links open that page in a new tab. Veil itself sends nothing there.')),
    h('ol', { class: 'cd-steps' }, h('li', {}, t('Choose a topic, and open a deck that you like.')), h('li', {}, t('Press “Download” there. You get a file that ends with .apkg.')), h('li', {}, t('Drop the file on the page of Cards, or press “Import a file”.'))),
    h('form', { class: 'cd-look', on: { submit: (/** @type {SubmitEvent} */ event) => { event.preventDefault(); other.click(); } } }, words.element, other),
    TOPICS.map(([name, topics]) => h('div', { class: 'stack stack-tight fill', role: 'group', 'aria-label': name }, h('h4', {}, name),
      h('div', { class: 'chips' }, topics.filter(([, word]) => !(word === 'english' && LANGUAGE.startsWith('en'))).map(([label, word]) => h('a', { class: 'chip', href: address(word), target: '_blank', rel: 'noopener noreferrer' }, label, icon('external-link')))))),
    h('div', {}, button({ label: t('Import a file'), icon: 'upload', onClick: () => { dialog.close(); bring(); } })),
    h('p', { class: 'soft small' }, t('Other people made these decks. Check their licence before you share one, and do not believe every card.')));
  const dialog = host.openDialog({ title: t('Find decks'), className: 'large cd-find', content: [h('section', { class: 'stack stack-tight fill' }, h('h3', {}, t('Ready to learn')), h('p', { class: 'soft' }, t('These small decks are already in Veil and work without the internet.')), own), guide] });
  dialog.body.classList.add('fill');
  opened(dialog.close);
  await host.attempt(async () => { fill(own, (await host.api('starters')).items.map(row)); });
  /** @type {HTMLElement | null} */ (own.querySelector('button:not(:disabled)'))?.focus();
  await dialog.closed;
  return changed;
}
