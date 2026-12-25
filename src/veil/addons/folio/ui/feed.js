/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One page of a catalog: its parts, and what can be read there.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { createResults } from './results.js';

/** @typedef {{ name: string, title: string, folders: { to: string, title: string, about: string, count: number }[], works: import('./parts.js').Work[], next: string, search: string, here: string, other: number }} Part */

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createFeed(host) {
  const { h, fill, icon, button } = host;
  /** Which part of which catalog is shown, as in the address. */
  let shown = '';
  /** @type {Part | null} */
  let part = null;
  let id = '';
  let next = '';
  /** Where words are looked for. Only some parts of a catalog say it, so the last one counts. */
  let search = '';
  let run = 0;

  const query = (/** @type {string} */ to, words = '') => `feed/${id}?${new URLSearchParams({ to, words })}`;
  const results = createResults(host, t('Books and series'), async () => {
    const found = await host.api(query(next));
    next = found.next;
    results.show(found.works, true, !!next);
  });
  const field = h('input', { class: 'input', type: 'search', placeholder: t('Search in this catalog'), 'aria-label': t('Search in this catalog'), autocomplete: 'off', enterKeyHint: 'search', data: { search: '' } });
  const finder = h('form', { class: 'row fo-find', on: { submit: (/** @type {SubmitEvent} */ event) => { event.preventDefault(); const words = field.value.trim(); if (words) host.go(`feed/${id}/${search}/${encodeURIComponent(words)}`); } } }, h('div', { class: 'search grow' }, icon('search'), field), button({ label: t('Search'), type: 'submit' }));
  const title = h('h1', { tabIndex: -1 });
  const folders = h('ul', { class: 'fo-chapters' });
  const message = h('div');
  const whole = button({ label: t('Add this list as one series'), icon: 'library', onClick: async () => {
    whole.disabled = true;
    await host.attempt(async () => { const { work } = await host.api('keep-list', { feed: id, to: part?.here || '' }); host.toast(t('The series is in your library.')); host.go(`work/${work}`); });
    whole.disabled = false;
  } });
  const element = h('div', { class: 'stack fill' }, title, finder, message, folders, h('div', {}, whole), results.element);

  const draw = () => {
    if (!part) return;
    const { works, other } = part;
    title.textContent = part.title;
    finder.hidden = !search;
    fill(folders, part.folders.map((folder, index) => h('li', { class: 'fo-chapter' }, h('button', { type: 'button', class: 'fo-open', data: index ? {} : { first: '' }, on: { click: () => host.go(`feed/${id}/${folder.to}`) } },
      icon('folder'), h('span', { class: 'fo-text' }, h('span', { class: 'any-name' }, folder.title), folder.about && h('span', { class: 'soft small cut' }, folder.about)), folder.count > 0 && h('span', { class: 'soft small' }, folder.count.toLocaleString(LOCALE))))));
    folders.hidden = !part.folders.length;
    whole.hidden = works.length < 2;
    results.show(works, false, !!next);
    fill(message, !works.length && !part.folders.length ? h('p', { class: 'soft' }, other ? t('Folio cannot open anything here. It reads CBZ and PDF files and pages as pictures.') : t('There is nothing here.'))
      : other > 0 && h('p', { class: 'soft small' }, t`${many(other, '{n} book', '{n} books')} left out, because Folio cannot open ${other === 1 ? t('its format') : t('their formats')}.`));
  };
  /** @type {import('./parts.js').View} */
  const view = {
    element,
    show: async (_number, path) => {
      if (path === shown && part) return;
      const mine = run += 1;
      const [feed, to = '', words = ''] = path.split('/');
      if (feed !== id) search = '';
      [id, shown, part] = [feed, path, null];
      title.textContent = '';
      folders.hidden = whole.hidden = finder.hidden = true;
      results.show([], false, false);
      host.showLoading(message);
      try {
        const found = await host.api(query(to, decodeURIComponent(words)));
        if (mine !== run) return;
        part = found;
        next = found.next;
        search = found.search || (words ? to : search);
        field.value = decodeURIComponent(words);
        draw();
      } catch (error) {
        if (mine !== run) return;
        finder.hidden = !search;
        fill(message, host.emptyState({ icon: 'triangle-exclamation-point', title: t('This did not work'), text: host.explain(error), action: { label: t('Try again'), icon: 'refresh-cw', run: () => { shown = ''; void view.show(0, path); } } }));
      }
      if (document.activeElement === document.body || !document.activeElement?.isConnected) { if (results.count() && !part?.folders.length) results.focus(); else (/** @type {HTMLElement | null} */ (element.querySelector('[data-first]')) || title).focus(); }
    },
  };
  return view;
}
