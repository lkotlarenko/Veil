/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Addons by other people that can be installed: search them, read what they may do, and install or update one.

import { manyField } from '../components/many-field.js';
import { openDialog } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { textField } from '../kit/form.js';
import { many, t } from '../kit/i18n.js';
import { plain } from './settings-map.js';
import { factsOf } from './stranger.js';

/** @typedef {import('./stranger.js').Offer} Offer */

const FEW = 6; // Below this, nobody needs a search.
const MOST = 60; // Cards at once. The search finds the others.

/** Where an addon comes from. The address decides this, and never the list itself. @param {boolean} listed */
export const originBadge = listed => h('span', { class: `badge ${listed ? 'listed' : ''}` }, icon(listed ? 'circle-check' : 'link'), listed ? t('Community list') : t('Added by you'));

/**
 * @param {{ categories: () => Record<string, string>, install: (offer: Offer) => void }} shell
 */
export function offerList({ categories, install }) {
  /** @type {Offer[]} */
  let offers = [];
  const search = textField({ label: t('Search addons'), type: 'search', maxLength: 60 });
  const all = t('All categories');
  const group = h('div');
  const list = h('ul', { class: 'stack fill', 'aria-label': t('Addons to install') });
  const count = h('p', { class: 'soft small', role: 'status' });
  const tools = h('div', { class: 'stack fill' }, search.element, group);
  let wanted = '';
  search.input.addEventListener('input', () => draw());

  /** @param {Offer} offer */
  const card = offer => h('li', { class: 'card stack fill', data: { offer: offer.id } },
    h('div', { class: 'row' }, icon(offer.icon), h('div', { class: 'grow' }, h('p', { class: 'any-name' }, h('strong', {}, offer.name)), h('p', { class: 'soft any-name' }, offer.description))),
    h('p', { class: 'small soft any-name' }, [offer.author, offer.version, offer.license, categories()[offer.category]].filter(Boolean).join(' · ')),
    h('p', { class: 'row small' }, originBadge(offer.listed), offer.wants.some(want => want.risk === 'high') && h('span', { class: 'badge risk high' }, t('High risk'))),
    h('div', { class: 'row' }, offer.state === 'installed' ? h('span', { class: 'row' }, icon('circle-check'), t('Installed')) : offer.state === 'other' ? h('p', { class: 'soft small' }, t('An addon with the same id from another place is installed.'))
      : button({ label: offer.state === 'update' ? t`Update to ${offer.version}` : t('Install'), about: offer.name, icon: 'cloud-download', kind: 'primary', onClick: () => install(offer) }),
    button({ label: t('What it may do'), about: offer.name, icon: 'info', onClick: () => { openDialog({ title: offer.name, content: factsOf(offer, true) }).body.classList.add('fill'); } })));

  function draw() {
    const words = plain(search.input.value).split(/\s+/).filter(Boolean);
    const found = offers.filter(offer => (!wanted || offer.category === wanted) && words.every(word => plain([offer.name, offer.description, offer.author, offer.id, offer.words, categories()[offer.category]].join(' ')).includes(word)));
    fill(list, found.slice(0, MOST).map(card));
    fill(count, !found.length ? t('Nothing fits. Try another word or category.') : found.length > MOST ? t`${MOST} of ${found.length} addons. Search for the others.` : many(found.length, '{n} addon', '{n} addons'));
  }

  return {
    element: h('div', { class: 'stack fill', hidden: true }, tools, count, list),
    /** @param {Offer[]} next updates come first */
    set(next) {
      offers = [...next].sort((one, two) => Number(two.state === 'update') - Number(one.state === 'update') || one.name.localeCompare(two.name));
      const there = Object.keys(categories()).filter(name => offers.some(offer => offer.category === name));
      if (!there.includes(wanted)) wanted = '';
      tools.hidden = offers.length < FEW && !search.input.value;
      fill(group, there.length > 1 && manyField({ label: t('Category'), one: true, options: ['', ...there].map(name => ({ value: name, label: name ? categories()[name] : all })), chosen: [wanted], onChange: ([value]) => { wanted = value; draw(); } }));
      this.element.hidden = !offers.length;
      if (offers.length) draw();
    },
  };
}
