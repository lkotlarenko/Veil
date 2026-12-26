/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A round of questions.

import { many, t, woven } from '../../kit/i18n.js';
import { openDetail, sayButton } from './detail.js';
import { createDrawing } from './draw.js';
import { mixed, pick, SCRIPTS } from './parts.js';
import { keepWeak } from './send.js';
import { createSounds, SOUND_MODES } from './sounds.js';

/**
 * @typedef {'read' | 'recall' | 'draw' | 'listen' | 'match' | 'pairs' | 'words' | 'review' | 'marks' | 'joined' | 'length' | 'loan'} Mode
 * @typedef {{ mode: Mode, items: import('./parts.js').Kana[], pairs?: { ids: string[], text: string }[] }} Round
 * @typedef {{ label: string, right: boolean, ja: boolean, id?: string }} Choice
 * @typedef {{ right: boolean, ids: string[], text: import('../../../web/static/kit/dom.js').Child[], say?: string, sound?: string, compare?: { label: string, say: string, sound: string }[], open?: string, other?: string, answers?: { id: string, skill: string, right: boolean, other?: string }[] }} Result
 */

/** @type {Record<Mode, { name: string, note: string, icon: string }>} */
export const MODES = {
  review: { name: t('Review'), note: t('What should come back now, before you forget it.'), icon: 'repeat' },
  read: { name: t('Read'), note: t('See a character and say how it sounds.'), icon: 'eye' },
  recall: { name: t('Remember'), note: t('Read the sound and find the character.'), icon: 'lightbulb' },
  draw: { name: t('Write'), note: t('Draw it, stroke by stroke.'), icon: 'brush' },
  listen: { name: t('Listen'), note: t('Hear a sound and find the character.'), icon: 'volume-2' },
  match: { name: t('Match'), note: t('Find the same sound in the other script.'), icon: 'arrow-left-right' },
  pairs: { name: t('Mix-ups'), note: t('Tell apart what looks almost the same.'), icon: 'shapes' },
  marks: { name: t('Marks'), note: t('か or が? は, ば or ぱ? By ear and by eye.'), icon: 'sparkles' },
  joined: { name: t('Joined'), note: t('きゃ is one beat, きや are two.'), icon: 'link' },
  length: { name: t('Long and short'), note: t('Hear long sounds and the short stop っ.'), icon: 'audio-lines' },
  loan: { name: t('Loanwords'), note: t('Katakana words from other languages.'), icon: 'globe' },
  words: { name: t('Words'), note: t('Read real words made of what you know.'), icon: 'book-open' },
};
const CHOICES = 4;
/** @param {string} text */
const plain = text => text.trim().toLowerCase().replaceAll(/[\s'’-]/g, '');

/** @param {import('./parts.js').Desk} desk @param {{ leave: () => void, title: (text: string) => void }} page */
export function createDrill(desk, page) {
  const { host, voice } = desk;
  const { h, fill, button, icon } = host;
  /** @type {Round | null} */
  let round = null;
  let number = 0;
  let correct = 0;
  let shown = false;
  /** @type {string[]} */
  let last = [];
  /** The ones that went wrong, and those that come again soon. @type {Set<string>} */
  let missed = new Set();
  /** @type {{ id: string, at: number }[]} */
  let again = [];
  /** @type {(() => void) | null} */
  let next = null;
  /** @type {((index: number) => void) | null} */
  let choose = null;

  const bar = h('progress', { class: 'progress', 'aria-label': t('Your round') });
  const count = h('span', { class: 'small soft', role: 'status' });
  const typing = button({ label: t('Type the answer'), icon: 'keyboard', iconOnly: true, kind: 'quiet', onClick: () => {
    void host.attempt(async () => { await desk.prefer({ typing: !desk.state.prefs.typing }); ask(true); });
  } });
  const place = h('div', { class: 'kn-question' });
  const element = h('div', { class: 'stack fill kn-round' }, h('div', { class: 'row kn-head' }, h('div', { class: 'grow' }, bar), count, typing), place);

  /** A review ends when nothing waits any more. */
  const length = () => Math.max(1, Math.min(desk.state.prefs.length, round?.mode === 'review' ? round.items.length : Infinity));
  /** How the characters of a review are asked, one way after another. @type {('read' | 'recall' | 'listen')[]} */
  const WAYS = ['read', 'recall', 'listen'];
  /** @param {string} id */
  const skillOf = id => (round?.mode === 'pairs' ? 'recall' : round?.mode || id);

  /** @param {{ id: string }[]} items */
  const choice = items => {
    const due = again.findIndex(item => item.at <= number && items.some(other => other.id === item.id) && item.id !== last[0]);
    const id = due >= 0 ? again.splice(due, 1)[0].id : pick(items, own => desk.state.progress[own]?.skills[skillOf(own)] || 0, last).id;
    last = [id, ...last].slice(0, 5);
    return id;
  };

  /** Wrong answers that somebody could really mix up. @param {import('./parts.js').Kana} kana @param {'h' | 'k'} script @returns {import('./parts.js').Kana[]} */
  const others = (kana, script) => {
    const target = kana.script === script ? kana : desk.get(kana.twin);
    const chosen = new Set((round?.items || []).map(item => `${script}${item.id.slice(1)}`));
    const all = desk.content.kana.filter(item => item.script === script && item.romaji !== target.romaji);
    const like = desk.lookalikes(target.id);
    const near = mixed(all.filter(item => like.includes(item.id)));
    const learning = mixed(all.filter(item => chosen.has(item.id)));
    const same = mixed(all.filter(item => item.group === target.group && (item.row === target.row || item.column === target.column)));
    /** @type {Map<string, import('./parts.js').Kana>} */
    const found = new Map();
    for (const item of [...near.slice(0, 2), ...learning, ...same, ...mixed(all)]) if (found.size < CHOICES - 1 && !found.has(item.romaji)) found.set(item.romaji, item);
    return [...found.values()];
  };

  // --- What a question looks like ---

  /** @param {string} text @param {string} [ja] */
  const face = (text, ja = '') => h('p', { class: `kn-face ${ja ? '' : 'latin'}`, lang: ja || undefined }, text);

  /** @param {Result} result */
  const settle = ({ right, text, say, sound, compare, open, answers, ids }) => {
    choose = null;
    // In a review, each one comes once, and what went wrong comes once more at the end.
    if (!right && round?.mode === 'review' && !missed.has(ids[0])) round = { ...round, items: [...round.items, ...ids.map(desk.get)] };
    if (right) correct += 1; else for (const id of ids) { missed.add(id); again.push({ id, at: number + 3 }); }
    if (answers?.length) void host.attempt(() => desk.answer(answers));
    if (say) voice.say(say, sound);
    const go = button({ label: number >= length() ? t('Finish') : t('Next'), icon: 'arrow-right', kind: 'primary', onClick: () => next?.() });
    next = () => { next = null; if (number >= length()) finish(); else ask(); };
    const result = h('div', { class: `kn-result ${right ? 'right' : 'wrong'}` },
      h('p', { class: 'row', role: 'status' }, icon(right ? 'circle-check' : 'x'), h('strong', {}, right ? t('Right') : t('Not quite')), h('span', {}, text)),
      h('div', { class: 'row' }, go, open ? button({ label: t('Look at it'), icon: 'info', onClick: () => { void openDetail(desk, open); } }) : null, compare ? compare.map(item => button({ label: item.label, icon: 'volume-2', onClick: () => voice.say(item.say, item.sound) })) : say ? sayButton(desk, say, t('Say it'), sound) : null));
    host.showPrompts(result, [[['south'], t('Next')], [['east'], t('Back')]]);
    place.append(result);
    go.focus({ preventScroll: true });
    result.scrollIntoView({ block: 'nearest' });
  };

  /** @param {Choice[]} options @param {(chosen: Choice) => void} chosen */
  const choicesOf = (options, chosen) => {
    const buttons = options.map((option, index) => h('button', { type: 'button', class: `kn-choice ${option.ja ? 'ja' : ''}`, lang: option.ja ? 'ja' : undefined, on: { click: () => choose?.(index) } }, option.label));
    choose = index => {
      if (!options[index]) return;
      buttons.forEach((item, at) => { item.disabled = true; if (options[at].right) item.classList.add('right'); else if (at === index) item.classList.add('wrong'); });
      buttons.forEach((item, at) => { if (options[at].right || at === index) item.append(icon(options[at].right ? 'check' : 'x')); });
      chosen(options[index]);
    };
    const wide = options.some(option => option.label.length > (option.ja ? 2 : 5));
    const group = h('div', { class: `kn-choices ${wide ? 'wide' : ''}`, role: 'group', 'aria-label': t('Answers') }, buttons);
    host.showPrompts(group, [[['south'], t('Choose')], [['east'], t('Back')]]);
    return group;
  };

  /** @param {string} label @param {(text: string) => void} done */
  const typed = (label, done) => {
    const { input, element: field } = host.textField({ label, maxLength: 60, enterKeyHint: 'done' });
    const form = h('form', { class: 'kn-type', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); if (!input.value.trim() || input.disabled) return; input.disabled = true; check.disabled = true; done(input.value); } } }, field);
    const check = button({ label: t('Check'), type: 'submit', kind: 'primary' });
    form.append(check);
    return form;
  };

  /** @param {HTMLElement} question @param {HTMLElement} answers */
  const put = (question, answers) => {
    fill(place, question, answers);
    if (!shown || document.querySelector('dialog[open]')) return;
    /** @type {HTMLElement | null} */ (answers.querySelector('input, button'))?.focus({ preventScroll: true });
    scrollTo(0, 0);
  };

  /** Read a character, remember it, hear it, or find its twin. @param {import('./parts.js').Kana} kana */
  const askKana = kana => {
    if (!round) return;
    const mode = round.mode === 'review' ? WAYS[number % WAYS.length] : round.mode;
    const pair = mixed((round.pairs || []).filter(item => item.ids.includes(kana.id)))[0];
    const reading = mode === 'read';
    const script = mode === 'match' ? (kana.script === 'h' ? 'k' : 'h') : kana.script;
    const target = mode === 'match' ? desk.get(kana.twin) : kana;
    const skill = mode === 'pairs' ? 'recall' : mode;
    /** @param {boolean} right @param {string} [other] */
    const done = (right, other) => settle({ right, ids: [kana.id], say: kana.sign, open: target.id, answers: [{ id: kana.id, skill, right, ...(other ? { other } : {}) }],
      text: [...woven(t('{0} is {1}.'), h('span', { lang: 'ja', class: 'kn-word' }, mode === 'match' ? `${kana.sign} ${target.sign}` : target.sign), kana.romaji), ' ', !right && other ? h('span', { class: 'soft' }, woven(t('{0} is {1}.'), h('span', { lang: 'ja' }, desk.get(other).sign), desk.get(other).romaji), ' ') : '', pair ? h('span', { class: 'soft' }, pair.text) : !right ? h('span', { class: 'soft' }, target.aid) : ''] });
    const question = reading || mode === 'match' ? face(kana.sign, 'ja')
      : mode === 'listen' ? h('div', { class: 'kn-face' }, button({ label: t('Play it again'), icon: 'volume-2', onClick: () => voice.say(kana.sign) })) : face(kana.romaji);
    const hint = h('p', { class: 'soft' }, reading ? t('How does it sound?') : mode === 'match' ? t`Which one is it in ${SCRIPTS[script].toLowerCase()}?` : mode === 'listen' ? t('What do you hear?') : t`Which one is it in ${SCRIPTS[script].toLowerCase()}?`);
    if (mode === 'listen') voice.say(kana.sign);
    if (desk.state.prefs.typing && !pair) {
      put(h('div', { class: 'kn-ask' }, question, hint), typed(reading ? t('Type it in Latin letters') : t('Type the character'), text => {
        const wanted = plain(text);
        done(reading ? kana.answers.includes(wanted) : text.trim() === target.sign, reading ? undefined : desk.content.kana.find(item => item.sign === text.trim() && item.id !== target.id)?.id);
      }));
      return;
    }
    // Two characters can sound the same. Only one of them is ever offered.
    const wrong = pair ? pair.ids.filter(id => id !== kana.id).map(desk.get) : others(kana, reading ? kana.script : script);
    const options = mixed([target, ...wrong]).map(item => ({ label: reading ? item.romaji : item.sign, right: item.id === target.id, ja: !reading, id: item.id }));
    put(h('div', { class: 'kn-ask' }, question, hint), choicesOf(options, option => done(option.right, option.right ? undefined : option.id)));
  };

  /** @param {import('./parts.js').Kana} kana */
  const askDrawing = kana => {
    const inUse = document.documentElement.dataset.input;
    let choosing = inUse === 'gamepad' || inUse === 'keyboard';
    const start = () => {
      let settled = false;
      const board = createDrawing(host, { sign: kana.sign, outline: desk.state.prefs.outline, choosing, done: (right, mistakes) => {
        if (settled) return;
        settled = true;
        tools.hidden = true;
        settle({ right, ids: [kana.id], say: kana.sign, open: kana.id, answers: [{ id: kana.id, skill: 'draw', right }], text: [...woven(t('{0} is {1}.'), h('span', { lang: 'ja', class: 'kn-word' }, kana.sign), kana.romaji), ' ', right && mistakes ? t('One stroke needed a second try.') : ''] });
      } });
      const outline = button({ label: t('Outline'), icon: 'eye', pressed: desk.state.prefs.outline, onClick: () => {
        const on = !desk.state.prefs.outline;
        board.setOutline(on);
        outline.setAttribute('aria-pressed', String(on));
        void host.attempt(() => desk.prefer({ outline: on }));
      } });
      const tools = h('div', { class: 'row kn-steps' }, choosing ? null : outline, button({ label: t('Show me'), icon: 'play', onClick: () => board.show() }),
        button({ label: choosing ? t('Draw it instead') : t('Choose the strokes instead'), icon: choosing ? 'pen-line' : 'list-checks', onClick: () => { choosing = !choosing; start(); } }));
      put(h('div', { class: 'kn-ask' }, face(kana.romaji), h('p', { class: 'soft' }, t`Write it in ${SCRIPTS[kana.script].toLowerCase()}.`)), h('div', { class: 'stack kn-center' }, board.element, tools));
    };
    start();
  };

  const sounds = createSounds(desk, { put, face, choicesOf, settle });

  /** @param {import('./parts.js').Word} word */
  const askWord = word => {
    /** @param {boolean} right */
    const done = right => { if (!right) void host.attempt(() => desk.practised(1, false)); settle({ right, ids: [word.kana], say: word.kana, answers: right ? word.parts.slice(0, 50).map(id => ({ id, skill: 'read', right: true })) : [],
      text: woven(t('{0} is {1}: {2}'), h('span', { lang: 'ja', class: 'kn-word' }, word.kana), word.romaji, h('strong', {}, word.meaning)) }); };
    const ask = h('div', { class: 'kn-ask' }, h('p', { class: 'kn-face long', lang: 'ja' }, word.kana), h('p', { class: 'soft' }, t('Read this word.')));
    if (desk.state.prefs.typing) { put(ask, typed(t('Type it in Latin letters'), text => done(plain(text) === word.romaji))); return; }
    const wrong = mixed(desk.content.words.filter(item => item.romaji !== word.romaji))
      .sort((one, other) => apart(one.romaji, word.romaji) - apart(other.romaji, word.romaji)).slice(0, CHOICES - 1);
    put(ask, choicesOf(mixed([word, ...wrong]).map(item => ({ label: item.romaji, right: item === word, ja: false })), option => done(option.right)));
  };

  const ask = (same = false) => {
    if (!round) return;
    voice.stop();
    if (!same) number += 1;
    bar.max = length();
    bar.value = number - 1;
    count.textContent = t`${Math.min(number, length())} of ${length()}`;
    typing.hidden = ['draw', 'pairs', ...SOUND_MODES].includes(round.mode);
    typing.setAttribute('aria-pressed', String(desk.state.prefs.typing));
    if (round.mode === 'words') {
      const words = desk.readable().map(word => ({ ...word, id: word.kana }));
      const id = same && last[0] ? last[0] : choice(words);
      askWord(words.find(word => word.id === id) || words[0]);
      return;
    }
    if (SOUND_MODES.includes(round.mode)) { sounds.ask(round.mode, choice(sounds.pool(round.mode))); return; }
    if (round.mode === 'review' && !same) {
      const id = round.items[number - 1]?.id;
      last = [id];
      askKana(desk.get(id));
      return;
    }
    const kana = desk.get(same && last[0] ? last[0] : choice(round.items));
    if (round.mode === 'draw') askDrawing(kana); else askKana(kana);
  };

  const finish = () => {
    const mine = round;
    if (!mine) return;
    bar.value = length();
    count.textContent = '';
    typing.hidden = true;
    const ids = [...missed].filter(id => desk.kana.has(id));
    const all = correct === length();
    const waiting = mine.mode === 'review' ? desk.state.reviews.due.filter(id => !mine.items.some(item => item.id === id)).length : 0;
    const kept = h('p', { class: 'small soft', role: 'status' });
    if (desk.state.prefs.keep) void keepWeak(desk).then(name => { if (name) kept.textContent = t`Your weakest characters are in ${name}, too.`; });
    fill(place, h('div', { class: 'empty' }, icon(all ? 'sparkles' : 'circle-check'), h('h2', { tabIndex: -1 }, t`${correct} of ${length()} right`),
      h('p', { class: 'soft' }, all ? t('That was perfect.') : ids.length ? t('These need a little more practice:') : t('Well done. A little every day works best.')),
      ids.length ? h('div', { class: 'row kn-steps' }, ids.map(id => h('button', { type: 'button', class: 'chip kn-chip', lang: 'ja', 'aria-label': `${desk.get(id).sign}, ${desk.get(id).romaji}`, on: { click: () => { void openDetail(desk, id); } } }, desk.get(id).sign))) : null,
      kept,
      h('div', { class: 'row kn-steps' }, mine.mode === 'review' ? (waiting ? button({ label: many(waiting, '{n} more character', '{n} more characters'), icon: 'repeat', kind: 'primary', onClick: () => begin({ mode: 'review', items: desk.state.reviews.due.map(desk.get) }) }) : null) : button({ label: t('One more round'), icon: 'repeat', kind: 'primary', onClick: () => begin(mine) }),
        ids.length > 1 ? button({ label: t('Only these'), icon: 'list-checks', onClick: () => begin({ mode: ['pairs', 'review', ...SOUND_MODES].includes(mine.mode) ? 'recall' : mine.mode, items: ids.map(desk.get) }) }) : null,
        button({ label: t('Done'), onClick: page.leave }))));
    if (shown) /** @type {HTMLElement} */ (place.querySelector('.button.primary, .kn-steps:last-child .button')).focus();
  };

  /** @param {Round} wanted */
  const begin = wanted => {
    round = wanted;
    number = 0;
    correct = 0;
    last = [];
    missed = new Set();
    again = [];
    page.title(MODES[wanted.mode].name);
    ask();
  };

  document.addEventListener('keydown', event => {
    if (!shown || event.defaultPrevented || event.repeat || event.altKey || event.ctrlKey || event.metaKey || document.querySelector('dialog[open]') || host.isTextField(event.target)) return;
    if (/^[1-9]$/.test(event.key) && choose) { event.preventDefault(); choose(Number(event.key) - 1); }
  }, { signal: host.signal });

  return {
    element,
    /** @param {Round} wanted */
    start: wanted => { shown = true; begin(wanted); },
    hide: () => { shown = false; voice.stop(); fill(place); round = null; },
  };
}

/** How different two words are: letters that are not shared, and the length. @param {string} one @param {string} other */
function apart(one, other) {
  const rest = [...other];
  let same = 0;
  for (const letter of one) { const at = rest.indexOf(letter); if (at >= 0) { rest.splice(at, 1); same += 1; } }
  return one.length + other.length - 2 * same + (one[0] === other[0] ? 0 : 2);
}
