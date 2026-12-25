/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Works that a catalog or an extension found, as covers with their titles.

import { many, t } from '../../kit/i18n.js';

const COVER = 1.5;

/** @typedef {import('./parts.js').Work} Work */

/** @param {import('./parts.js').Host} host @param {string} label @param {() => Promise<unknown>} more loads the next part */
export function createResults(host, label, more) {
  const { h, button } = host;
  /** @type {Work[]} */
  let works = [];
  const amount = h('p', { class: 'soft small', role: 'status' });
  const grid = host.createGrid({
    label, ratio: COVER, titled: true, prompts: 'folio-library',
    tile: index => { const work = works[index]; return { name: work.title, thumb: work.cover, kind: 'book', note: work.kept ? '✓' : '', noteLabel: work.kept ? t('in your library') : '' }; },
    open: index => host.go(`work/${works[index].id}`),
  });
  grid.element.classList.add('fo-grid');
  const next = button({ label: t('Show more'), icon: 'chevron-down', onClick: async () => {
    const from = works.length;
    next.disabled = true;
    await host.attempt(more);
    next.disabled = false;
    if (works.length > from) grid.focus(from);
  } });
  const element = h('div', { class: 'stack fill' }, amount, grid.element, h('div', {}, next));
  return {
    element,
    /** @param {Work[]} found @param {boolean} add whether they belong behind the others @param {boolean} rest whether there is more */
    show: (found, add, rest) => {
      const known = new Set(works.map(work => work.id));
      works = add ? [...works, ...found.filter(work => !known.has(work.id))] : found;
      grid.setCount(works.length, true, add);
      next.hidden = !rest;
      amount.textContent = works.length ? rest ? many(works.length, '{n} work so far', '{n} works so far') : many(works.length, '{n} work', '{n} works') : '';
      element.hidden = !works.length && !rest;
    },
    count: () => works.length,
    focus: () => { if (works.length) grid.focus(0); },
  };
}
