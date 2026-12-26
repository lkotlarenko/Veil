/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What all parts of Kana share: the content, what somebody knows, and which question comes next.

import { many, t } from '../../kit/i18n.js';
import { createVoice } from './voice.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ id: string, sign: string, romaji: string, answers: string[], script: 'h' | 'k', group: string, row: string, column: number, sound: string, aid: string, twin: string }} Kana
 * @typedef {{ kana: string, romaji: string, meaning: string, parts: string[] }} Word
 * @typedef {{ kana: string, sound: string, romaji: string, meaning: string, parts: string[] }} Phrase
 * @typedef {{ groups: { id: string, name: string, text: string }[], kana: Kana[], words: Word[], pairs: { ids: string[], text: string }[], phrases: Phrase[], loanwords: Phrase[], contrasts: Phrase[][] }} Content
 * @typedef {{ seen: number, correct: number, last: number, score: number, skills: Record<string, number> }} Known
 * @typedef {{ path: 'guided' | 'free', script: 'h' | 'k' | 'hk', rows: string[], length: number, outline: boolean, typing: boolean, latin: boolean, meaning: boolean, keep: boolean }} Prefs
 * @typedef {{ progress: Record<string, Known>, weakest: string[], mixups: { id: string, other: string, times: number }[], reviews: { due: string[], next: number | null }, speed: { best: number, today: number }, prefs: Prefs, keepers: { id: string, name: string }[] }} State
 * @typedef {{ id: string, script: 'h' | 'k', group: string, kana: Kana[] }} Row
 * @typedef {ReturnType<typeof createDesk>} Desk
 * @typedef {{ element: HTMLElement, show: (rest: string) => void | Promise<unknown>, hide?: () => void, changed?: () => void }} View
 */

export const SCRIPTS = { h: t('Hiragana'), k: t('Katakana') };
/** The same numbers as in ``progress.py``. */
const KNOWN = 0.5;
const STRONG = 0.8;
export const LEVELS = [t('Not practised yet'), t('Learning'), t('Known'), t('Strong')];

/** @param {number} count */
export const characters = count => many(count, '{n} character', '{n} characters');

/** @template T @param {T[]} list @returns {T[]} */
export function mixed(list) {
  const out = [...list];
  for (let index = out.length - 1; index > 0; index -= 1) {
    const other = Math.floor(Math.random() * (index + 1));
    [out[index], out[other]] = [out[other], out[index]];
  }
  return out;
}

/**
 * Everything that is known about the characters and the person who learns them.
 * @param {Host} host @param {Content} content @param {State} state
 */
export function createDesk(host, content, state) {
  /** @type {Map<string, Kana>} */
  const kana = new Map(content.kana.map(item => [item.id, item]));
  /** @type {Row[]} */
  const rows = [];
  for (const item of content.kana) {
    const id = `${item.script}-${item.row}`;
    if (rows.at(-1)?.id !== id) rows.push({ id, script: item.script, group: item.group, kana: [] });
    rows[rows.length - 1].kana.push(item);
  }
  /** @param {Row} row */
  const learned = row => row.kana.every(item => (desk.state.progress[item.id]?.skills.read || 0) >= KNOWN);

  let asked = 0;
  let used = 0;
  /** Take over an answer, unless one to a later question was faster. @param {Promise<any>} answer */
  const use = async answer => {
    const mine = asked += 1;
    const next = await answer;
    if (mine > used) { used = mine; desk.state = next; }
  };
  /** Whether somebody can read a character. @param {string} id */
  const reads = id => (desk.state.progress[id]?.skills.read || 0) >= KNOWN;
  const desk = {
    host, content, kana, rows, state, voice: createVoice(host), reads,
    /** Whether somebody can read all characters of a word or sentence. @param {{ parts: string[] }} item */
    knows: item => item.parts.every(reads),
    /** @param {string} id */
    get: id => /** @type {Kana} */ (kana.get(id)),
    /** @param {string} id */
    row: id => rows.find(row => row.id === id),
    /** 0 is new, 3 is strong. @param {string} id */
    level: id => {
      const known = desk.state.progress[id];
      return !known ? 0 : known.score >= STRONG ? 3 : known.score >= KNOWN ? 2 : 1;
    },
    learned,
    /** The rows of a script that are open on the guided path. Each opens the next one. @param {'h' | 'k'} script */
    open: script => {
      const own = rows.filter(row => row.script === script);
      const next = own.findIndex(row => !learned(row));
      return next < 0 ? own : own.slice(0, next + 1);
    },
    /** The row to learn next, or nothing if all are known. @param {'h' | 'k'} script */
    next: script => rows.find(row => row.script === script && !learned(row)),
    /** The scripts that somebody learns now. @returns {('h' | 'k')[]} */
    scripts: () => /** @type {('h' | 'k')[]} */ ([...desk.state.prefs.script]),
    /** The rows to practise. @returns {Row[]} */
    chosen: () => {
      if (desk.state.prefs.path === 'guided') return desk.scripts().flatMap(desk.open);
      const own = rows.filter(row => desk.state.prefs.rows.includes(row.id));
      return own.length ? own : [rows[0]];
    },
    /** Words that only need characters which somebody knows. */
    readable: () => content.words.filter(word => word.parts.every(reads)),
    /** What people mix up with a character. @param {string} id @returns {string[]} */
    lookalikes: id => [...new Set([
      ...desk.state.mixups.filter(item => item.id === id).map(item => item.other),
      ...content.pairs.filter(pair => pair.ids.includes(id)).flatMap(pair => pair.ids),
    ])].filter(other => other !== id),
    /** @param {Partial<Prefs>} prefs */
    prefer: prefs => use(host.api('prefs', { prefs })),
    reload: () => use(host.api('state')),
    /** @param {{ id: string, skill: string, right: boolean, other?: string }[]} answers */
    answer: answers => use(host.api('answer', { answers })),
    /** Count questions that are not about single characters. @param {number} answers @param {number | boolean} right @param {number} [speed] */
    practised: (answers, right, speed = 0) => use(host.api('practised', { answers, right: Number(right), speed })),
    reset: () => use(host.api('reset', {})),
  };
  return desk;
}

/**
 * Choose the next one: what is new or weak comes more often, and nothing comes twice in a row.
 * @template {{ id: string }} T
 * @param {T[]} items @param {(id: string) => number} score between 0 and 1 @param {string[]} last the newest ones
 */
export function pick(items, score, last) {
  const away = Math.min(3, items.length - 1);
  const free = items.filter(item => !last.slice(0, away).includes(item.id));
  const weights = free.map(item => 0.15 + (1 - score(item.id)) ** 1.5);
  let place = Math.random() * weights.reduce((sum, weight) => sum + weight, 0);
  return free.find((_, index) => { place -= weights[index]; return place <= 0; }) || free[free.length - 1];
}
