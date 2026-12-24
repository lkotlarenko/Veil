/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Shows how long a text is, and which words come most often.

import { table } from './desk.js';
import { some } from './sections.js';

const MOST = 25;

/** @param {number} minutes */
const time = minutes => { const seconds = Math.max(1, Math.round(minutes * 60)); return seconds < 60 ? some(seconds, 'second', 'seconds') : `${Math.floor(seconds / 60).toLocaleString()} min ${String(seconds % 60).padStart(2, '0')} s`; };
const round = (/** @type {number} */ value) => value.toLocaleString(undefined, { maximumFractionDigits: 1 });

/** @param {import('./desk.js').Desk} desk @returns {import('./catalog.js').Tool} */
export function statisticsTool(desk) {
  const { host } = desk;
  const { h, fill } = host;
  const facts = h('dl', { class: 'tx-facts' });
  const words = h('div', { class: 'stack fill' });
  const long = h('div', { class: 'stack stack-tight fill' });
  let request = 0;
  const short = host.switchField({ label: 'Leave out short words', help: 'Up to three letters, such as “the” and “is”.', checked: true, onChange: () => { void run(); } });
  const run = async () => {
    const mine = request += 1;
    const text = desk.text();
    try {
      const found = await desk.tasks.run('statistics', text, { most: MOST, shortest: short.input.checked ? 4 : 1 });
      if (mine !== request) return;
      fill(facts, [['Words', found.words.toLocaleString()], ['Sentences', found.sentences.toLocaleString()], ['Paragraphs', found.paragraphs.toLocaleString()], ['To read', found.words ? time(found.reading) : '\u2013'], ['To say', found.words ? time(found.speaking) : '\u2013'], ['Words in a sentence', round(found.perSentence)], ['Letters in a word', round(found.perWord)]].map(([name, value]) => h('div', {}, h('dt', {}, name), h('dd', {}, value))));
      fill(long, found.longest.words > 25 && [h('h3', {}, 'Longest sentence'), h('p', { class: 'small' }, `${some(found.longest.words, 'word', 'words')}: \u201c${found.longest.text}\u201d`)]);
      fill(words, found.top.length ? table(host, 'The most frequent words', ['Word', 'Times', 'Of all words'], found.top.map(({ word, count }) => [word, count.toLocaleString(), `${round((count / found.words) * 100)} %`])) : h('p', { class: 'soft' }, 'There are no words yet.'));
    } catch (error) { desk.tell(error); }
  };
  void run();
  return {
    element: h('div', { class: 'stack fill' }, facts, long, h('section', { class: 'stack stack-tight fill' }, h('h3', {}, 'Most frequent words'), short.element, words)),
    update: () => { void run(); }, stop: () => { request += 1; },
  };
}
