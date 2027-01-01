/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Makes sentences for a voice out of a text with Markdown, also while that text is still being written. Nobody wants to hear stars,
// brackets or addresses, so they become words or nothing.

import { t } from './i18n.js';

const MOST = 280; // Characters of one piece. Longer sentences are cut where somebody would breathe.
const LEAST = 24; // Shorter pieces wait for the next one, except the first: that one should be heard soon.
const FENCE = /^\s{0,3}(`{3,}|~{3,})/;
const TABLE = /^\s*\|.*\|?\s*$/;
const RULE = /^\s{0,3}(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,}|(?:=\s*){3,})$/;
/** Where a sentence ends: a sign, what closes it, and a space. Chinese and Japanese need no space. */
const END = /(?:[.!?…]+["'”’»)\]*_]*(?=\s)|[。！？]+[」』”）]*)/gu;
/** After these, a full stop ends nothing. */
const SHORT = /(?:^|[\s(])(?:\p{L}|\d{1,3}|mr|mrs|ms|dr|dra|prof|st|vs|etc|sr|sra|srta|no|nr|ca|approx|e\.g|i\.e|p\.ej|p\.\s?ex|z\.b|fig|vol|av|jr)\.$/iu;

/** The name of a website, which is all of an address that somebody can follow. @param {string} address */
function siteOf(address) {
  try { return new URL(address).hostname.replace(/^www\./, ''); } catch { return ''; }
}

/** One line without the signs of Markdown. @param {string} line */
export function spokenLine(line) {
  const heading = /^\s{0,3}#{1,6}\s/.test(line);
  const item = /^\s*(?:[-*+]|\d{1,9}[.)])\s+/.test(line);
  let text = line.replace(/^\s*(?:>\s?)+/, '').replace(/^\s{0,3}#{1,6}\s+/, '').replace(/\s+#+\s*$/, '')
    .replace(/^\s*[-*+]\s+(?:\[[ xX]\]\s+)?/, '').replace(/^\s*(\d{1,9})[.)]\s+/, '$1: ');
  text = text.replace(/!\[([^\]]*)\]\((?:[^()\s]|\([^()\s]*\))*(?:\s+"[^"]*")?\)/g, '$1').replace(/\[([^\]]+)\]\((?:[^()\s]|\([^()\s]*\))*(?:\s+"[^"]*")?\)/g, '$1')
    .replace(/\[\^?\d{1,3}\]/g, '').replace(/<(https?:\/\/[^>\s]+)>/gi, '$1')
    .replace(/https?:\/\/[^\s<>"'`]+/gi, address => { const end = /[.,;:!?)]+$/.exec(address)?.[0] || ''; return `${siteOf(address.slice(0, address.length - end.length))}${end}`; })
    .replace(/`+([^`]*)`+/g, '$1').replace(/<\/?[a-z][^<>]{0,200}>/gi, '')
    .replace(/(\*{1,3}|~~)(?=\S)([^*~]*?\S)\1/g, '$2').replace(/(^|[^\p{L}\p{N}])(_{1,3})(?=\S)([^_]*?\S)\2(?![\p{L}\p{N}])/gu, '$1$3').replace(/\*+|~~/g, '')
    .replace(/[\p{Extended_Pictographic}\u{1F1E6}-\u{1F1FF}\u{1F3FB}-\u{1F3FF}\uFE0F\u200D\u20E3]/gu, '').replace(/\\([\\`*_{}[\]()#+.!|>~-])/g, '$1').replace(/\s*[–—]\s*/g, ', ').replace(/\s+/g, ' ').trim();
  if (!/[\p{L}\p{N}]/u.test(text)) return '';
  // A voice only pauses where a sentence ends.
  if ((heading || item) && !/[.!?…:;,。！？]["'”’»)]*$/u.test(text)) text += '.';
  return text;
}

/** Cut a long sentence where somebody would breathe. @param {string} text @returns {string[]} */
function breaths(text) {
  const parts = [];
  let rest = text.trim();
  while (rest.length > MOST) {
    const piece = rest.slice(0, MOST);
    const at = [/[;:,、，](?=[^,;:、，]*$)/u, /\s(?=\S*$)/u].map(sign => piece.search(sign)).find(found => found > MOST / 3) ?? MOST - 1;
    parts.push(rest.slice(0, at + 1).trim());
    rest = rest.slice(at + 1).trim();
  }
  return rest ? [...parts, rest] : parts;
}

/**
 * Takes a text as it grows, and gives back whole sentences. ``end`` gives back the rest.
 * @returns {{ push: (more: string) => string[], end: () => string[] }}
 */
export function createSentences() {
  let raw = ''; // What belongs to no whole line yet.
  let fence = '';
  let table = false;
  let waiting = '';
  let any = false;

  /** @param {string} piece @param {boolean} [last] @returns {string[]} */
  const give = (piece, last = false) => {
    waiting = `${waiting} ${piece}`.trim();
    if (!waiting || (!last && any && waiting.length < LEAST)) return [];
    any = true;
    const found = breaths(waiting);
    waiting = '';
    return found;
  };
  /** The sentences at the start of a text, and what is left. @param {string} text @returns {[string[], string]} */
  const cut = text => {
    const found = [];
    let from = 0;
    for (const match of text.matchAll(END)) {
      const to = match.index + match[0].length;
      const piece = text.slice(from, to);
      if (match[0].startsWith('.') && match[0] !== '...' && SHORT.test(piece)) continue;
      found.push(piece.trim());
      from = to;
    }
    return [found, text.slice(from)];
  };
  /** A line that nothing is added to any more. @param {string} line @returns {string[]} */
  const whole = line => {
    const mark = FENCE.exec(line)?.[1] || '';
    if (fence) { if (mark.startsWith(fence) && line.trim() === mark) fence = ''; return []; }
    if (mark) { fence = mark; return [...give('', true), ...give(t('There is a piece of code here.'), true)]; }
    if (TABLE.test(line)) { const first = !table; table = true; return first ? [...give('', true), ...give(t('There is a table here.'), true)] : []; }
    table = false;
    if (!line.trim() || RULE.test(line)) return give('', true);
    // A line in the middle of a paragraph ends no sentence, but a heading or the next point of a list does.
    const before = /^\s*(?:#{1,6}|[-*+]|\d{1,9}[.)]|>)\s/.test(line) ? give('', true) : [];
    const [pieces, rest] = cut(`${spokenLine(line)} `);
    const found = [...before, ...pieces.flatMap(piece => give(piece))];
    waiting = `${waiting} ${rest}`.trim();
    return found;
  };
  /** Whether the line that grows may already be said in parts. Its signs must be closed, and it must not become something else. */
  const open = () => {
    if (fence || /^\s*(?:[|`~>#]|[-*+_=]\s*$|\d{1,9}[.)]?\s*$)/.test(raw)) return true;
    return (raw.split('`').length - 1) % 2 === 1 || (raw.split('**').length - 1) % 2 === 1 || (raw.split('[').length - 1) !== (raw.split(']').length - 1) || /\]\([^)]*$/.test(raw) || /https?:\/\/\S*$/i.test(raw);
  };
  return {
    push: more => {
      raw += more;
      const lines = raw.split('\n');
      raw = lines.pop() || '';
      const found = lines.flatMap(whole);
      if (!raw.trim() || open()) return found;
      const [pieces, rest] = cut(raw);
      if (!pieces.length) return found;
      raw = rest;
      table = false;
      return [...found, ...pieces.flatMap(piece => give(spokenLine(piece)))];
    },
    end: () => { const found = raw ? whole(raw) : []; raw = ''; fence = ''; table = false; return [...found, ...give('', true)]; },
  };
}

/** All sentences of a finished text. @param {string} text @returns {string[]} */
export function sentencesOf(text) { const parts = createSentences(); return [...parts.push(text), ...parts.end()]; }

const COMMON = {
  en: 'the and is are you that it this with for not have what of to was', es: 'el los las que es una por con para está no del como más pero y', pt: 'o os as que é uma por com para está não do da como mais mas você e',
  fr: 'le les des est une pour avec dans pas que vous sur et il elle', it: 'il che è una per con non sono della di gli come più e',
};
/** Signs that only some of these languages have, which say more than a word. @type {[string, RegExp][]} */
const SIGNS = [['es', /[ñ¿¡]/g], ['pt', /[ãõç]/g], ['fr', /[èêçœ]|qu'|l'|d'/g], ['it', /[ìò]|\bè\b/g]];

/** Which language a text is written in. Only needed to choose a voice, so a guess is enough. @param {string} text @param {string} usual @returns {string} such as "pt" */
export function languageOf(text, usual) {
  const start = text.slice(0, 1500).toLowerCase();
  const count = (/** @type {RegExp} */ sign) => (start.match(sign) || []).length;
  if (count(/[\u3040-\u30ff]/g) > 3) return 'ja';
  if (count(/[\u4e00-\u9fff]/g) > 5) return 'zh';
  if (count(/[\u0900-\u097f]/g) > 5) return 'hi';
  if (count(/[\u0400-\u04ff]/g) > 5) return 'ru';
  const words = start.split(/[^\p{L}']+/u);
  const points = Object.entries(COMMON).map(([language, common]) => {
    const known = new Set(common.split(' '));
    return { language, points: words.filter(word => known.has(word)).length + 2 * count(SIGNS.find(([name]) => name === language)?.[1] || /(?!)/g) + (usual.startsWith(language) ? 1 : 0) };
  }).sort((one, other) => other.points - one.points);
  return points[0].points >= 3 && points[0].points > points[1].points ? points[0].language : usual.split('-')[0];
}
