/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Shows Markdown and HTML as they will look, and turns them into each other.

import { t } from '../../kit/i18n.js';
import { readHtml, toHtml, toMarkdown } from './markup.js';

const PREVIEW = 100_000;

/** @param {import('./desk.js').Desk} desk @returns {import('./catalog.js').Tool} */
export function markupTool(desk) {
  const { host } = desk;
  const { h, fill, button } = host;
  let kind = /<\/?(?:p|div|h[1-6]|ul|ol|li|a|span|br|table|strong|em|b|i|html|body)\b[^>]*>/i.test(desk.text().slice(0, 20_000)) ? 'html' : 'markdown';
  let shown = '';
  const view = h('div', { class: 'tx-view', tabIndex: 0, role: 'region', 'aria-label': t('Preview') });
  const status = h('p', { class: 'problem', role: 'status' });
  /** The text as elements. They are never a part of the page: only what is written new from them is. @param {string} text */
  const read = text => (kind === 'html' ? readHtml(text) : host.markdown(text, { top: 1 }));
  const draw = () => {
    const text = desk.text().slice(0, PREVIEW);
    if (`${kind}${text}` === shown) return;
    shown = `${kind}${text}`;
    fill(status);
    try { fill(view, text.trim() ? host.markdown(kind === 'html' ? toMarkdown(readHtml(text)) : text) : h('p', { class: 'soft' }, t('There is no text yet.'))); } catch (error) { fill(view); fill(status, host.explain(error)); }
  };
  /** @param {string} label @param {(text: string) => string} work @param {string} after what the text is then */
  const turn = (label, work, after) => button({ label, onClick: () => {
    let done = false;
    void desk.change(async part => { const text = work(part); done = true; return { text }; }, t`Done: ${label}.`).then(() => { if (done && desk.part() === desk.text()) { kind = after; choose(); } });
  } });
  const into = h('div', { class: 'tx-pairs' });
  const choose = () => {
    /** @type {NodeListOf<HTMLElement>} */ (which.querySelectorAll('button')).forEach((item, index) => item.setAttribute('aria-pressed', String((index === 0) === (kind === 'markdown'))));
    fill(into, kind === 'html' ? turn(t('To Markdown'), text => toMarkdown(readHtml(text)), 'markdown') : turn(t('To HTML'), text => toHtml(read(text)), 'html'), kind === 'html' && turn(t('To clean HTML'), text => toHtml(readHtml(text)), 'html'), turn(t('To plain text'), text => toMarkdown(read(text), true), 'markdown'));
    draw();
  };
  const which = host.choiceField({ label: t('Your text is'), options: [['markdown', 'Markdown'], ['html', 'HTML']], value: kind, onChange: value => { kind = value; choose(); } });
  choose();
  return {
    element: h('div', { class: 'stack fill' }, which, into, h('h3', {}, t('Preview')), status, view, h('p', { class: 'soft small' }, t('Scripts, styles, forms and pictures are left out. Of a picture, its description stays.'))),
    update: draw,
  };
}
