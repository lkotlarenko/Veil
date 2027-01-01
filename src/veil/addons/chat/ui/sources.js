/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What Veil found on the web for an answer: the numbers in its text, the list below it, and the choice whether to search.

import { many, t } from '../../kit/i18n.js';

/** @typedef {import('./types.js').Host} Host @typedef {import('./types.js').Cited} Cited */

const NUMBERS = /(```[\s\S]*?(?:```|$)|`[^`\n]*`)|\[(\d{1,2})\](?!\()/g;

/** Make links of numbers such as [1], but not inside of code. Only what was really found can become one. @param {string} text @param {Cited[]} sources */
export const cited = (text, sources) => (sources.length ? text.replace(NUMBERS, (whole, code, number) => {
  const source = code ? undefined : sources[Number(number) - 1];
  return source ? `[${number}](${source.url.replace(/[()<>\s\\]/g, encodeURIComponent).replace(/\(/g, '%28').replace(/\)/g, '%29')})` : whole;
}) : text);

/** Let the numbers look like numbers of sources, and say what they lead to. @param {Node[]} shown @param {Cited[]} sources */
export function markNumbers(shown, sources) {
  for (const node of shown) {
    for (const link of node instanceof Element ? node.querySelectorAll('a') : []) {
      const source = /^\d{1,2}$/.test(link.textContent || '') ? sources[Number(link.textContent) - 1] : undefined;
      if (!source) continue;
      link.classList.add('chat-cite');
      link.title = source.title;
      link.setAttribute('aria-label', t`Source ${link.textContent}: ${source.title}`);
    }
  }
}

/** @param {Host} host @param {import('./types.js').Message['facts']} facts */
export function sourcesOf({ h, icon }, { searched, sources = [], not_searched: problem }) {
  if (!searched) return null;
  if (!sources.length) return h('p', { class: 'soft small' }, problem ? t`Veil could not search the web: ${problem}` : t`Veil found nothing on the web for “${searched}”.`);
  return h('details', { class: 'chat-sources' }, h('summary', {}, icon('globe'), many(sources.length, '{n} source', '{n} sources'), h('span', { class: 'soft cut' }, ` · ${searched}`)),
    h('ol', {}, sources.map(one => h('li', {}, h('a', { href: one.url, target: '_blank', rel: 'noopener noreferrer' }, h('span', { class: 'any-name' }, one.title), h('span', { class: 'soft small' }, one.site))))));
}

/** Ask when this chat should search the web. @param {Host} host @param {string} now */
export const chooseWeb = (host, now) => host.choose(t('Search the web before answering'), [
  { value: '', label: t('Never'), note: t('The model only knows what it learned.'), icon: 'globe-lock' },
  { value: 'auto', label: t('If it helps'), note: t('The model decides for each question. That takes a little longer.'), icon: 'sparkles' },
  { value: 'always', label: t('Always'), note: t('Veil searches with your search engines, and the model names its sources.'), icon: 'globe' },
], now);
