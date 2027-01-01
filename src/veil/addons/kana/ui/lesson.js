/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A lesson of the learning path: something new, then questions about it. What goes wrong comes back until it is right.

import { many, t } from '../../kit/i18n.js';
import { detailOf, sayButton } from './detail.js';
import { pointCard, wordCard, kanjiCard, sentenceLine } from './known.js';
import { mixed } from './parts.js';
import { chunks, createQuestions } from './questions.js';
import { sendThings } from './send.js';

/** How many things are new at once, and how many questions a checkpoint and a review have. */
const NEW = 4;
const CHECK = 15;
/** So often a question comes back at most. */
const AGAIN = 2;

/** @typedef {{ teach: string } | import('./questions.js').Question} Step */

/** @param {import('./parts.js').Desk} desk @param {{ title: (text: string) => void }} page */
export function createLessonRun(desk, page) {
  const { host, voice, content } = desk;
  const { h, fill, button, icon } = host;
  const questions = createQuestions(desk);
  const bar = h('progress', { class: 'progress', 'aria-label': t('This lesson') });
  const count = h('span', { class: 'small soft', role: 'status' });
  const place = h('div', { class: 'kn-question' });
  const element = h('div', { class: 'stack fill kn-round' }, h('div', { class: 'row kn-head' }, h('div', { class: 'grow' }, bar), count), place);
  /** @type {import('./parts.js').Lesson | null} */
  let lesson = null;
  /** @type {Step[]} */
  let steps = [];
  let at = 0;
  let shown = false;
  /** Nobody has to listen where that is not possible. */
  let deaf = false;
  /** @type {((index: number) => void) | null} */
  let choose = null;
  /** @type {{ id: string, right: boolean }[]} */
  let answers = [];
  /** @type {{ id: string, skill: string, right: boolean, other?: string }[]} */
  let kana = [];
  /** @type {ReturnType<typeof detailOf> | null} */
  let detail = null;

  /** @param {string} item @param {number} turn @returns {import('./questions.js').Question} */
  const question = (item, turn) => { const ways = questions.waysOf(item, deaf); return { item, way: ways[turn % ways.length] }; };

  /** @param {import('./parts.js').Lesson} wanted @returns {Step[]} */
  const plan = wanted => {
    if (wanted.kind === 'check') return mixed(questions.asked(wanted.items)).slice(0, CHECK).map((item, turn) => question(item, turn + (desk.kana.has(item) ? 0 : Math.floor(Math.random() * 2))));
    if (wanted.kind === 'grammar') {
      const own = questions.asked(wanted.items);
      return [...wanted.items.flatMap(item => [{ teach: item }, ...questions.asked([item]).map(id => question(id, 0))]), ...mixed(own).map(id => question(id, 1)), ...mixed(own).slice(0, 2).map(id => question(id, 2))];
    }
    if (wanted.kind === 'text') { const own = questions.asked(wanted.items); return [{ teach: wanted.items[0] }, ...mixed(own).map(id => question(id, 0)), ...mixed(own).filter(id => (questions.sentences.get(id)?.pieces.length || 0) <= 12).map(id => question(id, 1))]; }
    const turns = wanted.items.map((_, index) => index);
    return [...chunks(wanted.items, NEW).flatMap(part => [...part.map(item => ({ teach: item })), ...mixed(part).map(item => question(item, 0))]),
      ...mixed(wanted.items.map((item, index) => question(item, 1 + turns[index] % Math.max(1, questions.waysOf(item, deaf).length - 1))))];
  };

  /** Show something new. @param {string} id */
  const teach = id => {
    detail?.stop();
    detail = null;
    const point = questions.points.get(id);
    const one = questions.kanji.get(id);
    const passage = questions.texts.get(id);
    const sentence = questions.sentences.get(id);
    const word = questions.wordOf(id);
    const go = button({ label: t('Got it'), icon: 'arrow-right', kind: 'primary', onClick: forward });
    /** @type {import('../../../web/static/kit/dom.js').Child} */
    let card;
    if (desk.kana.has(id)) {
      detail = detailOf(desk, desk.get(id), () => {});
      card = detail.element;
      voice.say(desk.get(id).sign);
    } else if (point) card = pointCard(desk, point, questions.sentences);
    else if (one) card = kanjiCard(desk, one);
    else if (passage) card = h('div', { class: 'stack fill' }, h('h2', {}, passage.name), passage.sentences.map(key => sentenceLine(desk, /** @type {import('./parts.js').Sentence} */ (questions.sentences.get(key)))));
    else if (sentence) { card = sentenceLine(desk, sentence, true); voice.say(sentence.text, sentence.sound); }
    else if (word) { card = wordCard(desk, word); voice.say(word.text, word.sound); }
    fill(place, h('p', { class: 'small soft' }, t('New')), h('section', { class: 'card stack fill' }, card), h('div', { class: 'row kn-steps' }, go));
    host.showPrompts(place, [[['south'], t('Got it')], [['east'], t('Back')]]);
    detail?.play();
    go.focus({ preventScroll: true });
    scrollTo(0, 0);
  };

  /** @param {import('./questions.js').Question} now */
  const ask = now => {
    let over = false;
    const view = questions.show(now, verdict => {
      if (over) return;
      over = true;
      choose = null;
      settle(now, verdict);
    });
    choose = view.choose || null;
    fill(place, view.ask, view.answers, now.way === 'listen' ? h('div', { class: 'row kn-steps' }, button({ label: t('I cannot listen now'), icon: 'volume-x', kind: 'quiet', onClick: quiet })) : null);
    view.say?.();
    /** @type {HTMLElement | null} */ (view.answers.querySelector('input, button'))?.focus({ preventScroll: true });
    scrollTo(0, 0);
  };
  const quiet = () => {
    deaf = true;
    steps = steps.map((step, index) => (index >= at && 'way' in step && step.way === 'listen' ? { ...step, ...question(step.item, 0) } : step));
    draw();
  };

  /** @param {import('./questions.js').Question} now @param {import('./questions.js').Verdict} verdict */
  const settle = (now, { right, text, say, sound, other }) => {
    if (!now.again) {
      if (desk.kana.has(now.item)) kana.push({ id: now.item, skill: now.way === 'draw' ? 'draw' : now.way === 'listen' ? 'listen' : now.way === 'find' ? 'recall' : 'read', right, ...(other && !right ? { other } : {}) });
      else answers.push({ id: questions.thing(now.item), right });
    }
    // Checkpoints and reviews ask once. In a lesson, a wrong answer comes back at the end.
    if (!right && lesson?.kind !== 'check' && (now.again || 0) < AGAIN) steps.push({ ...now, again: (now.again || 0) + 1 });
    voice.say(say, sound);
    const go = button({ label: at >= steps.length - 1 ? t('Finish') : t('Next'), icon: 'arrow-right', kind: 'primary', onClick: forward });
    const result = h('div', { class: `kn-result ${right ? 'right' : 'wrong'}` },
      h('p', { class: 'row', role: 'status' }, icon(right ? 'circle-check' : 'x'), h('strong', {}, right ? t('Right') : t('Not quite')), h('span', { class: 'grow' }, text)),
      h('div', { class: 'row' }, go, sayButton(desk, say, t('Say it'), sound)));
    host.showPrompts(result, [[['south'], t('Next')], [['east'], t('Back')]]);
    place.querySelector('.kn-steps:last-child')?.remove();
    place.append(result);
    go.focus({ preventScroll: true });
    result.scrollIntoView({ block: 'nearest' });
  };

  const forward = () => { at += 1; draw(); };
  const draw = () => {
    voice.stop();
    choose = null;
    bar.max = steps.length;
    bar.value = at;
    count.textContent = at < steps.length ? t`${at + 1} of ${steps.length}` : '';
    const step = steps[at];
    if (!step) { void finish(); return; }
    if ('teach' in step) teach(step.teach); else ask(step);
  };

  const finish = async () => {
    const mine = lesson;
    if (!mine) return;
    detail?.stop();
    fill(place, h('p', { class: 'soft', role: 'status' }, t('One moment …')));
    /** @type {import('./parts.js').Outcome | null} */
    let result = null;
    const worked = await host.attempt(async () => { result = await desk.finish(mine.id, answers, kana); });
    if (!shown || lesson !== mine) return;
    if (!worked || !result) { const again = button({ label: t('Try again'), icon: 'repeat', kind: 'primary', onClick: () => { void finish(); } }); fill(place, h('div', { class: 'empty' }, h('p', {}, t('Veil could not keep this lesson yet. Nothing is lost.')), again)); again.focus(); return; }
    const { points, passed, share } = /** @type {import('./parts.js').Outcome} */ (result);
    const { walk, prefs, keepers } = desk.state;
    const all = content.units.flatMap(unit => unit.lessons);
    const next = all.find(item => walk.lessons[item.id] === 'open');
    const wrong = [...new Set([...kana.filter(item => !item.right).map(item => desk.get(item.id).sign), ...answers.filter(item => !item.right).map(item => item.id.slice(2))])];
    const things = mine.id === 'review' ? [] : mine.items.filter(item => /^[wj]:/.test(item)).concat(questions.asked(mine.items).filter(item => item.startsWith('s:')));
    const first = passed && next ? button({ label: t`Next: ${next.name}`, icon: 'arrow-right', kind: 'primary', onClick: () => host.go(`lesson/${next.id}`) })
      : passed ? button({ label: t('Done'), icon: 'check', kind: 'primary', onClick: () => host.go('') }) : button({ label: t('Try again'), icon: 'repeat', kind: 'primary', onClick: () => start(mine) });
    fill(place, h('div', { class: 'empty' }, icon(!passed ? 'target' : share === 1 ? 'trophy' : 'circle-check'),
      h('h2', { tabIndex: -1 }, !passed ? t('Not there yet') : mine.kind === 'check' && mine.id !== 'review' ? t('Checkpoint passed') : t('Well done')),
      h('p', {}, many(points, '{n} point', '{n} points'), ' · ', t`${Math.round(share * 100)} % right at the first try`),
      !passed ? h('p', { class: 'soft' }, t('A checkpoint needs 80 % right answers. Look at these again, and then come back.')) : null,
      wrong.length ? h('p', { class: 'kn-word', lang: 'ja' }, wrong.slice(0, 12).join('　')) : null,
      h('div', { class: 'kn-goal' }, h('p', { class: 'small soft' }, walk.today >= prefs.goal ? t('You reached your goal for today.') : t`${walk.today} of ${prefs.goal} points today`), h('progress', { class: 'progress', max: prefs.goal, value: Math.min(walk.today, prefs.goal), 'aria-label': t('Goal for today') }),
        h('p', { class: 'small soft' }, many(walk.streak, 'One day in a row', '{n} days in a row'))),
      h('div', { class: 'row kn-steps' }, first, passed && next ? button({ label: t('Back to the path'), onClick: () => host.go('') }) : null,
        keepers.length && things.length ? button({ label: t`Add to ${keepers[0].name}`, icon: 'layers', onClick: () => { void sendThings(desk, things); } }) : null)));
    first.focus();
  };

  /** @param {import('./parts.js').Lesson} wanted */
  const start = wanted => {
    lesson = wanted;
    at = 0;
    answers = [];
    kana = [];
    steps = plan(wanted);
    page.title(wanted.name);
    draw();
  };

  document.addEventListener('keydown', event => {
    if (!shown || event.defaultPrevented || event.repeat || event.altKey || event.ctrlKey || event.metaKey || document.querySelector('dialog[open]') || host.isTextField(event.target)) return;
    if (/^[1-9]$/.test(event.key) && choose) { event.preventDefault(); choose(Number(event.key) - 1); }
  }, { signal: host.signal });

  return {
    element,
    /** Begin a lesson, a review of what waits, or a round about some things. @param {string} id @param {string[]} [items] @returns {boolean} whether there is such a lesson */
    start: (id, items) => {
      shown = true;
      deaf = false;
      const found = content.units.flatMap(unit => unit.lessons).find(item => item.id === id);
      if (found) { start(found); return true; }
      const due = items || [...desk.state.walk.due.map(item => item.replace(/^x:/, '')), ...desk.state.reviews.due];
      if (id !== 'review' || !due.length) return false;
      start({ id: 'review', kind: 'check', name: items ? t('Practise') : t('Review'), items: due.slice(0, 200), sign: '' });
      return true;
    },
    hide: () => { shown = false; lesson = null; voice.stop(); detail?.stop(); fill(place); },
  };
}
