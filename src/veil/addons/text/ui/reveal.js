/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Shows a text with everything that is hidden in it.

import { LOCALE, many, t } from '../../kit/i18n.js';

/** @typedef {import('./hidden.js').Find} Find */

const WHOLE = 50_000; // A longer text is only shown around its finds.
const AROUND = 1000;

/**
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ close: () => void }} actions
 */
export function createReveal(host, { close }) {
  const { h, fill, button } = host;
  const view = h('div', { class: 'input tx-area tx-reveal', role: 'region', tabIndex: 0, 'aria-label': t('Text with its hidden characters') });
  const place = h('p', { class: 'tx-places small', role: 'status' });
  /** @type {HTMLElement[]} */
  let marks = [];
  let at = -1;
  /** @param {1 | -1} way */
  const step = way => {
    if (!marks.length) return;
    marks[at]?.classList.remove('on');
    at = (at + way + marks.length) % marks.length;
    marks[at].classList.add('on');
    marks[at].scrollIntoView({ block: 'nearest' });
    view.scrollTop += marks[at].getBoundingClientRect().top - view.getBoundingClientRect().top - view.clientHeight / 2;
    fill(place, t`${(at + 1).toLocaleString(LOCALE)} of ${marks.length.toLocaleString(LOCALE)}: ${marks[at].title}`);
  };
  const previous = button({ label: t('Previous'), icon: 'chevron-up', iconOnly: true, onClick: () => step(-1) });
  const next = button({ label: t('Next'), icon: 'chevron-down', iconOnly: true, onClick: () => step(1) });
  /** @param {string} text @param {Find} find */
  const mark = (text, { at: from, length, count, group, code, name }) => {
    const label = group === 'accent' ? t`${text.slice(from, from + length).normalize('NFC')} split` : group === 'marker' ? t('AI marker') : code;
    return h('mark', { class: 'tx-mark', title: `${name}${count > 1 ? t`, ${count.toLocaleString(LOCALE)} times` : ''}` }, count > 1 ? `${label} ×${count.toLocaleString(LOCALE)}` : label, group === 'line' && '\n');
  };
  return {
    element: h('div', { class: 'stack stack-tight fill' }, view, h('div', { class: 'row' }, place, previous, next, button({ label: t('Back to writing'), icon: 'pencil', onClick: close }))),
    view, step,
    /** @param {string} text @param {Find[]} finds the first ones @param {number} all how many places there are */
    show: (text, finds, all) => {
      /** @type {(string | HTMLElement)[]} */
      const parts = [];
      const whole = text.length <= WHOLE;
      let from = 0;
      let until = whole ? text.length : AROUND; // Text is shown up to here, unless another find follows.
      const add = (/** @type {number} */ to) => {
        if (to <= until + AROUND || whole) parts.push(text.slice(from, to));
        else parts.push(text.slice(from, until), h('span', { class: 'tx-skip' }, t`${(to - AROUND - until).toLocaleString(LOCALE)} characters without anything hidden`), text.slice(to - AROUND, to));
        from = to;
      };
      marks = [];
      for (const find of finds) {
        if (find.at < from) continue;
        add(find.at);
        const element = mark(text, find);
        marks.push(element);
        parts.push(element);
        from = find.at + find.length;
        until = whole ? text.length : Math.min(text.length, from + AROUND);
      }
      parts.push(text.slice(from, until));
      if (until < text.length) parts.push(h('span', { class: 'tx-skip' }, all > finds.length ? t`Only the first ${finds.length.toLocaleString(LOCALE)} places are shown. All ${all.toLocaleString(LOCALE)} are counted and cleaned.` : t`${(text.length - until).toLocaleString(LOCALE)} characters without anything hidden`));
      fill(view, parts);
      at = -1;
      previous.disabled = next.disabled = !marks.length;
      fill(place, marks.length ? t`${many(all, '{n} place', '{n} results')} with something hidden` : t('Nothing is hidden in this text.'));
    },
  };
}
