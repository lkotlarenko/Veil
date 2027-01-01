/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How words, kanji, sentences and rules are shown, in lessons as well as in the library.

import { t } from '../../kit/i18n.js';
import { sayButton } from './detail.js';
import { ruby } from './ruby.js';

/**
 * @typedef {import('./parts.js').Desk} Desk
 * @typedef {{ ruby: string, text: string, sound: string, romaji: string, meaning: string }} Spoken
 */

/** A word, large. @param {Desk} desk @param {Spoken} word */
export function wordCard(desk, word) {
  const { h } = desk.host;
  return h('div', { class: 'stack kn-sentence fill' }, h('p', { class: 'kn-face long' }, ruby(desk.host, word.ruby)), h('div', { class: 'row kn-steps' }, h('span', { class: 'kn-hint' }, word.romaji), sayButton(desk, word.text, t`Say ${word.romaji}`, word.sound)), h('p', { class: 'kn-romaji' }, word.meaning));
}

/** @param {Desk} desk @param {import('./parts.js').Sentence} sentence @param {boolean} [large] */
export function sentenceLine(desk, sentence, large = false) {
  const { h, host } = { h: desk.host.h, host: desk.host };
  return h('div', { class: `kn-said ${large ? 'large' : ''}` }, sayButton(desk, sentence.text, t`Say ${sentence.romaji}`, sentence.sound),
    h('div', { class: 'grow' }, h('p', { class: 'kn-spoken' }, sentence.pieces.map((piece, at) => (at === sentence.gap ? h('mark', { class: 'kn-mark' }, ruby(host, piece)) : ruby(host, piece)))),
      h('p', { class: 'small soft kn-latin' }, sentence.romaji), h('p', { class: 'kn-translation' }, sentence.meaning)));
}

/** @param {Desk} desk @param {import('./parts.js').Point} point @param {Map<string, import('./parts.js').Sentence>} sentences */
export function pointCard(desk, point, sentences) {
  const { h } = desk.host;
  return h('div', { class: 'stack fill' }, h('h2', {}, point.name), h('p', {}, point.text), point.sentences.map(id => sentenceLine(desk, /** @type {import('./parts.js').Sentence} */ (sentences.get(id)))));
}

/** @param {Desk} desk @param {import('./parts.js').Kanji} one @param {(word: import('./parts.js').Entry) => void} [open] */
export function kanjiCard(desk, one, open) {
  const { host, content } = desk;
  const { h } = host;
  const words = content.entries.filter(word => word.text.includes(one.sign)).slice(0, 4);
  const easy = content.levels.slice(0, content.levels.indexOf(one.level) + 1);
  const sentence = content.sentences.find(item => item.text.includes(one.sign) && easy.includes(item.level) && item.pieces.length < 9);
  /** @param {string} label @param {string[]} readings */
  const row = (label, readings) => (readings.length ? [h('dt', {}, label), h('dd', { lang: 'ja' }, readings.join('、 '))] : []);
  return h('div', { class: 'kn-kanji' }, h('p', { class: 'kn-face', lang: 'ja' }, one.sign),
    h('div', { class: 'stack fill' }, h('p', { class: 'kn-romaji' }, one.meaning),
      h('dl', { class: 'kn-facts' }, row(t('Reading from China'), one.on), row(t('Reading from Japan'), one.kun), h('dt', {}, t('Radical')), h('dd', {}, h('span', { lang: 'ja' }, one.radical), ` · ${one.radical_name}`)),
      h('ul', { class: 'kn-examples' }, words.map(word => h('li', {}, open ? h('button', { type: 'button', class: 'chip kn-chip', on: { click: () => open(word) } }, ruby(host, word.ruby)) : h('span', { class: 'kn-word' }, ruby(host, word.ruby)), h('span', { class: 'soft' }, `${word.romaji} · ${word.meaning}`)))),
      sentence ? sentenceLine(desk, sentence) : null));
}
