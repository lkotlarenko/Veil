/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Every text of the addon next to its translations.

import { LANGUAGE, number, t } from '../../kit/i18n.js';

const PAUSE = 700;

/** @param {import('./desk.js').Desk} desk @returns {import('./desk.js').View} */
export function createWords(desk) {
  const { host } = desk;
  const { h, fill } = host;
  const names = new Intl.DisplayNames([LANGUAGE], { type: 'language' });
  const list = h('ul', { class: 'mk-words' });
  const count = h('p', { class: 'soft', role: 'status' });
  let missing = false;
  const only = host.switchField({ label: t('Only show what is missing'), checked: false, onChange: on => { missing = on; draw(); } });
  const element = h('div', { class: 'stack fill' }, h('p', { class: 'soft' }, t('People use Veil in several languages. Where a translation is missing, they see your own words.')), count, only.element, list);

  /** @param {'page' | 'program'} part @param {string} text @param {string} language */
  const has = (part, text, language) => { const found = desk.project().words.languages[language]?.[part]?.[text]; return typeof found === 'object' ? found?.other : found; };
  const tell = () => {
    const { texts, languages } = desk.project().words;
    fill(count, Object.keys(languages).map(language => `${names.of(language)}: ${number(texts.filter(({ part, text }) => has(part, text, language)).length)}/${number(texts.length)}`).join(' · '));
  };
  function draw() {
    const { texts, languages, problem } = desk.project().words;
    const all = Object.keys(languages);
    if (problem) { fill(list, h('li', { class: 'problem' }, problem)); return; }
    tell();
    const shown = missing ? texts.filter(({ part, text }) => all.some(language => !has(part, text, language))) : texts;
    fill(list, shown.map(({ part, text }) => h('li', { class: 'card stack fill' }, h('p', { class: 'any-name' }, text), h('div', { class: 'mk-pair' }, all.map(language => {
      const label = names.of(language) || language;
      const field = host.textField({ label, value: has(part, text, language) || '', maxLength: 20000, multiline: text.length > 80, lang: language, 'aria-label': `${label}: ${text.slice(0, 80)}` });
      let timer = 0;
      const save = () => { clearTimeout(timer); timer = 0; void desk.send('words', { language, part, text, value: field.input.value.trim() }).then(tell); };
      field.input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(save, PAUSE); });
      field.input.addEventListener('change', () => { if (timer) save(); });
      return field.element;
    })))));
    if (!shown.length) fill(list, h('li', { class: 'empty' }, t('Everything is translated.')));
  }
  return { element, show: draw };
}
