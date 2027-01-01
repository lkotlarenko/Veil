/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Short texts from N5 to N1. Readings, Latin letters and the translation can be shown or hidden.

import { t } from '../../kit/i18n.js';
import { sentenceLine } from './known.js';
import { sendThings } from './send.js';

/** @param {import('./parts.js').Desk} desk @returns {import('./parts.js').View} */
export function createTexts(desk) {
  const { host, content } = desk;
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill' });
  const sentences = new Map(content.sentences.map(item => [item.id, item]));
  let chosen = '';

  const list = () => {
    fill(element, h('p', { class: 'soft' }, t('Short texts, from your first week to the highest level. Hide what you do not need any more.')),
      content.levels.map(level => h('section', { class: 'stack fill' }, h('h2', {}, level), h('div', { class: 'presets' }, content.texts.filter(text => text.level === level).map(text => h('button', { type: 'button', class: 'preset kn-mode', data: { text: text.id }, on: { click: () => host.go(`texts/${text.id.slice(2)}`) } }, host.icon('book-open'),
        h('span', { class: 'stack stack-tight' }, h('strong', {}, text.name), h('span', { class: 'small soft', lang: 'ja' }, sentences.get(text.sentences[0])?.text))))))));
  };

  const one = () => {
    const text = /** @type {import('./parts.js').Passage} */ (content.texts.find(item => item.id === chosen));
    const lines = text.sentences.map(id => /** @type {import('./parts.js').Sentence} */ (sentences.get(id)));
    const place = h('article', { class: 'card stack fill kn-text' }, h('h2', {}, text.name), lines.map(line => sentenceLine(desk, line, true)));
    const look = () => {
      const { furigana, latin, meaning } = desk.state.prefs;
      place.classList.toggle('no-furigana', !furigana);
      place.classList.toggle('no-latin', !latin);
      place.classList.toggle('no-translation', !meaning);
    };
    /** @param {'furigana' | 'latin' | 'meaning'} name @param {string} label @param {string} [help] */
    const toggle = (name, label, help) => host.switchField({ label, help, checked: desk.state.prefs[name], onChange: on => { void host.attempt(async () => { await desk.prefer({ [name]: on }); look(); }); } }).element;
    const lesson = content.units.flatMap(unit => unit.lessons).find(item => item.items.includes(text.id));
    look();
    fill(element, place, h('div', { class: 'row' },
      button({ label: t('Hear all of it'), icon: 'volume-2', onClick: () => desk.voice.say(lines.map(line => line.text).join('。'), lines.map(line => line.sound).join('。')) }),
      lesson ? button({ label: t('Answer questions about it'), icon: 'play', kind: 'primary', onClick: () => host.go(`lesson/${lesson.id}`) }) : null,
      desk.state.keepers.length ? button({ label: t`Add to ${desk.state.keepers[0].name}`, icon: 'layers', onClick: () => { void sendThings(desk, text.sentences); } }) : null),
    h('div', { class: 'stack stack-tight fill' }, toggle('furigana', t('Show the readings'), t('The small characters above the kanji, called furigana.')), toggle('latin', t('Show the Latin letters')), toggle('meaning', t('Show the translation'))));
  };
  return { element, show: rest => {
    chosen = content.texts.some(text => text.id === `t:${rest}`) ? `t:${rest}` : '';
    if (chosen) one(); else list();
  }, hide: desk.voice.stop };
}
