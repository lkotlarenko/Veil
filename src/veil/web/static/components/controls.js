/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What the keys and the buttons of a gamepad do, as lists to read. The buttons are the ones that somebody chose.

import { buttonName, JOBS, padFamily, padSettings, PLACES } from '../input/pad.js';
import { glyph } from '../input/prompts.js';
import { fill, h } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { prefs } from '../kit/prefs.js';

/** @typedef {import('../input/pad.js').Job} Job */

/** Keys that work on every page. */
const KEYS = [[t('Arrow keys'), t('Move')], ['Enter', t('Open or press')], ['Escape', t('Back')], ['/ or Ctrl+K', t('Search')], ['[ and ]', t('Previous or next page')], ['+ and −', t('Scroll or zoom')]];
const VIEWER = [['S', t('Save')], ['I', t('Details')], ['B', t('Blur')], ['C', t('Subtitles')], ['F', t('Full screen')], ['M', t('Sound')], [t('Space'), t('Play or pause')]];

/** @param {string[][]} keys */
const listOf = keys => h('ul', { class: 'list' }, keys.map(([key, text]) => h('li', {}, h('strong', { class: 'grow' }, key), h('span', { class: 'grow' }, text))));

/** The lists of keys, each with its title. @returns {[string, HTMLElement][]} */
export const keySheets = () => [[t('On every page'), listOf(KEYS)], [t('While you look at a picture or video'), listOf(VIEWER)]];

/** The letters of the gamepad that is connected, or of the chosen kind. */
export function padFamilyNow() {
  const { glyphs } = padSettings(prefs.pad);
  if (glyphs !== 'auto') return glyphs;
  const pad = 'getGamepads' in navigator ? [...navigator.getGamepads()].find(item => item?.connected) : null;
  return pad ? padFamily(pad.id) : 'generic';
}

/** A button as it is written on the gamepad. @param {number} index @param {ReturnType<typeof padFamilyNow>} family */
export const padKey = (index, family) => h('span', { class: 'pad-key', role: 'img', 'aria-label': buttonName(index, family) }, glyph(PLACES[index] || `${index + 1}`, family));

/** The lists of buttons, which follow every change. @returns {{ element: HTMLElement, end: () => void }} */
export function padSheet() {
  const element = h('div', { class: 'stack fill' });
  const draw = () => {
    const { buttons, cursor } = padSettings(prefs.pad);
    const family = padFamilyNow();
    /** @param {(HTMLElement | string)[]} keys @param {string} text */
    const row = (keys, text) => h('li', {}, h('span', { class: 'grow' }, text), h('span', { class: 'row pad-keys' }, keys));
    const key = (/** @type {Job} */ job) => padKey(buttons[job], family);
    const word = (/** @type {string} */ text) => h('strong', {}, text);
    const jobs = /** @type {Job[]} */ (['confirm', 'back', 'extra', 'search', 'prevTab', 'nextTab', 'zoomOut', 'zoomIn', 'menu', 'keyboard', 'blur']);
    /** @param {string} title @param {HTMLElement[]} rows */
    const part = (title, rows) => h('section', { class: 'card stack fill' }, h('h2', {}, title), h('ul', { class: 'list' }, rows));
    fill(element,
      part(t('On every page'), [row([word(t('Directions'))], t('Move, also with the left stick')), ...jobs.map(job => row([key(job)], JOBS[job]))]),
      cursor === 'off' ? h('p', { class: 'soft' }, t('The pointer is switched off. You can switch it on in the settings, under “Gamepad & Input”.'))
        : part(t('With the pointer'), [
          row([key('cursor')], JOBS.cursor), ...(cursor === 'stick' ? [row([word(t('Right stick'))], t('Shows it, too'))] : []),
          row([word(t('Right stick'))], t('Move the pointer')), row([word(t('Left stick'))], t('Scroll')),
          row(buttons.click === buttons.confirm ? [key('confirm')] : [key('confirm'), key('click')], t('Click, or hold it to drag')), row([key('extra')], t('What a right click does')), row([word(t('Directions'))], t('Hide the pointer'))]));
  };
  draw();
  document.addEventListener('veil:prefs', draw);
  addEventListener('gamepadconnected', draw);
  addEventListener('gamepaddisconnected', draw);
  return { element, end: () => { document.removeEventListener('veil:prefs', draw); removeEventListener('gamepadconnected', draw); removeEventListener('gamepaddisconnected', draw); } };
}
