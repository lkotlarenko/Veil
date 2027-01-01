/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Typing Japanese in Latin letters, as on a Japanese keyboard. The letters turn into characters while somebody types.

import { many, t } from '../../kit/i18n.js';
import { mixed } from './parts.js';

const WORDS = 10;

/** Cut a word into what is typed as one. @param {string} text @param {Map<string, string[]>} signs @returns {string[]} */
export function cut(text, signs) {
  /** @type {string[]} */
  const parts = [];
  for (const sign of text) { if (parts.length && signs.has(parts[parts.length - 1] + sign)) parts[parts.length - 1] += sign; else parts.push(sign); }
  return parts;
}

/**
 * Compare what somebody typed with a word. Every usual way to write a character counts, and so do Japanese keyboards.
 * @param {string} typed @param {string[]} parts @param {Map<string, string[]>} signs the characters with their spellings
 * @returns {{ fits: boolean, done: number, rest: string }} how many parts are complete, and the letters behind them
 */
export function follow(typed, parts, signs) {
  /** @param {number} at @returns {string[]} */
  const ways = at => {
    const part = parts[at];
    const after = signs.get(parts[at + 1]) || [];
    if (part === 'っ' || part === 'ッ') return [...new Set(after.map(way => way[0])), 'xtu', 'ltu', part];
    if (part === 'ー') return ['-', signs.get(parts[at - 1])?.[0].at(-1) || '-', part];
    if (part === 'ん' || part === 'ン') return ['nn', "n'", 'xn', part, ...(after.some(way => /^[aiueoyn]/.test(way)) ? [] : ['n'])];
    return [...(signs.get(part) || []), part];
  };
  /** @param {number} at @param {string} text @returns {{ fits: boolean, done: number, rest: string }} */
  const walk = (at, text) => {
    if (!text) return { fits: true, done: at, rest: '' };
    if (at >= parts.length) return { fits: false, done: at, rest: text };
    let best = { fits: false, done: at, rest: text };
    for (const way of ways(at)) {
      if (text.startsWith(way)) {
        const found = walk(at + 1, text.slice(way.length));
        if (found.fits && (!best.fits || found.done > best.done)) best = found;
      } else if (way.startsWith(text) && !best.fits) best = { fits: true, done: at, rest: text };
    }
    return best;
  };
  return walk(0, typed);
}

/** @param {import('./parts.js').Desk} desk @returns {import('./parts.js').View} */
export function createTyping(desk) {
  const { host, voice } = desk;
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill kn-round' });
  const signs = new Map(desk.content.kana.map(kana => [kana.sign, kana.answers]));

  const start = () => {
    const known = [...desk.readable(), ...desk.content.loanwords.filter(desk.knows)];
    const enough = known.length >= WORDS;
    const words = mixed(enough ? known : desk.content.words.filter(word => word.kana.length < 5)).slice(0, WORDS);
    let at = 0;
    let begin = 0;
    let wrong = 0;
    let clean = 0;
    let signsTyped = 0;
    let slipped = false;
    /** @type {string[]} */
    let parts = [];
    let good = '';
    const bar = h('progress', { class: 'progress', max: WORDS, value: 0, 'aria-label': t('Your round') });
    const count = h('span', { class: 'small soft', role: 'status' });
    const word = h('p', { class: 'kn-face long kn-typed', lang: 'ja' });
    const hint = h('p', { class: 'kn-hint' });
    const said = h('p', { class: 'small soft kn-say', role: 'status' });
    const { input, element: field } = host.textField({ label: t('Type it in Latin letters'), maxLength: 60, enterKeyHint: 'next' });
    input.autocapitalize = 'none';
    input.spellcheck = false;

    const draw = () => {
      const { done, rest } = follow(good, parts, signs);
      fill(word, parts.map((part, index) => h('span', { class: index < done ? 'done' : index === done && rest ? 'now' : '' }, part)));
    };
    const next = () => {
      const item = words[at];
      parts = cut(item.kana, signs);
      good = '';
      slipped = false;
      input.value = '';
      fill(hint, desk.state.prefs.latin || !enough ? item.romaji : '');
      count.textContent = t`${at + 1} of ${words.length}`;
      bar.value = at;
      draw();
    };
    input.addEventListener('input', event => {
      if (/** @type {InputEvent} */ (event).isComposing) return;
      const text = input.value.toLowerCase().replaceAll(/\s/g, '');
      const found = follow(text, parts, signs);
      if (!found.fits) {
        // What was right stays, so that one slip does not cost the whole word.
        wrong += 1;
        slipped = true;
        input.value = good;
        said.textContent = t('Not that letter.');
        return;
      }
      begin ||= performance.now();
      said.textContent = '';
      good = text;
      draw();
      if (found.done < parts.length || found.rest) return;
      signsTyped += parts.length;
      if (!slipped) clean += 1;
      at += 1;
      if (at < words.length) next(); else finish();
    });
    const finish = () => {
      const speed = Math.min(2000, Math.round(signsTyped / Math.max(1, performance.now() - begin) * 60000 * 10) / 10);
      const before = desk.state.speed.best;
      void host.attempt(() => desk.practised(words.length, clean, speed));
      const again = button({ label: t('One more round'), icon: 'repeat', kind: 'primary', onClick: start });
      fill(element, h('div', { class: 'empty' }, host.icon(speed > before ? 'sparkles' : 'circle-check'), h('h2', { tabIndex: -1 }, many(Math.round(speed), '{n} character in a minute', '{n} characters in a minute')),
        h('p', { class: 'soft' }, speed > before && before ? t`That is your fastest round. Before, it was ${Math.round(before)}.` : before ? t`Your fastest round: ${Math.round(before)}.` : t('From now on, Veil remembers your fastest round.')),
        h('p', {}, wrong ? many(wrong, '{n} letter was wrong.', '{n} letters were wrong.') : t('Not a single wrong letter.')),
        h('div', { class: 'row kn-steps' }, again, button({ label: t('Done'), onClick: () => host.go('training') }))));
      again.focus();
    };
    fill(element, h('div', { class: 'row kn-head' }, h('div', { class: 'grow' }, bar), count), h('div', { class: 'kn-ask' }, word, hint), field, said,
      host.switchField({ label: t('Show the Latin letters'), checked: desk.state.prefs.latin, onChange: on => { void host.attempt(async () => { await desk.prefer({ latin: on }); fill(hint, on || !enough ? words[at].romaji : ''); input.focus(); }); } }).element,
      h('p', { class: 'small soft' }, enough ? t('There is no hurry: the time begins with your first letter, and nothing ends by itself.') : t('These are short words. As soon as you can read ten words, you get your own. There is no hurry: nothing ends by itself.')));
    next();
    input.focus({ preventScroll: true });
  };
  return { element, show: start, hide: voice.stop };
}
