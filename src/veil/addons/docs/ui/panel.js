/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What can be changed about a thing on a page: its text, colours, lines and place.

import { t } from '../../kit/i18n.js';
import { isLine } from './geometry.js';

/** @typedef {import('./geometry.js').Item} Item */

/** @type {[string, string][]} */
const COLOURS = [['1c1f1e', t('Black')], ['ffffff', t('White')], ['5f6d6a', t('Gray')], ['b3362b', t('Red')], ['a85400', t('Orange')], ['2b7743', t('Green')], ['0c7a70', t('Teal')], ['1f4fa3', t('Blue')], ['7549b3', t('Purple')], ['b02f7b', t('Pink')]];
/** @type {[string, string][]} */
export const MARKS = [['fbe88a', t('Yellow')], ['c2ecc0', t('Green')], ['c3ddfb', t('Blue')], ['fbcfe2', t('Pink')], ['dfd2fa', t('Purple')]];

/** A row of colours. @param {import('../../../web/static/shell/host.js').Host} host @param {{ label: string, colours?: [string, string][], none?: string, value: string, changed: (colour: string) => void }} options */
export function swatches(host, { label, colours = COLOURS, none, value, changed }) {
  const { h } = host;
  const all = none ? /** @type {[string, string][]} */ ([['', none], ...colours]) : colours;
  const buttons = all.map(([colour, name]) => {
    const made = h('button', { type: 'button', class: `docs-swatch ${colour ? '' : 'none'}`, 'aria-label': name, title: name, 'aria-pressed': String(colour === value), on: { click: () => {
      buttons.forEach(other => other.setAttribute('aria-pressed', String(other === made)));
      changed(colour);
    } } }, h('span', {}, colour ? '' : host.icon('ban')));
    if (colour) made.style.setProperty('--swatch', `#${colour}`);
    return made;
  });
  return h('div', { class: 'stack stack-tight', role: 'group', 'aria-label': label }, h('span', {}, label), h('div', { class: 'docs-swatches' }, buttons));
}

/**
 * ``change`` gets what is new, and a key: changes with the same key are one step for Undo.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ change: (values: Partial<Item>, key: string) => void, act: (what: 'copy' | 'every' | 'front' | 'back' | 'remove') => void }} options
 */
export function createPanel(host, { change, act }) {
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill' });
  /** @type {HTMLTextAreaElement | HTMLInputElement | null} */
  let words = null;
  /** @type {(item: Item) => void} */
  let follow = () => {};
  let shown = '';

  /** @param {Item} item */
  const text = item => {
    const field = host.textField({ label: t('Text'), value: item.text || '', multiline: true, rows: 3, maxLength: 10000, autocapitalize: 'sentences', on: { input: () => change({ text: field.input.value }, 'text') } });
    words = field.input;
    /** @param {'b' | 'i'} name @param {string} label @param {string} icon */
    const look = (name, label, icon) => { const made = button({ label, icon, iconOnly: true, pressed: !!item[name], onClick: () => { const on = made.getAttribute('aria-pressed') !== 'true'; made.setAttribute('aria-pressed', String(on)); change({ [name]: on ? 1 : 0 }, name); } }); return made; };
    return [field.element,
      host.sliderField({ label: t('Size'), min: 6, max: 96, value: item.size || 14, usual: 14, changed: value => change({ size: value }, 'size') }).element,
      h('div', { class: 'row' }, look('b', t('Bold'), 'bold'), look('i', t('Italic'), 'italic')),
      host.choiceField({ label: t('Letters'), value: item.face || 'sans', options: [['sans', t('Plain')], ['serif', t('With serifs')], ['mono', t('Typewriter')]], onChange: value => change({ face: value }, 'face') }),
      host.choiceField({ label: t('Alignment'), value: item.al || '', options: [['', t('Usual')], ['left', t('Left')], ['center', t('Centred')], ['right', t('Right')]], onChange: value => change({ al: value || undefined }, 'al') }),
      swatches(host, { label: t('Colour'), value: item.c || '', changed: c => change({ c }, 'c') }),
      swatches(host, { label: t('Background'), none: t('None'), value: item.fill || '', changed: colour => change({ fill: colour || undefined }, 'fill') })];
  };
  /** @param {Item} item */
  const lines = item => [swatches(host, { label: item.k === 'shape' && !isLine(item) ? t('Line') : t('Colour'), value: item.c || '', changed: c => change({ c }, 'c') }),
    host.sliderField({ label: t('Thickness'), min: item.k === 'shape' && !isLine(item) ? 0 : 1, max: 24, value: item.width || 0, usual: 2, changed: value => change({ width: value }, 'width') }).element,
    item.k === 'shape' && !isLine(item) && swatches(host, { label: t('Filling'), none: t('None'), value: item.fill || '', changed: colour => change({ fill: colour || undefined }, 'fill') })];
  /** @param {Item} item */
  const draw = item => {
    words = null;
    const turn = host.sliderField({ label: t('Turned'), min: 0, max: 359, value: Math.round(item.r || 0), usual: 0, text: value => `${value}°`, changed: value => change({ r: value }, 'r') });
    follow = now => { if (document.activeElement !== turn.input) turn.set(Math.round(now.r || 0) % 360); };
    fill(element, item.k === 'text' ? text(item) : item.k === 'ink' || item.k === 'shape' ? lines(item) : item.k === 'mark' ? swatches(host, { label: t('Colour'), colours: MARKS, value: item.c || '', changed: c => change({ c }, 'c') }) : null,
      item.k !== 'mark' && host.sliderField({ label: t('Strength'), min: 10, max: 100, step: 5, value: Math.round((item.o ?? 1) * 100), usual: 100, text: value => `${value} %`, changed: value => change({ o: value / 100 }, 'o') }).element, turn.element,
      h('div', { class: 'row' }, button({ label: t('Copy'), icon: 'copy', onClick: () => act('copy') }), button({ label: t('Put on every page'), icon: 'file-stack', onClick: () => act('every') }), button({ label: t('To the front'), onClick: () => act('front') }), button({ label: t('To the back'), onClick: () => act('back') }),
        button({ label: t('Delete'), icon: 'trash', onClick: () => act('remove') })),
      h('p', { class: 'soft small' }, t('Drag it to move it. With keys or a gamepad, press it once, then use the arrows. Its corners and the round handle work in the same way.')));
  };
  return {
    element,
    /** @param {Item | undefined} item @param {string} key which thing it is */
    show: (item, key) => {
      if (!item) { shown = ''; fill(element); return; }
      if (key !== shown) { shown = key; draw(item); } else follow(item);
    },
    write: () => { words?.focus(); words?.select(); },
  };
}
