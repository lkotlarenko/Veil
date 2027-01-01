/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Words, kanji and sentences by level, from N5 to N1.

import { many, t } from '../../kit/i18n.js';
import { sayButton } from './detail.js';
import { kanjiCard, sentenceLine, wordCard } from './known.js';
import { ruby } from './ruby.js';
import { sendThings } from './send.js';

/** @param {import('./parts.js').Desk} desk @returns {import('./parts.js').View} */
export function createLibrary(desk) {
  const { host, content } = desk;
  const { h, fill, button } = host;
  let level = content.levels[0];
  /** @type {'words' | 'kanji' | 'sentences'} */
  let kind = 'words';
  let search = '';
  const field = h('input', { class: 'input', type: 'search', 'aria-label': t('Search all levels'), placeholder: t('Search all levels'), autocomplete: 'off', on: { input: () => { search = field.value.trim().toLowerCase(); draw(); } } });
  const count = h('p', { class: 'small soft', role: 'status' });
  const place = h('div', { class: 'stack fill' });
  const send = desk.state.keepers.length ? button({ label: t`Add to ${desk.state.keepers[0].name}`, icon: 'layers', onClick: () => { void sendThings(desk, now().map(item => item.id)); } }) : null;

  /** @param {{ meaning: string }} item @param {string[]} more */
  const fits = (item, more) => !search || [item.meaning, ...more].some(text => text.toLowerCase().includes(search));
  const words = () => content.entries.filter(item => (search ? fits(item, [item.text, item.reading, item.romaji]) : item.level === level));
  const kanji = () => content.kanji.filter(item => (search ? search.includes(item.sign) || fits(item, [...item.on, ...item.kun]) : item.level === level));
  const sentences = () => content.sentences.filter(item => (search ? fits(item, [item.text, item.romaji]) : item.level === level));
  const now = () => (kind === 'words' ? words() : kind === 'kanji' ? kanji() : sentences());

  /** @param {import('./parts.js').Entry} word */
  const openWord = word => {
    const signs = content.kanji.filter(item => word.text.includes(item.sign));
    const examples = content.sentences.filter(item => item.text.includes(word.text)).slice(0, 3);
    const dialog = host.openDialog({ title: `${word.text} · ${word.meaning}`, content: [wordCard(desk, word), h('p', { class: 'small soft' }, t`Level ${word.level}`),
      signs.length ? h('div', { class: 'row' }, signs.map(item => h('button', { type: 'button', class: 'chip kn-chip', lang: 'ja', 'aria-label': `${item.sign}, ${item.meaning}`, on: { click: () => { dialog.close(); openKanji(item); } } }, item.sign))) : null,
      ...examples.map(item => sentenceLine(desk, item))] });
    desk.voice.say(word.text, word.sound);
  };
  /** @param {import('./parts.js').Kanji} one */
  const openKanji = one => {
    const dialog = host.openDialog({ title: `${one.sign} · ${one.meaning}`, className: 'large', content: [kanjiCard(desk, one, word => { dialog.close(); openWord(word); }), h('p', { class: 'small soft' }, t`Level ${one.level}`)] });
  };

  const draw = () => {
    if (search && !now().length) kind = words().length ? 'words' : kanji().length ? 'kanji' : sentences().length ? 'sentences' : kind;
    const found = now();
    for (const choice of [levels, kinds]) for (const item of choice.querySelectorAll('button')) item.setAttribute('aria-pressed', String(item.dataset.value === (choice === levels ? (search ? '' : level) : kind)));
    count.textContent = !found.length ? t('Nothing matches.') : kind === 'words' ? many(found.length, '{n} word', '{n} words') : kind === 'kanji' ? many(found.length, '{n} kanji', '{n} kanji') : many(found.length, '{n} sentence', '{n} sentences');
    if (send) send.disabled = !found.length;
    fill(place, kind === 'kanji' ? h('div', { class: 'kn-kanji-grid' }, kanji().map(one => h('button', { type: 'button', class: 'kn-tile', on: { click: () => openKanji(one) } }, h('span', { class: 'kn-sign', lang: 'ja' }, one.sign), h('span', { class: 'small' }, one.meaning))))
      : kind === 'sentences' ? h('div', { class: 'stack fill' }, sentences().map(item => sentenceLine(desk, item)))
        : h('ul', { class: 'kn-words' }, words().map(word => h('li', {}, sayButton(desk, word.text, t`Say ${word.romaji}`, word.sound), h('button', { type: 'button', class: 'kn-entry', on: { click: () => openWord(word) } }, h('span', { class: 'kn-word grow' }, ruby(host, word.ruby)), h('span', { class: 'kn-meaning' }, h('span', {}, word.romaji), h('span', { class: 'soft small' }, word.meaning)))))));
  };
  /** @param {string} label @param {[string, string][]} options @param {(value: string) => void} take */
  const choiceOf = (label, options, take) => h('div', { class: 'choice', role: 'group', 'aria-label': label }, options.map(([value, text]) => h('button', { type: 'button', data: { value }, 'aria-pressed': 'false', on: { click: () => { take(value); draw(); } } }, text)));
  const levels = choiceOf(t('Level'), content.levels.map(name => [name, name]), value => { level = value; search = field.value = ''; });
  const kinds = choiceOf(t('What to show'), [['words', t('Words')], ['kanji', t('Kanji')], ['sentences', t('Sentences')]], value => { kind = /** @type {typeof kind} */ (value); });
  const element = h('div', { class: 'stack fill' }, h('div', { class: 'search' }, host.icon('search'), field), h('div', { class: 'row kn-options' }, levels, kinds), h('div', { class: 'row row-apart' }, count, send), place,
    h('p', { class: 'small soft' }, t('N5 is for beginners, and N1 is the highest level of the usual exam. There is no official list for each level, so this is an estimate.')));
  return { element, show: wantedText => { if (wantedText) { search = field.value = wantedText.toLowerCase(); } draw(); }, hide: desk.voice.stop };
}
