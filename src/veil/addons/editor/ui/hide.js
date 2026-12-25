/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Hides places of a picture: boxes on top of it, and the tools next to it.

import { t } from '../../kit/i18n.js';
import { createBox } from './box.js';
import { originOf, placeOf } from './edits.js';

/**
 * @typedef {import('./edits.js').Hidden} Hidden
 * @typedef {import('./edits.js').Recipe} Recipe
 * @typedef {import('./edits.js').Frame} Frame
 */

const MOST = 20;
const SMALLEST = 0.01;
/** @type {[Hidden['kind'], string][]} */
const KINDS = [['cover', t('Cover')], ['pixels', t('Pixelate')], ['blur', t('Blur')]];
const NAMES = Object.fromEntries(KINDS);

/**
 * ``visible`` tells which part of the turned picture is seen, so that a new place appears there.
 * @param {import('./sections.js').Editor} editor ``set`` changes only the picture that is shown
 * @param {{ visible: () => Frame }} options
 */
export function createHiding({ host, recipe: now, set }, { visible }) {
  const { h, button } = host;
  let chosen = 0;
  /** @type {Hidden['kind']} */
  let kind = 'cover';
  const layer = h('div', { class: 'ed-crop ed-hidden', role: 'group', 'aria-label': t('Hidden places'), hidden: true });
  /** @type {ReturnType<typeof createBox>[]} */
  const boxes = [];

  /** @param {number} index @param {Partial<Hidden>} values @param {string} [name] */
  const change = (index, values, name) => set({ hide: now().hide.map((item, at) => (at === index ? { ...item, ...values } : item)) }, name);
  /** @param {number} index */
  const choose = index => { if (index !== chosen) { chosen = index; update(now()); } };
  const remove = () => {
    const { hide } = now();
    if (!hide[chosen]) return;
    set({ hide: hide.filter((_item, at) => at !== chosen) });
  };
  const add = button({ label: t('Hide a place'), icon: 'plus', kind: 'primary', onClick: () => {
    const { hide } = now();
    const [left, top, width, height] = visible();
    // Each new one is a little further, so that none covers another one completely.
    const shift = (hide.length % 5) * 0.06 * Math.min(width, height);
    const place = /** @type {Frame} */ ([left + width * 0.35 + shift, top + height * 0.4 + shift, width * 0.3, height * 0.2]);
    chosen = hide.length;
    set({ hide: [...hide, { kind, box: originOf(now(), place) }] });
    host.focusElement(boxes[chosen]?.surface || add);
  } });
  const drop = button({ label: t('Delete this place'), icon: 'trash', onClick: () => { remove(); if (drop.disabled || drop.hidden) host.focusElement(add); } });

  const buttons = KINDS.map(([key, name]) => h('button', { type: 'button', 'aria-pressed': 'false', data: { key }, on: { click: () => {
    kind = key;
    if (now().hide[chosen]) change(chosen, { kind }); else update(now());
  } } }, name));
  const about = h('p', { class: 'soft small' });
  const count = h('p', { class: 'small', role: 'status' });

  layer.addEventListener('keydown', event => {
    if (event.key !== 'Delete' && event.key !== 'Backspace') return;
    event.preventDefault();
    remove();
  });

  /** @param {Recipe} recipe */
  const update = recipe => {
    const { hide } = recipe;
    chosen = Math.max(0, Math.min(chosen, hide.length - 1));
    const inside = layer.contains(document.activeElement);
    while (boxes.length > hide.length) boxes.pop()?.element.remove();
    if (inside && !layer.contains(document.activeElement)) host.focusElement(boxes[chosen]?.surface || add);
    while (boxes.length < hide.length) {
      const index = boxes.length;
      const box = createBox(host, { layer, label: '', smallest: SMALLEST, taken: () => choose(index), moved: frame => change(index, { box: originOf(now(), frame) }, `hide-${index}`) });
      boxes.push(box);
      layer.append(box.element);
    }
    boxes.forEach((box, index) => {
      box.show(placeOf(recipe, hide[index].box));
      box.element.classList.toggle('chosen', index === chosen);
      box.surface.setAttribute('aria-label', t`Place ${index + 1}, ${NAMES[hide[index].kind].toLowerCase()}`);
    });
    if (hide[chosen]) kind = hide[chosen].kind;
    for (const item of buttons) item.setAttribute('aria-pressed', String(item.dataset.key === kind));
    host.fill(about, kind === 'cover'
      ? t('A black box. Nothing of the picture is left below it, so this is the safest choice for texts, numbers and faces.')
      : t('Only a few mixed colours are left, so the place cannot be made readable again. For passwords, numbers and other texts, Cover is still the safest choice.'));
    add.disabled = hide.length >= MOST;
    drop.hidden = !hide.length;
    host.fill(count, !hide.length ? t('Nothing is hidden yet.') : hide.length === 1 ? t('One place is hidden.') : t`${hide.length} places are hidden. Number ${chosen + 1} is chosen.`);
  };

  return {
    layer, update,
    element: h('div', { class: 'stack fill' },
      h('div', { class: 'field wide' }, h('span', { class: 'label' }, t('How to hide')), h('div', { class: 'choice', role: 'group', 'aria-label': t('How to hide') }, buttons)), about,
      h('div', { class: 'row' }, add, drop), count,
      h('p', { class: 'soft small' }, t('Drag a box over what nobody should see, and pull its corners. With keys or a gamepad: choose a box or a corner, press it, move it with the arrows, and press again. Hidden places always count for this picture only, and the exported file never contains what was there.'))),
    /** @param {number} width @param {number} height @param {number} scale how far the picture is zoomed */
    place: (width, height, scale) => { layer.style.width = `${width}px`; layer.style.height = `${height}px`; layer.style.setProperty('--shrink', String(1 / scale)); },
    release: () => { for (const box of boxes) box.release(); },
  };
}
