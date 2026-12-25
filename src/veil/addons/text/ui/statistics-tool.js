/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Shows how long a text is, and which words come most often.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { table } from './desk.js';

const MOST = 25;

/** @param {number} minutes */
const time = minutes => { const seconds = Math.max(1, Math.round(minutes * 60)); return seconds < 60 ? many(seconds, '{n} second', '{n} seconds') : t`${Math.floor(seconds / 60).toLocaleString(LOCALE)} min ${String(seconds % 60).padStart(2, '0')} s`; };
const round = (/** @type {number} */ value) => value.toLocaleString(LOCALE, { maximumFractionDigits: 1 });

/** @param {import('./desk.js').Desk} desk @returns {import('./catalog.js').Tool} */
export function statisticsTool(desk) {
  const { host } = desk;
  const { h, fill } = host;
  const facts = h('dl', { class: 'tx-facts' });
  const words = h('div', { class: 'stack fill' });
  const long = h('div', { class: 'stack stack-tight fill' });
  let request = 0;
  const short = host.switchField({ label: t('Leave out short words'), help: t('Up to three letters, such as “the” and “is”.'), checked: true, onChange: () => { void run(); } });
  const run = async () => {
    const mine = request += 1;
    const text = desk.text();
    try {
      const found = await desk.tasks.run('statistics', text, { most: MOST, shortest: short.input.checked ? 4 : 1 });
      if (mine !== request) return;
      fill(facts, [[t('Words'), found.words.toLocaleString(LOCALE)], [t('Sentences'), found.sentences.toLocaleString(LOCALE)], [t('Paragraphs'), found.paragraphs.toLocaleString(LOCALE)], [t('To read'), found.words ? time(found.reading) : '\u2013'], [t('To say'), found.words ? time(found.speaking) : '\u2013'], [t('Words in a sentence'), round(found.perSentence)], [t('Letters in a word'), round(found.perWord)]].map(([name, value]) => h('div', {}, h('dt', {}, name), h('dd', {}, value))));
      fill(long, found.longest.words > 25 && [h('h3', {}, t('Longest sentence')), h('p', { class: 'small' }, `${many(found.longest.words, '{n} word', '{n} words')}: \u201c${found.longest.text}\u201d`)]);
      fill(words, found.top.length ? table(host, t('The most frequent words'), [t('Word'), t('How often'), t('Of all words')], found.top.map(({ word, count }) => [word, count.toLocaleString(LOCALE), `${round((count / found.words) * 100)} %`])) : h('p', { class: 'soft' }, t('There are no words yet.')));
    } catch (error) { desk.tell(error); }
  };
  void run();
  return {
    element: h('div', { class: 'stack fill' }, facts, long, h('section', { class: 'stack stack-tight fill' }, h('h3', {}, t('Most frequent words')), short.element, words)),
    update: () => { void run(); }, stop: () => { request += 1; },
  };
}
