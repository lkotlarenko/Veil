/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Which questions a lesson asks about characters, words, kanji and sentences, and what they look like.

import { t, woven } from '../../kit/i18n.js';
import { createChoices, createField, createTiles, plain } from './answers.js';
import { createDrawing } from './draw.js';
import { mixed, SCRIPTS } from './parts.js';
import { ruby, written } from './ruby.js';
import { cut, follow } from './typing.js';

/**
 * ``way`` is what somebody has to do. ``means`` asks for the meaning, ``find`` for the word, ``sounds`` for the reading.
 * @typedef {'means' | 'find' | 'sounds' | 'type' | 'listen' | 'draw' | 'gap' | 'order'} Way
 * @typedef {{ item: string, way: Way, again?: number }} Question
 * @typedef {{ right: boolean, text: import('../../../web/static/kit/dom.js').Child[], say: string, sound: string, other?: string }} Verdict
 * @typedef {{ ask: HTMLElement, answers: HTMLElement, choose?: (index: number) => void, say?: () => void }} Shown
 */

const OFFERED = 4;
/** Behind these, the order of the parts of a short sentence is free. */
const ENDS = ['は', 'が', 'を', 'に', 'で', 'へ', 'と', 'も'];

/** Cut a list into parts. @template T @param {T[]} list @param {number} size @returns {T[][]} */
export const chunks = (list, size) => Array.from({ length: Math.ceil(list.length / size) }, (_, at) => list.slice(at * size, (at + 1) * size));

/**
 * Whether these pieces make the sentence. In the short ones of beginners, parts such as the time and the place may trade places.
 * @param {string[]} given @param {import('./parts.js').Sentence} sentence
 */
export function inOrder(given, sentence) {
  if (given.join('_') === sentence.pieces.join('_')) return true;
  if (sentence.level !== 'N5') return false;
  /** @param {string[]} pieces */
  const parts = pieces => {
    const found = [''];
    for (const piece of pieces) { found[found.length - 1] += `_${piece}`; if (ENDS.includes(piece)) found.push(''); }
    return found;
  };
  const wanted = parts(sentence.pieces);
  const mine = parts(given);
  return mine.at(-1) === wanted.at(-1) && [...mine].sort().join('|') === [...wanted].sort().join('|');
}

