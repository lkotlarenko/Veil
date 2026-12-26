/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How books look on this device: the paper, the letters and the pages.

import { t } from '../../kit/i18n.js';

/**
 * @typedef {{ paper: string, font: string, size: number, line: number, margin: number, justify: boolean, mode: string, columns: string, fit: string, zoom: number, dark: boolean, voice: string, speed: number }} Look
 */

const KEY = 'veil.books.look';
/** @type {Look} */
export const USUAL = { paper: 'auto', font: 'serif', size: 112, line: 160, margin: 100, justify: false, mode: 'pages', columns: 'auto', fit: 'page', zoom: 100, dark: false, voice: '', speed: 100 };
/** @type {[string, string, string][]} */
export const PAPERS = [['auto', t('Like Veil'), ''], ['light', t('White'), 'light'], ['sepia', t('Sepia'), 'light'], ['dark', t('Dark'), 'dark'], ['black', t('Black'), 'dark']];
/** @type {[string, string][]} */
export const FONTS = [['serif', t('Book')], ['classic', t('Newspaper')], ['sans', t('Plain')], ['easy', t('Easy to read')], ['mono', t('Typewriter')]];

/** @param {import('./parts.js').Host} host @returns {Look} */
export function savedLook(host) {
  try {
    const saved = JSON.parse(host.memory.getItem(KEY) || '{}');
    return /** @type {Look} */ (Object.fromEntries(Object.entries(USUAL).map(([name, usual]) => [name, typeof saved[name] === typeof usual ? saved[name] : usual])));
  } catch { return { ...USUAL }; }
}

/** @param {import('./parts.js').Host} host @param {Look} look */
export function saveLook(host, look) {
  try { host.memory.setItem(KEY, JSON.stringify(look)); } catch { /* A private window may refuse. */ }
}

/** @param {HTMLElement} stage @param {Look} look */
export function paint(stage, look) {
  const ink = PAPERS.find(([name]) => name === look.paper)?.[2] || '';
  Object.assign(stage.dataset, { paper: look.paper, font: look.font, columns: look.columns });
  if (ink) stage.dataset.ink = ink; else delete stage.dataset.ink;
  stage.toggleAttribute('data-justify', look.justify);
  stage.toggleAttribute('data-turned', look.dark);
  stage.style.setProperty('--bk-size', String(look.size / 100));
  stage.style.setProperty('--bk-line', String(look.line / 100));
  stage.style.setProperty('--bk-margin', String(look.margin / 100));
}

/**
 * @param {import('./parts.js').Host} host @param {Look} look
 * @param {{ text: boolean, pdf: boolean, changed: (again: boolean) => void }} options ``again`` says that the pages have to be made again
 */
export function lookPanel(host, look, { text, pdf, changed }) {
  const { h, icon } = host;
  /** @param {Partial<Look>} next @param {boolean} [again] */
  const set = (next, again = false) => { Object.assign(look, next); saveLook(host, look); changed(again); };
  const papers = h('div', { class: 'bk-papers', role: 'group', 'aria-label': t('Paper') }, PAPERS.map(([name, label, ink], index) => h('button', { type: 'button', class: 'bk-paper', 'aria-pressed': String(look.paper === name), data: { paper: name, ...(ink ? { ink } : {}), ...(index ? {} : { first: '' }) }, on: { click: (/** @type {Event} */ event) => {
    for (const one of papers.children) one.setAttribute('aria-pressed', String(one === event.currentTarget));
    set({ paper: name });
  } } }, h('span', { class: 'bk-paper-sample', 'aria-hidden': 'true' }, 'Aa', icon('check')), h('span', {}, label))));
  /** @param {string} label @param {'size' | 'line' | 'margin' | 'zoom'} name @param {number} min @param {number} max @param {number} step @param {boolean} [again] */
  const slider = (label, name, min, max, step, again = false) => host.sliderField({ label, min, max, step, value: look[name], usual: USUAL[name], text: value => `${value} %`, changed: value => set({ [name]: value }, again) }).element;
  const columns = host.choiceField({ label: t('Pages side by side'), options: [['auto', t('Automatic')], ['one', t('One')], ['two', t('Two')]], value: look.columns, onChange: value => set({ columns: value }) });
  columns.hidden = look.mode !== 'pages';
  const mode = host.choiceField({ label: t('Turning pages'), options: [['pages', t('Page by page')], ['scroll', t('One long page')]], value: look.mode, onChange: value => { columns.hidden = value !== 'pages'; set({ mode: value }, true); } });
  if (!text) {
    return [h('h3', {}, t('Paper')), papers, mode, host.choiceField({ label: t('Size'), options: [['page', t('Whole page')], ['width', t('Full width')]], value: look.fit, onChange: value => set({ fit: value }, true) }), slider(t('Zoom'), 'zoom', 50, 300, 10, true),
      pdf && host.switchField({ label: t('Turn the pages dark'), help: t('White paper becomes black. Pictures look different, too.'), checked: look.dark, onChange: on => set({ dark: on }) }).element];
  }
  return [h('h3', {}, t('Paper')), papers, host.choiceField({ label: t('Letters'), options: FONTS, value: look.font, onChange: value => set({ font: value }) }), slider(t('Size of the text'), 'size', 70, 260, 6), slider(t('Space between the lines'), 'line', 110, 240, 10), slider(t('Margins'), 'margin', 0, 300, 25),
    host.switchField({ label: t('Straight edges on both sides'), help: t('Every line is equally long, like in a printed book.'), checked: look.justify, onChange: on => set({ justify: on }) }).element, mode, columns,
    h('p', { class: 'soft small' }, t('This only changes how books look on this device.'))];
}
