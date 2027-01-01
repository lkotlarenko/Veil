/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A place to try out how sentences are made: what particles do, and how verbs and adjectives change.

import { t } from '../../kit/i18n.js';
import { createChoices } from './answers.js';
import { sayButton } from './detail.js';
import { pointCard } from './known.js';
import { mixed } from './parts.js';
import { ruby } from './ruby.js';

/** @param {import('./parts.js').Desk} desk @param {{ practise: (items: string[]) => void }} page @returns {import('./parts.js').View} */
export function createGrammar(desk, page) {
  const { host, content } = desk;
  const { h, fill, button } = host;
  const sentences = new Map(content.sentences.map(item => [item.id, item]));
  let level = content.levels[0];
  let word = content.conjugation.words[0];
  const rules = h('div', { class: 'stack fill' });
  const table = h('div', { class: 'stack fill' });
  const quiz = h('div', { class: 'stack fill' });

  const drawRules = () => {
    const points = content.points.filter(point => point.level === level);
    fill(rules, h('div', {}, button({ label: t`Practise the rules of ${level}`, icon: 'play', kind: 'primary', onClick: () => page.practise(points.map(point => point.id)) })),
      points.map(point => h('details', { class: 'kn-rule' }, h('summary', {}, point.name), pointCard(desk, { ...point, name: '' }, sentences))));
    for (const title of rules.querySelectorAll('details h2')) title.remove();
  };

  const drawTable = () => {
    const { forms, groups } = content.conjugation;
    fill(table, h('p', { class: 'row' }, h('span', { class: 'kn-romaji' }, ruby(host, word.ruby)), h('span', {}, word.meaning)), h('p', { class: 'kn-aid' }, host.icon('lightbulb'), h('span', {}, groups[word.group])),
      h('ul', { class: 'kn-forms' }, forms.filter(form => word.forms[form.id]).map(form => {
        const made = word.forms[form.id];
        return h('li', {}, h('div', { class: 'grow' }, h('strong', {}, form.name), h('p', { class: 'small soft' }, form.text)), h('div', { class: 'kn-made' }, h('span', { class: 'kn-word' }, ruby(host, made.ruby)), h('span', { class: 'small soft' }, made.romaji)), sayButton(desk, made.reading, t`Say ${made.romaji}`));
      })));
  };

  const ask = () => {
    const { words, forms } = content.conjugation;
    const now = words[Math.floor(Math.random() * words.length)];
    const own = mixed(forms.filter(form => now.forms[form.id] && form.id !== 'plain'));
    const right = own[0];
    /** Two forms can look the same. @type {Map<string, string>} */
    const offered = new Map([[now.forms[right.id].ruby, right.id]]);
    for (const form of own) if (offered.size < 4 && !offered.has(now.forms[form.id].ruby)) offered.set(now.forms[form.id].ruby, form.id);
    const place = h('div');
    const made = createChoices(host, mixed([...offered]).map(([text, id]) => ({ label: now.forms[id].reading, ruby: text, right: id === right.id, ja: true })), option => {
      void host.attempt(() => desk.practised(1, option.right));
      const answer = now.forms[right.id];
      desk.voice.say(answer.reading);
      const next = button({ label: t('Next'), icon: 'arrow-right', kind: 'primary', onClick: ask });
      fill(place, h('div', { class: `kn-result ${option.right ? 'right' : 'wrong'}` }, h('p', { class: 'row', role: 'status' }, host.icon(option.right ? 'circle-check' : 'x'), h('strong', {}, option.right ? t('Right') : t('Not quite')), h('span', { class: 'kn-word' }, ruby(host, answer.ruby)), h('span', { class: 'soft' }, answer.romaji)),
        h('p', { class: 'small soft' }, content.conjugation.groups[now.group]), h('div', { class: 'row' }, next)));
      next.focus({ preventScroll: true });
    });
    fill(quiz, h('div', { class: 'kn-ask' }, h('p', { class: 'kn-hint' }, ruby(host, now.ruby), ` · ${now.meaning}`), h('p', {}, h('strong', {}, right.name)), h('p', { class: 'small soft' }, right.text)), made.element, place);
    if (quiz.contains(document.activeElement) || document.activeElement === document.body) /** @type {HTMLElement | null} */ (made.element.querySelector('button'))?.focus({ preventScroll: true });
  };

  const element = h('div', { class: 'stack fill' },
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Particles and patterns')), h('p', { class: 'soft' }, t('Each rule comes with sentences. The marked part is what the rule is about.')),
      host.choiceField({ label: t('Level'), options: content.levels.map(name => /** @type {[string, string]} */ ([name, name])), value: level, onChange: value => { level = value; drawRules(); } }), rules),
    h('section', { class: 'card stack fill' }, h('h2', {}, t('How words change')), h('p', { class: 'soft' }, t('Choose a word and see all of its forms.')),
      h('div', { class: 'row', role: 'group', 'aria-label': t('Choose a word') }, content.conjugation.words.map(item => h('button', { type: 'button', class: `chip kn-chip ${item === word ? 'chosen' : ''}`, lang: 'ja', 'aria-pressed': String(item === word), on: { click: (/** @type {Event} */ event) => {
        word = item;
        const chip = /** @type {HTMLElement} */ (event.currentTarget);
        for (const other of /** @type {HTMLElement} */ (chip.parentElement).children) { other.classList.toggle('chosen', other === chip); other.setAttribute('aria-pressed', String(other === chip)); }
        drawTable();
      } } }, item.id))), table),
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Which form is it?')), quiz));
  return { element, show: () => { drawRules(); drawTable(); ask(); }, hide: desk.voice.stop };
}