/** @param {import('./parts.js').Desk} desk */
export function createQuestions(desk) {
  const { host, content, voice } = desk;
  const { h, button } = host;
  const signs = new Map(content.kana.map(kana => [kana.sign, kana.answers]));
  const entries = new Map(content.entries.map(item => [item.id, item]));
  const kanji = new Map(content.kanji.map(item => [item.id, item]));
  const sentences = new Map(content.sentences.map(item => [item.id, item]));
  const points = new Map(content.points.map(item => [item.id, item]));
  const texts = new Map(content.texts.map(item => [item.id, item]));
  const pairs = new Map(content.contrasts.flatMap(pair => pair.map((word, at) => /** @type {const} */ ([word.kana, pair[1 - at]]))));
  const sounds = new Map([...content.loanwords, ...content.contrasts.flat()].map(word => [word.kana, word]));
  /** A word of the path, or one that is only a sound. @param {string} id @returns {{ ruby: string, text: string, reading: string, sound: string, romaji: string, meaning: string, level: string } | undefined} */
  const wordOf = id => {
    const sound = sounds.get(id.replace(/^x:/, ''));
    return entries.get(id) || (sound && { ruby: sound.kana, text: sound.kana, reading: sound.kana, sound: sound.sound, romaji: sound.romaji, meaning: sound.meaning, level: '' });
  };

  /** The ways to ask about something, from easy to hard. @param {string} id @param {boolean} deaf @returns {Way[]} */
  const waysOf = (id, deaf) => {
    /** @type {Way[]} */
    const ways = desk.kana.has(id) ? ['sounds', 'find', 'listen', ...(desk.get(id).sign.length === 1 ? [/** @type {const} */ ('draw')] : []), 'type']
      : kanji.has(id) ? ['means', 'find', 'sounds']
        : sentences.has(id) ? [.../** @type {Way[]} */ (/** @type {import('./parts.js').Sentence} */ (sentences.get(id)).gap >= 0 ? ['gap'] : ['means']), 'order', 'listen']
          : pairs.has(id.replace(/^x:/, '')) ? ['listen', 'means'] : ['means', 'find', 'listen', 'type'];
    return deaf ? ways.filter(way => way !== 'listen') : ways;
  };

  /** What can be asked about: the sentences of a rule or of a text instead of the rule itself. @param {string[]} items */
  const asked = items => items.flatMap(id => points.get(id)?.sentences || texts.get(id)?.sentences || [id]);

  /** @template T @param {T} right @param {T[]} pool @param {(item: T) => string} label */
  const offer = (right, pool, label) => {
    const found = new Map([[label(right), right]]);
    for (const item of mixed(pool)) if (found.size < OFFERED && !found.has(label(item))) found.set(label(item), item);
    return mixed([...found.values()]);
  };

  /** @param {Node | string} child @param {string} hint @param {boolean} [latin] */
  const askOf = (child, hint, latin = false) => h('div', { class: 'kn-ask' }, h('div', { class: `kn-face ${latin ? 'latin' : 'long'}` }, child), h('p', { class: 'soft' }, hint));
  /** @param {() => void} play */
  const loud = play => h('div', { class: 'kn-ask' }, h('div', { class: 'kn-face' }, button({ label: t('Play it again'), icon: 'volume-2', onClick: play })), h('p', { class: 'soft' }, t('What do you hear?')));
  /** Whether a text, typed in Latin letters or in kana, is this word. @param {string} text @param {string} wanted */
  const typedRight = (text, wanted) => {
    const parts = cut(wanted, signs);
    const found = follow(plain(text), parts, signs);
    return found.fits && !found.rest && found.done === parts.length;
  };
  /** @param {string} id @param {string} text @param {string} say @param {string} sound @param {string} meaning */
  const told = (id, text, say, sound, meaning) => (/** @type {boolean} */ right, /** @type {string} */ other = '') => /** @type {Verdict} */ ({
    right, say, sound, other, text: [h('span', { class: 'kn-word' }, ruby(host, id)), ' ', h('span', { class: 'soft' }, text), ' ', h('strong', {}, meaning)] });

  /** @param {import('./parts.js').Kana} kana @param {Way} way @param {(verdict: Verdict) => void} done @returns {Shown} */
  const askKana = (kana, way, done) => {
    const verdict = (/** @type {boolean} */ right, /** @type {string} */ other = '') => done({ right, other, say: kana.sign, sound: kana.sign, text: [...woven(t('{0} is {1}.'), h('span', { lang: 'ja', class: 'kn-word' }, kana.sign), kana.romaji), ' ', right ? '' : h('span', { class: 'soft' }, kana.aid)] });
    if (way === 'type') return { ask: askOf(h('span', { lang: 'ja' }, kana.sign), t('How does it sound?')), answers: createField(host, t('Type it in Latin letters'), text => verdict(kana.answers.includes(plain(text)))) };
    if (way === 'draw') {
      const inUse = document.documentElement.dataset.input;
      const board = createDrawing(host, { sign: kana.sign, outline: true, choosing: inUse === 'gamepad' || inUse === 'keyboard', done: right => verdict(right) });
      return { ask: askOf(kana.romaji, t`Write it in ${SCRIPTS[kana.script].toLowerCase()}.`, true), answers: h('div', { class: 'stack kn-center' }, board.element, button({ label: t('Show me'), icon: 'play', onClick: () => board.show() })) };
    }
    const reading = way === 'sounds';
    const near = content.kana.filter(item => item.script === kana.script && item.romaji !== kana.romaji);
    const like = desk.lookalikes(kana.id).map(desk.get).filter(item => item.romaji !== kana.romaji).slice(0, 1);
    const same = near.filter(item => item.row === kana.row || (item.group === kana.group && item.column === kana.column));
    const options = mixed([kana, ...offer(kana, [...like, ...(same.length >= OFFERED ? same : near)], item => item.romaji).filter(item => item !== kana)]);
    const made = createChoices(host, options.map(item => ({ label: reading ? item.romaji : item.sign, right: item === kana, ja: !reading, id: item.id })), option => verdict(option.right, option.id));
    if (way === 'listen') { const say = () => voice.say(kana.sign); return { ask: loud(say), answers: made.element, choose: made.choose, say }; }
    return { ask: reading ? askOf(h('span', { lang: 'ja' }, kana.sign), t('How does it sound?')) : askOf(kana.romaji, t`Which one is it in ${SCRIPTS[kana.script].toLowerCase()}?`, true), answers: made.element, choose: made.choose };
  };

  /** @param {string} id @param {Way} way @param {(verdict: Verdict) => void} done @returns {Shown} */
  const askWord = (id, way, done) => {
    const word = /** @type {NonNullable<ReturnType<typeof wordOf>>} */ (wordOf(id));
    const verdict = told(word.ruby, word.romaji, word.text, word.sound, word.meaning);
    const twin = pairs.get(id.replace(/^x:/, ''));
    const pool = [...content.entries.filter(item => item.level === (word.level || 'N5')), ...(word.level ? [] : [...sounds.values()].map(item => /** @type {typeof word} */ (wordOf(item.kana))))];
    const say = () => voice.say(word.text, word.sound);
    if (way === 'type') return { ask: askOf(h('span', { lang: 'ja' }, word.text), t`How do you read it? It means “${word.meaning}”.`), answers: createField(host, t('Type it in Latin letters'), text => done(verdict(typedRight(text, word.reading) || text.trim() === word.reading || plain(text) === word.romaji))) };
    if (way === 'listen' && twin) {
      const made = createChoices(host, mixed([{ label: word.text, right: true, ja: true }, { label: twin.kana, right: false, ja: true }]), option => done(verdict(option.right)));
      return { ask: loud(say), answers: made.element, choose: made.choose, say };
    }
    const find = way === 'find';
    const options = offer(word, pool.filter(item => item.text !== word.text && (find ? item.meaning !== word.meaning : item.sound !== word.sound)), item => (find ? item.text : item.meaning));
    const made = createChoices(host, options.map(item => ({ label: find ? item.text : item.meaning, ruby: find ? item.ruby : undefined, right: item === word, ja: find })), option => done(verdict(option.right)));
    if (way === 'listen') return { ask: loud(say), answers: made.element, choose: made.choose, say };
    return { ask: find ? askOf(word.meaning, t('Which word is it in Japanese?'), true) : askOf(ruby(host, word.ruby), t('What does it mean?')), answers: made.element, choose: made.choose };
  };

  /** @param {import('./parts.js').Kanji} one @param {Way} way @param {(verdict: Verdict) => void} done @returns {Shown} */
  const askKanji = (one, way, done) => {
    const words = content.entries.filter(item => item.text.includes(one.sign));
    const word = words[words.length - 1];
    /** @param {Verdict} verdict @returns {Verdict} */
    const more = verdict => ({ ...verdict, text: [h('span', { lang: 'ja', class: 'kn-word' }, one.sign), ' ', h('strong', {}, one.meaning), '. ', ...verdict.text] });
    const verdict = (/** @type {boolean} */ right) => done(more(told(word.ruby, word.romaji, word.text, word.sound, word.meaning)(right)));
    const pool = content.kanji.filter(item => item.level === one.level);
    if (way === 'sounds') {
      const made = createChoices(host, offer(word, content.entries.filter(item => item.level === word.level && item.reading !== word.reading), item => item.reading).map(item => ({ label: item.reading, right: item === word, ja: true })), option => verdict(option.right));
      return { ask: askOf(h('span', { lang: 'ja' }, written(word.ruby)), t`How do you read this word? It means “${word.meaning}”.`), answers: made.element, choose: made.choose };
    }
    const find = way === 'find';
    const made = createChoices(host, offer(one, pool.filter(item => item.meaning !== one.meaning), item => (find ? item.sign : item.meaning)).map(item => ({ label: find ? item.sign : item.meaning, right: item === one, ja: find })), option => verdict(option.right));
    return { ask: find ? askOf(one.meaning, t('Which kanji is it?'), true) : askOf(h('span', { lang: 'ja' }, one.sign), t('What does it mean?')), answers: made.element, choose: made.choose };
  };

  /** @param {import('./parts.js').Sentence} sentence @param {Way} way @param {(verdict: Verdict) => void} done @returns {Shown} */
  const askSentence = (sentence, way, done) => {
    const verdict = told(sentence.pieces.join(''), sentence.romaji, sentence.text, sentence.sound, sentence.meaning);
    if (way === 'gap') {
      const right = sentence.pieces[sentence.gap];
      const made = createChoices(host, mixed([right, ...sentence.wrong]).map(piece => ({ label: written(piece), ruby: piece, right: piece === right, ja: true })), option => done(verdict(option.right)));
      const line = h('span', { lang: 'ja' }, sentence.pieces.map((piece, at) => (at === sentence.gap ? h('span', { class: 'kn-gap-here' }, h('span', { class: 'hidden-label' }, t('gap')), '＿＿') : ruby(host, piece))));
      return { ask: h('div', { class: 'kn-ask' }, h('div', { class: 'kn-face kn-sentence-face' }, line), h('p', {}, sentence.meaning), h('p', { class: 'soft' }, t('What belongs into the gap?'))), answers: made.element, choose: made.choose };
    }
    if (way === 'order') {
      return { ask: h('div', { class: 'kn-ask' }, h('p', { class: 'kn-hint' }, sentence.meaning), h('p', { class: 'soft' }, t('Build this sentence.'))), answers: createTiles(host, sentence.pieces, given => {
        const answer = verdict(inOrder(given, sentence));
        done(answer.right ? answer : { ...answer, text: [...answer.text, ' ', h('span', { class: 'soft' }, t('Sometimes another order is possible, too. This one is the usual one.'))] });
      }) };
    }
    const pool = content.sentences.filter(item => item.level === sentence.level && item.meaning !== sentence.meaning);
    const made = createChoices(host, offer(sentence, pool, item => item.meaning).map(item => ({ label: item.meaning, right: item === sentence, ja: false })), option => done(verdict(option.right)));
    const say = () => voice.say(sentence.text, sentence.sound);
    if (way === 'listen') return { ask: loud(say), answers: made.element, choose: made.choose, say };
    return { ask: h('div', { class: 'kn-ask' }, h('div', { class: 'kn-face kn-sentence-face' }, sentence.pieces.map(piece => ruby(host, piece))), h('p', { class: 'soft' }, t('What does it mean?'))), answers: made.element, choose: made.choose };
  };

  return {
    entries, kanji, sentences, points, texts, wordOf, waysOf, asked,
    /** The id under which an answer is kept. @param {string} item */
    thing: item => (sounds.has(item) ? `x:${item}` : item),
    /** @param {Question} question @param {(verdict: Verdict) => void} done @returns {Shown} */
    show: ({ item, way }, done) => {
      const one = kanji.get(item);
      const sentence = sentences.get(item);
      return desk.kana.has(item) ? askKana(desk.get(item), way, done) : one ? askKanji(one, way, done) : sentence ? askSentence(sentence, way, done) : askWord(item, way, done);
    },
  };
}
