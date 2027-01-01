/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How articles look on this device: the letters, their size and the paper.

import { t } from '../../kit/i18n.js';

/** @typedef {{ paper: string, font: string, size: number, line: number, width: number, justify: boolean }} Look */

const KEY = 'veil.feeds.look';
/** @type {Look} */
const USUAL = { paper: 'auto', font: 'sans', size: 106, line: 165, width: 100, justify: false };
/** @type {[string, string][]} */
const PAPERS = [['auto', t('Match Veil')], ['light', t('White')], ['sepia', t('Sepia')], ['dark', t('Dark')], ['black', t('Black')]];
/** @type {[string, string][]} */
const FONTS = [['sans', t('Plain')], ['serif', t('Book')], ['classic', t('Newspaper')], ['easy', t('Readable')], ['mono', t('Typewriter')]];

/** @param {import('./parts.js').Host} host @returns {Look} */
export function savedLook(host) {
  try {
    const saved = JSON.parse(host.memory.getItem(KEY) || '{}');
    return /** @type {Look} */ (Object.fromEntries(Object.entries(USUAL).map(([name, usual]) => [name, typeof saved[name] === typeof usual ? saved[name] : usual])));
  } catch { return { ...USUAL }; }
}

/** @param {HTMLElement} page @param {Look} look */
export function paint(page, look) {
  Object.assign(page.dataset, { paper: look.paper, font: look.font });
  page.toggleAttribute('data-justify', look.justify);
  page.style.setProperty('--fd-size', String(look.size / 100));
  page.style.setProperty('--fd-line', String(look.line / 100));
  page.style.setProperty('--fd-width', String(look.width / 100));
}

/** @param {import('./parts.js').Host} host @param {Look} look @param {() => void} changed */
export function openLook(host, look, changed) {
  const { h } = host;
  /** @param {Partial<Look>} next */
  const set = next => {
    Object.assign(look, next);
    try { host.memory.setItem(KEY, JSON.stringify(look)); } catch { /* A private window may refuse. */ }
    changed();
  };
  /** @param {string} label @param {'size' | 'line' | 'width'} name @param {number} min @param {number} max @param {number} step */
  const slider = (label, name, min, max, step) => host.sliderField({ label, min, max, step, value: look[name], usual: USUAL[name], text: value => `${value} %`, changed: value => set({ [name]: value }) }).element;
  host.openDialog({ title: t('How articles look'), content: [
    host.choiceField({ label: t('Letters'), options: FONTS, value: look.font, onChange: font => set({ font }) }), slider(t('Text size'), 'size', 76, 220, 6), slider(t('Line spacing'), 'line', 120, 230, 5), slider(t('Width of the text'), 'width', 60, 160, 10),
    host.choiceField({ label: t('Paper'), options: PAPERS, value: look.paper, onChange: paper => set({ paper }) }),
    host.switchField({ label: t('Justify text'), help: t('Every line is equally long, like in a printed book.'), checked: look.justify, onChange: justify => set({ justify }) }).element,
    h('p', { class: 'soft small' }, t('This only changes how articles look on this device.'))] }).body.classList.add('fill');
}
