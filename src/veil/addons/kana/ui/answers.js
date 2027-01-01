/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The ways to answer a question: choose, type, or put pieces in their order.

import { t } from '../../kit/i18n.js';
import { mixed } from './parts.js';
import { ruby } from './ruby.js';

/**
 * @typedef {import('./parts.js').Host} Host
 * @typedef {{ label: string, right: boolean, ja: boolean, id?: string, ruby?: string }} Choice
 */

/** @param {string} text */
export const plain = text => text.trim().toLowerCase().replaceAll(/[\s'’-]/g, '');

/**
 * Several answers, of which one is right. ``choose`` takes one by its number, for the keys 1 to 9.
 * @param {Host} host @param {Choice[]} options @param {(chosen: Choice) => void} chosen
 */
export function createChoices(host, options, chosen) {
  const { h, icon } = host;
  let over = false;
  /** @param {number} index */
  const choose = index => {
    if (over || !options[index]) return;
    over = true;
    buttons.forEach((item, at) => { item.disabled = true; if (options[at].right) item.classList.add('right'); else if (at === index) item.classList.add('wrong'); });
    buttons.forEach((item, at) => { if (options[at].right || at === index) item.append(icon(options[at].right ? 'check' : 'x')); });
    chosen(options[index]);
  };
  const buttons = options.map((option, index) => h('button', { type: 'button', class: `kn-choice ${option.ja ? 'ja' : ''}`, lang: option.ja ? 'ja' : undefined, on: { click: () => choose(index) } }, option.ruby ? ruby(host, option.ruby) : option.label));
  const wide = options.some(option => option.label.length > (option.ja ? 2 : 5));
  const element = h('div', { class: `kn-choices ${wide ? 'wide' : ''}`, role: 'group', 'aria-label': t('Answers') }, buttons);
  host.showPrompts(element, [[['south'], t('Choose')], [['east'], t('Back')]]);
  return { element, choose };
}

/** @param {Host} host @param {string} label @param {(text: string) => void} done */
export function createField(host, label, done) {
  const { h, button } = host;
  const { input, element: field } = host.textField({ label, maxLength: 60, enterKeyHint: 'done' });
  input.autocapitalize = 'none';
  input.spellcheck = false;
  const form = h('form', { class: 'kn-type', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); if (!input.value.trim() || input.disabled) return; input.disabled = true; check.disabled = true; done(input.value); } } }, field);
  const check = button({ label: t('Check'), type: 'submit', kind: 'primary' });
  form.append(check);
  return form;
}

/**
 * Pieces of a sentence that somebody puts in their order.
 * @param {Host} host @param {string[]} pieces in the right order @param {(given: string[]) => void} done
 */
export function createTiles(host, pieces, done) {
  const { h, button, fill } = host;
  let tiles = mixed(pieces.map((text, id) => ({ text, id })));
  // A sentence that is in its order already is no question.
  if (pieces.length > 1 && tiles.every((tile, at) => tile.text === pieces[at])) tiles = [...tiles.slice(1), tiles[0]];
  /** @type {number[]} */
  let line = [];
  let over = false;
  const above = h('div', { class: 'kn-tiles kn-line-up', role: 'group', 'aria-label': t('Your sentence'), lang: 'ja' });
  const below = h('div', { class: 'kn-tiles', role: 'group', 'aria-label': t('Pieces that are left'), lang: 'ja' });
  const check = button({ label: t('Check'), icon: 'check', kind: 'primary', onClick: () => { over = true; draw(); done(line.map(id => pieces[id])); } });
  /** @param {{ text: string, id: number }} tile @param {boolean} placed */
  const piece = (tile, placed) => h('button', { type: 'button', class: 'kn-tile-piece', disabled: over, data: { tile: String(tile.id) }, on: { click: () => {
    line = placed ? line.filter(id => id !== tile.id) : [...line, tile.id];
    draw();
    const next = /** @type {HTMLElement | null} */ (line.length === pieces.length ? check : below.querySelector('button') || above.querySelector('button'));
    next?.focus({ preventScroll: true });
  } } }, ruby(host, tile.text));
  const draw = () => {
    fill(above, line.length ? line.map(id => piece({ id, text: pieces[id] }, true)) : h('span', { class: 'soft small', lang: document.documentElement.lang }, t('Choose the pieces in their order.')));
    fill(below, tiles.filter(tile => !line.includes(tile.id)).map(tile => piece(tile, false)));
    check.disabled = over || line.length !== pieces.length;
  };
  draw();
  return h('div', { class: 'stack fill' }, above, below, h('div', { class: 'row kn-steps' }, check));
}
