/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How an addon plugs into Veil, as a drawing. Every part of it can be opened.

import { copyText } from '../kit/clipboard.js';
import { button, fill, h, icon, svg } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { PLACES, WAYS } from './places.js';

const GUIDE = 'https://github.com/lkotlarenko/Veil/blob/main/docs/ADDON_SDK.md';
const SIDES = { page: 'Page', program: t('Program'), both: t('Page and program') };

/** @param {import('./places.js').Place} place */
function describe(place) {
  /** @param {string} title @param {string} sign @param {string[]} texts */
  const points = (title, sign, texts) => h('div', { class: 'stack stack-tight fill' }, h('h3', {}, title), h('ul', { class: `points ${sign === 'ban' ? 'no' : ''}` }, texts.map(text => h('li', {}, icon(sign), h('span', { class: 'any-name' }, text)))));
  return [h('h2', { class: 'row' }, icon(place.icon), place.name), h('p', {}, place.text),
    h('div', { class: 'studio-two' }, points(t('It can'), 'circle-check', place.can), points(t('It cannot'), 'ban', place.cannot)),
    h('h3', {}, t('What you write')),
    h('ul', { class: 'list' }, place.calls.map(({ call, text, side }) => h('li', {}, h('div', { class: 'grow stack stack-tight' }, h('code', { class: 'studio-code any-name' }, call),
      h('p', { class: 'small soft' }, side && h('span', { class: 'badge' }, SIDES[side]), side && ' ', text)), button({ label: t('Copy'), about: call, icon: 'copy', iconOnly: true, kind: 'quiet', onClick: () => { void copyText(call); } })))),
    h('p', {}, h('a', { href: `${GUIDE}#${place.more}`, target: '_blank', rel: 'noopener noreferrer' }, t('Read more in the guide')))];
}

export function mapPart() {
  const lines = svg('svg', { class: 'studio-lines', 'aria-hidden': 'true' });
  const detail = h('section', { class: 'card stack fill', role: 'status', 'aria-label': t('About this part') });
  /** @type {Map<string, HTMLButtonElement>} */
  const parts = new Map();
  let chosen = 'page';
  for (const place of PLACES) {
    parts.set(place.id, h('button', { type: 'button', class: `studio-place at-${place.id}`, on: { click: () => choose(place.id) }, data: place.id === chosen ? { first: '' } : {} },
      icon(place.icon, 'icon-large'), h('span', {}, h('strong', {}, place.name), ' ', h('span', { class: 'soft small' }, place.short))));
  }
  const map = h('div', { class: 'studio-map', role: 'group', 'aria-label': t('How an addon plugs into Veil') }, lines,
    h('div', { class: 'studio-zone locked', 'aria-hidden': 'true' }, h('span', { class: 'small' }, icon('lock'), t('Locked in'))), h('div', { class: 'studio-zone own', 'aria-hidden': 'true' }, h('span', { class: 'small' }, icon('shield'), t('Inside Veil'))), [...parts.values()]);

  /** Lines go from the edge of one part to the edge of the next, side by side or below each other. */
  function draw() {
    const area = map.getBoundingClientRect();
    if (!area.width) return;
    lines.setAttribute('viewBox', `0 0 ${area.width} ${area.height}`);
    fill(lines, WAYS.flatMap(([from, to]) => {
      const [a, b] = [from, to].map(id => /** @type {HTMLElement} */ (parts.get(id)).getBoundingClientRect());
      const beside = b.left >= a.right;
      const [x1, y1, x2, y2] = beside ? [a.right, (a.top + a.bottom) / 2, b.left, (b.top + b.bottom) / 2]
        : [(a.left + a.right) / 2, a.bottom, (b.left + b.right) / 2, b.top];
      const [ax, ay, bx, by] = [x1 - area.left, y1 - area.top, x2 - area.left, y2 - area.top];
      const d = beside ? `M${ax} ${ay}C${(ax + bx) / 2} ${ay} ${(ax + bx) / 2} ${by} ${bx} ${by}` : `M${ax} ${ay}C${ax} ${(ay + by) / 2} ${bx} ${(ay + by) / 2} ${bx} ${by}`;
      return [svg('path', { d, class: [from, to].includes(chosen) ? 'on' : '' })];
    }));
  }
  /** @param {string} id */
  function choose(id) {
    chosen = id;
    for (const [name, part] of parts) part.setAttribute('aria-pressed', String(name === id));
    fill(detail, describe(/** @type {import('./places.js').Place} */ (PLACES.find(place => place.id === id))));
    draw();
  }
  const watch = new ResizeObserver(draw);
  watch.observe(map);
  choose(chosen);
  return { element: h('div', { class: 'stack fill' }, h('p', {}, t('An addon is a small package with a page, and sometimes a program. Both are locked in, and everything they need is a question to Veil. Choose a part to see what it can do.')), map, detail), stop: () => watch.disconnect() };
}
