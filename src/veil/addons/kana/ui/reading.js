/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Short sentences that only need characters which somebody knows.

import { many, t } from '../../kit/i18n.js';
import { openDetail } from './detail.js';
import { mixed } from './parts.js';

/** @param {import('./parts.js').Desk} desk @returns {import('./parts.js').View} */
export function createReading(desk) {
  const { host, voice } = desk;
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill kn-round' });
  let everything = false;
  /** The sentences that still come, in their order. @type {import('./parts.js').Phrase[]} */
  let line = [];
  let shown = false;

  const open = () => (everything ? desk.content.phrases : desk.content.phrases.filter(desk.knows));
  /** @param {boolean} right */
  const next = right => {
    const [now] = line;
    void host.attempt(() => (right && desk.knows(now) ? desk.answer(now.parts.map(id => ({ id, skill: 'read', right: true }))) : desk.practised(1, right)));
    line = right ? line.slice(1) : [...line.slice(1, 4), now, ...line.slice(4)];
    shown = false;
    draw(true);
  };

  const first = () => {
    const nearest = desk.content.phrases.map(phrase => ({ phrase, missing: phrase.parts.filter(id => !desk.reads(id)) })).sort((one, other) => one.missing.length - other.missing.length)[0];
    return h('div', { class: 'empty' }, host.icon('book-open'), h('h2', {}, t('Your first sentence is close')),
      h('p', { class: 'soft' }, t('Practise these characters until you know them. Then a sentence opens here.')),
      h('div', { class: 'row kn-steps' }, nearest.missing.map(id => h('button', { type: 'button', class: 'chip kn-chip', lang: 'ja', 'aria-label': `${desk.get(id).sign}, ${desk.get(id).romaji}`, on: { click: () => { void openDetail(desk, id); } } }, desk.get(id).sign))),
      h('div', { class: 'row kn-steps' }, button({ label: t('Practise'), icon: 'play', kind: 'primary', onClick: () => host.go('practise/read') }), button({ label: t('Show all sentences'), onClick: () => { everything = true; line = []; draw(true); } })));
  };

  const draw = (focus = false) => {
    const all = open();
    if (!all.length) { fill(element, first()); return; }
    line = line.filter(item => all.includes(item));
    if (!line.length) line = mixed(all);
    const [now] = line;
    const { latin, meaning } = desk.state.prefs;
    const complete = shown || (latin && meaning);
    const answer = button({ label: t('Show the answer'), icon: 'eye', kind: 'primary', onClick: () => { shown = true; draw(true); } });
    const good = button({ label: t('I could read it'), icon: 'check', kind: complete ? 'primary' : undefined, onClick: () => next(true) });
    /** @param {'latin' | 'meaning'} name @param {string} label */
    const toggle = (name, label) => host.switchField({ label, checked: desk.state.prefs[name], onChange: on => { void host.attempt(async () => { await desk.prefer({ [name]: on }); draw(); }); } }).element;
    fill(element,
      h('div', { class: 'card stack fill kn-sentence' }, h('p', { class: 'kn-face long', lang: 'ja' }, now.kana),
        h('p', { class: 'kn-hint', hidden: !latin && !shown }, now.romaji), h('p', { hidden: !meaning && !shown }, now.meaning),
        h('div', { class: 'row kn-steps' }, button({ label: t('Hear it'), icon: 'volume-2', onClick: () => voice.say(now.kana.replaceAll(' ', ''), now.sound) }), complete ? null : answer),
        h('div', { class: 'row kn-steps' }, good, button({ label: t('Not yet'), icon: 'repeat', onClick: () => next(false) }))),
      h('p', { class: 'small soft', role: 'status' }, everything ? many(all.length, '{n} sentence', '{n} sentences') : t`You can read ${all.length} of ${desk.content.phrases.length} sentences.`),
      h('div', { class: 'stack stack-tight fill' }, toggle('latin', t('Show the Latin letters')), toggle('meaning', t('Show the meaning')),
        host.switchField({ label: t('Only characters that I know'), checked: !everything, onChange: on => { everything = !on; line = []; draw(); } }).element));
    if (focus) (complete ? good : answer).focus({ preventScroll: true });
  };
  return { element, show: () => { line = []; shown = false; draw(true); }, hide: voice.stop };
}
