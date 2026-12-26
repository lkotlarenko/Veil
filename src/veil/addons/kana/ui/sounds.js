/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Questions about sounds and whole words: marks, joined characters, long and short, and words from other languages.

import { t, woven } from '../../kit/i18n.js';
import { mixed } from './parts.js';

/** The row that is the same without marks. ha has two that belong to it. @type {Record<string, string[]>} */
const FAMILY = { ga: ['ka'], za: ['sa'], da: ['ta'], ba: ['ha', 'pa'], pa: ['ha', 'ba'] };
const BIG = { ゃ: 'や', ゅ: 'ゆ', ょ: 'よ', ャ: 'ヤ', ュ: 'ユ', ョ: 'ヨ' };

/** The modes of this file, and whether somebody listens in every question. */
export const SOUND_MODES = ['marks', 'joined', 'length', 'loan'];

/**
 * What the questions need from a round.
 * @typedef {{
 *   put: (question: HTMLElement, answers: HTMLElement) => void,
 *   face: (text: string, ja?: string) => HTMLElement,
 *   choicesOf: (options: import('./drill.js').Choice[], chosen: (option: import('./drill.js').Choice) => void) => HTMLElement,
 *   settle: (result: import('./drill.js').Result) => void,
 * }} Kit
 */

/** @param {import('./parts.js').Desk} desk @param {Kit} kit */
export function createSounds(desk, { put, face, choicesOf, settle }) {
  const { host, voice } = desk;
  const { h, button } = host;

  /** @param {string} text @param {string} sound */
  const heard = (text, sound) => {
    voice.say(text, sound);
    return h('div', { class: 'kn-face' }, button({ label: t('Play it again'), icon: 'volume-2', onClick: () => voice.say(text, sound) }));
  };
  /** @param {string} sign */
  const ja = sign => h('span', { lang: 'ja', class: 'kn-word' }, sign);

  /** One character with marks or a small one behind it, by ear or by eye. @param {import('./parts.js').Kana} kana @param {'marks' | 'joined'} mode */
  const askSign = (kana, mode) => {
    const listening = Math.random() < 0.5;
    const near = desk.content.kana.filter(item => item.script === kana.script && item.romaji !== kana.romaji && item.id !== kana.id);
    /** @type {{ sign: string, romaji: string, id?: string }[]} */
    const wrong = mode === 'marks'
      ? [...near.filter(item => FAMILY[kana.row]?.includes(item.row) && item.column === kana.column), ...mixed(near.filter(item => item.group === 'voiced' && (item.column === kana.column || item.row === kana.row)))]
      // The same two characters in full size are two beats: きや is not きゃ.
      : [{ sign: kana.sign[0] + BIG[/** @type {keyof typeof BIG} */ (kana.sign[1])], romaji: `${desk.content.kana.find(item => item.sign === kana.sign[0])?.romaji || ''}${kana.romaji.at(-1) === 'a' ? 'ya' : kana.romaji.at(-1) === 'u' ? 'yu' : 'yo'}` },
        ...mixed(near.filter(item => item.group === 'joined' && (item.column === kana.column || item.row === kana.row)))];
    const options = [{ sign: kana.sign, romaji: kana.romaji, id: kana.id }, ...wrong.filter((item, at) => wrong.findIndex(other => other.romaji === item.romaji) === at).slice(0, 3)];
    put(h('div', { class: 'kn-ask' }, listening ? heard(kana.sign, kana.sign) : face(kana.sign, 'ja'), h('p', { class: 'soft' }, listening ? t('What do you hear?') : t('How does it sound?'))),
      choicesOf(mixed(options).map(item => ({ label: listening ? item.sign : item.romaji, right: item.id === kana.id, ja: listening, id: item.id })), option => {
        const other = option.id && !option.right ? option.id : undefined;
        settle({ right: option.right, ids: [kana.id], say: kana.sign, open: kana.id, answers: [{ id: kana.id, skill: listening ? 'listen' : 'read', right: option.right, ...(other ? { other } : {}) }],
          text: [...woven(t('{0} is {1}.'), ja(kana.sign), kana.romaji), ' ', h('span', { class: 'soft' }, kana.aid)] });
      }));
  };

  /** Two words that only differ in one beat. @param {number} at */
  const askLength = at => {
    const pair = desk.content.contrasts[at];
    const word = pair[Math.random() < 0.5 ? 0 : 1];
    put(h('div', { class: 'kn-ask' }, heard(word.kana, word.sound), h('p', { class: 'soft' }, t('Which word do you hear? Listen for a long sound or a short stop.'))),
      choicesOf(pair.map(item => ({ label: item.kana, right: item === word, ja: true })), option => {
        void host.attempt(() => desk.practised(1, option.right));
        settle({ right: option.right, ids: [String(at)], say: word.kana, sound: word.sound, compare: pair.map(item => ({ label: item.kana, say: item.kana, sound: item.sound })),
          text: pair.map(item => h('span', { class: 'kn-line-of' }, woven(t('{0} is {1}: {2}'), ja(item.kana), item.romaji, h('strong', {}, item.meaning)))) });
      }));
  };

  /** What a word from another language means. @param {import('./parts.js').Phrase} word */
  const askLoan = word => {
    const known = desk.knows(word);
    const wrong = mixed(desk.content.loanwords.filter(item => item.meaning !== word.meaning)).slice(0, 3);
    put(h('div', { class: 'kn-ask' }, h('p', { class: 'kn-face long', lang: 'ja' }, word.kana), known ? null : h('p', { class: 'kn-hint' }, word.romaji), h('p', { class: 'soft' }, t('Say it aloud. Which word is it?'))),
      choicesOf(mixed([word, ...wrong]).map(item => ({ label: item.meaning, right: item === word, ja: false })), option => {
        // Whoever read it without help has read all of its characters.
        const answers = option.right && known ? word.parts.map(id => ({ id, skill: 'read', right: true })) : [];
        if (!answers.length) void host.attempt(() => desk.practised(1, option.right));
        settle({ right: option.right, ids: [word.kana], say: word.kana, sound: word.sound, answers, text: woven(t('{0} is {1}: {2}'), ja(word.kana), word.romaji, h('strong', {}, word.meaning)) });
      }));
  };

  return {
    /** What a round of this mode chooses from. @param {string} mode @returns {{ id: string }[]} */
    pool: mode => {
      const scripts = desk.scripts();
      if (mode === 'marks') return desk.content.kana.filter(kana => kana.group === 'voiced' && scripts.includes(kana.script));
      if (mode === 'joined') return desk.content.kana.filter(kana => kana.group === 'joined' && scripts.includes(kana.script));
      if (mode === 'length') return desk.content.contrasts.map((_, at) => ({ id: String(at) }));
      const known = desk.content.loanwords.filter(desk.knows);
      // Without katakana, the short ones come with their sound below.
      return (known.length >= 5 ? known : desk.content.loanwords.filter(word => word.kana.length < 5)).map(word => ({ ...word, id: word.kana }));
    },
    /** @param {string} mode @param {string} id */
    ask: (mode, id) => {
      if (mode === 'length') askLength(Number(id));
      else if (mode === 'loan') askLoan(/** @type {import('./parts.js').Phrase} */ (desk.content.loanwords.find(word => word.kana === id)));
      else askSign(desk.get(id), mode === 'marks' ? 'marks' : 'joined');
    },
  };
}
