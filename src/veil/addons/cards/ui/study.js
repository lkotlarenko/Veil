/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Learning: a question, its answer, and how well it was known.

import { many, t } from '../../kit/i18n.js';
import { createContent, createPlayer } from './content.js';
import { attempt, choose, duration, FLAGS, flagSign } from './parts.js';

/**
 * @typedef {{ id: number, note: number, revision: number, flag: number, state: 'new' | 'learning' | 'review', waits: string[], sound: boolean,
 *   front: import('./content.js').Node[], back: import('./content.js').Node[], typed: boolean }} Card
 * @typedef {{ deck: { id: number, name: string }, counts: { new: number, learning: number, review: number }, undo: boolean, card: Card | null,
 *   later?: { wait: number | null, new: number, review: number, cards: number } }} State
 * @typedef {{ right: boolean, typed: [string, string][], wanted: [string, string][] }} Compared
 */

const RATINGS = [t('Again'), t('Hard'), t('Good'), t('Easy')];
/** The buttons of a gamepad that answer at once. @type {Record<string, number>} */
const BUTTONS = { extra: 1, zoomOut: 2, search: 4 };

const SHORT = 90; // Up to so many letters are shown larger.
/** @param {import('./content.js').Node[]} tree @returns {number} */
const lettersIn = tree => tree.reduce((sum, node) => sum + (typeof node === 'string' ? node.length : lettersIn(node[2])), 0);

/** @param {import('./parts.js').Host} host @param {(name: string) => void} setTitle @returns {import('./parts.js').View} */
export function createStudy(host, setTitle) {
  const { h, fill, icon, button } = host;
  const player = createPlayer();
  const content = createContent(host, player);
  let deck = 0;
  /** @type {State | null} */
  let state = null;
  let revealed = false;
  let busy = false;
  let shown = false;
  let started = 0;
  let turn = 0;
  /** @type {string[]} */
  let sounds = [];

  const counts = h('p', { class: 'cd-counts grow', role: 'status' });
  const undo = button({ label: t('Take back the last answer'), icon: 'undo-2', iconOnly: true, kind: 'quiet', onClick: () => { void takeBack(); } });
  const replay = button({ label: t('Play the sounds again'), icon: 'volume-2', iconOnly: true, kind: 'quiet', onClick: () => player.play(sounds) });
  const more = button({ label: t('More for this card'), icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void menu(); } });
  const sign = h('span');
  const face = h('div', { class: 'cd-face' });
  const flip = button({ label: t('Show answer'), kind: 'primary cd-flip', onClick: () => { void reveal(); } });
  const rates = RATINGS.map((label, index) => h('button', { type: 'button', class: `button cd-rate ${index === 2 ? 'primary' : ''}`, on: { click: () => { void answer(index + 1); } } }, h('strong', {}, label), h('span', { class: 'small' })));
  const rating = h('div', { class: 'cd-rates', role: 'group', 'aria-label': t('How well did you know it?') }, rates);
  const answers = h('div', { class: 'cd-answers' }, flip, rating);
  const work = h('div', { class: 'cd-study' }, h('div', { class: 'cd-bar' }, counts, sign, undo, replay, more), face, answers);
  const end = h('div', { hidden: true });
  const element = h('div', {}, work, end);

  const field = h('input', { class: 'input', 'aria-label': t('Your answer'), placeholder: t('Type the answer'), autocomplete: 'off', autocapitalize: 'none', spellcheck: false, enterKeyHint: 'done', maxLength: 2000 });
  const form = h('form', { class: 'cd-type', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); void reveal(); } } }, field);

  /** @param {import('./content.js').Node[]} tree @param {HTMLElement} [typed] */
  const put = (tree, typed) => {
    const drawn = content.draw(tree, typed);
    // The back decides for both, so that the question does not change its size when the answer appears.
    drawn.element.classList.toggle('cd-short', lettersIn(state?.card?.back || tree) <= SHORT);
    fill(face, h('div', { class: 'card cd-card' }, drawn.element));
    return drawn.sounds;
  };

  const names = { new: t('new'), learning: t('in learning'), review: t('to review') };
  const drawBar = () => {
    if (!state) return;
    const now = state.card?.state;
    fill(counts, /** @type {const} */ (['new', 'learning', 'review']).map(kind => h('span', { class: `cd-count ${kind} ${now === kind ? 'now' : ''}` }, h('span', { class: 'hidden-label' }, `${names[kind]}: `), String(state?.counts[kind] ?? 0))));
    undo.disabled = !state.undo;
    replay.hidden = !sounds.length;
    fill(sign, flagSign(host, state.card?.flag || 0));
  };

  const draw = () => {
    if (!state) return;
    const { card } = state;
    setTitle(state.deck.name.split('::').at(-1) || '');
    player.stop();
    revealed = false;
    work.hidden = !card;
    end.hidden = !!card;
    if (!card) { finish(); return; }
    field.value = '';
    sounds = put(card.front, card.typed ? form : undefined);
    flip.hidden = false;
    rating.hidden = true;
    started = performance.now();
    drawBar();
    if (card.sound) player.play(sounds);
    scrollTo(0, 0);
    if (shown && !document.querySelector('dialog[open]')) (card.typed ? field : flip).focus({ preventScroll: true });
  };

  /** What there is to say if nothing is due. */
  const finish = () => {
    const later = state?.later;
    if (!state || !later) return;
    const text = !later.cards ? t('There are no cards here yet, or all of them are paused or wait until tomorrow.')
      : later.wait ? t`The next card comes back in ${duration(later.wait)}.`
        : later.new || later.review ? t`You reached the limit of today. ${many(later.new + later.review, '{n} card waits', '{n} cards wait')} for the next days. You can change the limit in the options of the deck.`
          : t('Nothing is due any more. Veil shows each card again right before you would forget it.');
    const empty = host.emptyState({ icon: later.cards ? 'circle-check' : 'layers', title: later.cards ? t('Done for now') : t('Nothing to learn here'), text,
      action: later.cards ? { label: t('Back to the decks'), run: () => host.go('') } : { label: t('Add a card'), icon: 'plus', run: () => host.go(`add/${deck}`) } });
    if (state.undo) empty.append(button({ label: t('Take back the last answer'), icon: 'undo-2', onClick: () => { void takeBack(); } }));
    fill(end, empty);
    if (shown) /** @type {HTMLElement} */ (empty.querySelector('button')).focus();
  };

  /** @param {number} [card] the one to show, for example after an answer was taken back */
  const load = async card => {
    const mine = turn += 1;
    let next;
    try { next = await host.api(`next/${deck}${card ? `?card=${card}` : ''}`); } catch (error) {
      if (!card || /** @type {any} */ (error).code !== 'gone') throw error;
      next = await host.api(`next/${deck}`);
    }
    if (mine !== turn) return;
    state = next;
    draw();
  };

  /** Do one thing after another, and show what came out. @param {() => Promise<unknown>} work */
  const alone = async work => {
    if (busy) return;
    busy = true;
    try { await attempt(host, work); } finally { busy = false; }
  };

  const reveal = () => alone(async () => {
    const card = state?.card;
    if (!card || revealed) return;
    const typed = field.value;
    /** @type {HTMLElement | undefined} */
    let result;
    if (card.typed) result = comparison(await host.api('check', { id: card.id, typed }));
    if (state?.card !== card) return;
    revealed = true;
    const heard = sounds;
    sounds = put(card.back, result);
    face.firstElementChild?.classList.add('cd-turned');
    rates.forEach((rate, index) => fill(/** @type {Element} */ (rate.lastElementChild), card.waits[index]));
    flip.hidden = true;
    rating.hidden = false;
    drawBar();
    // The back often repeats the front. Its sounds were played already.
    if (card.sound) player.play(heard.every((url, index) => sounds[index] === url) ? sounds.slice(heard.length) : sounds); else player.stop();
    rates[2].focus({ preventScroll: true });
    face.querySelector('hr')?.scrollIntoView({ block: 'nearest' });
  });

  /** @param {Compared} compared */
  const comparison = compared => {
    /** @param {[string, string][]} parts */
    const line = parts => parts.map(([kind, text]) => (kind === 'same' ? h('span', {}, text) : h(kind === 'wrong' ? 'del' : 'ins', { class: `cd-${kind}` }, text)));
    return h('div', { class: 'cd-compare' }, compared.right
      ? h('p', { class: 'cd-green row' }, icon('check'), h('span', {}, h('span', { class: 'hidden-label' }, `${t('Right:')} `), compared.typed.map(([, text]) => text).join('')))
      : [h('p', { class: 'small soft' }, t('You wrote')), h('p', { class: 'cd-line' }, compared.typed.length ? line(compared.typed) : '–'), h('p', { class: 'small soft' }, t('Right is')), h('p', { class: 'cd-line' }, line(compared.wanted))]);
  };

  /** @param {number} rate */
  const answer = rate => alone(async () => {
    const card = state?.card;
    if (!card || !revealed) return;
    try {
      const done = await host.api('answer', { id: card.id, revision: card.revision, rating: rate, took: Math.round(performance.now() - started) });
      if (done.leech) host.toast(done.stopped ? t('You forgot this card often, so it is paused now. Try to write it in another way.') : t('You forget this card often. Try to write it in another way.'), { action: { label: t('Edit'), run: () => host.go(`edit/${card.note}`) } });
    } catch (error) {
      if (!['changed', 'gone'].includes(/** @type {any} */ (error).code)) throw error;
      host.toast(host.explain(error));
    }
    await load();
  });

  const takeBack = () => alone(async () => {
    if (!state?.undo) return;
    const back = await host.api('undo', {});
    host.toast(t('The last answer was taken back.'));
    if (deck !== back.deck && !(await host.api('overview')).decks.some((/** @type {any} */ item) => item.id === deck)) deck = back.deck;
    await load(back.card);
  });

  const menu = async () => {
    const card = state?.card;
    if (!card) return;
    const chosen = await choose(host, t('This card'), [
      { value: 'edit', label: t('Edit'), icon: 'pencil' }, { value: 'flag', label: t('Flag'), note: FLAGS[card.flag], icon: 'flag' },
      { value: 'bury', label: t('Not today'), note: t('It comes back tomorrow.'), icon: 'moon' }, { value: 'suspend', label: t('Pause'), note: t('It stays away until you allow it again in the list of cards.'), icon: 'pause' },
      { value: 'delete', label: t('Delete'), icon: 'trash', danger: true },
    ]);
    if (chosen === 'edit') { host.go(`edit/${card.note}`); return; }
    /** @type {Record<string, unknown>} */
    const data = { action: chosen, ids: [card.id] };
    if (chosen === 'flag') {
      const flag = await choose(host, t('Flag'), FLAGS.map((label, index) => ({ value: index, label, sign: flagSign(host, index) || icon('x') })), card.flag);
      if (flag === undefined) return;
      data.flag = flag;
    } else if (chosen === 'delete') {
      if (!await host.ask({ title: t('Delete this card?'), text: t('Its text and all other cards made from it are deleted, too. This cannot be undone.'), confirm: t('Delete') })) return;
    } else if (!chosen) return;
    await alone(async () => {
      await host.api('chosen', data);
      if (chosen === 'flag') { card.flag = Number(data.flag); drawBar(); more.focus(); } else await load();
    });
  };

  // --- Keys and buttons ---

  host.onAction(element, ({ action, repeated }) => {
    if (action === 'prevTab') { if (!repeated) void takeBack(); return true; }
    if (action === 'nextTab') { if (!repeated) player.play(sounds); return true; }
    // On a keyboard, these signs mean something else.
    if (document.documentElement.dataset.input !== 'gamepad' || !BUTTONS[action]) return false;
    if (revealed && !repeated) void answer(BUTTONS[action]);
    return revealed || action !== 'zoomOut';
  });
  host.showPrompts(face, [[['south'], t('Select or type')], [['l1'], t('Undo')], [['r1'], t('Sound')], [['stick'], t('Scroll')], [['east'], t('Back')]]);
  host.showPrompts(answers, [[['south'], t('Show answer')], [['l1'], t('Undo')], [['r1'], t('Sound')], [['stick'], t('Scroll')], [['east'], t('Back')]]);
  host.showPrompts(rating, [[['west'], t('Again')], [['l2'], t('Hard')], [['south'], t('Good')], [['north'], t('Easy')], [['l1'], t('Undo')], [['r1'], t('Sound')], [['east'], t('Back')]]);
  document.addEventListener('keydown', event => {
    if (!shown || !state || event.defaultPrevented || event.altKey || document.querySelector('dialog[open]')) return;
    // A key that is held down must not run through all cards.
    if (event.repeat) { if (answers.contains(/** @type {Node} */ (event.target))) event.preventDefault(); return; }
    const key = event.key.toLowerCase();
    if ((event.ctrlKey || event.metaKey) ? key !== 'z' || host.isTextField(event.target) : host.isTextField(event.target)) return;
    const onButton = event.target instanceof HTMLElement && event.target.closest('button, a, summary') && !answers.contains(event.target);
    if (key === 'z' || key === 'u') void takeBack();
    else if (!state.card || event.ctrlKey || event.metaKey) return;
    else if (key === 'r') player.play(sounds);
    else if (revealed && ['1', '2', '3', '4'].includes(key)) void answer(Number(key));
    else if (key === ' ' && !onButton) { if (revealed) { if (document.activeElement?.closest('.cd-rates')) return; void answer(3); } else void reveal(); } else return;
    event.preventDefault();
  }, { signal: host.signal });

  return {
    element,
    show: async id => {
      shown = true;
      const again = deck === id && state?.card ? state.card.id : 0;
      deck = id;
      try { await load(again); } catch (error) {
        if (/** @type {any} */ (error).code !== 'gone') throw error;
        host.toast(host.explain(error), { problem: true });
        host.go('');
      }
    },
    hide: () => { shown = false; turn += 1; player.stop(); },
    changed: () => {
      if (!shown || busy) return;
      // Somebody may have answered this card on another device.
      const { id, revision } = state?.card || { id: 0, revision: 0 };
      const mine = turn;
      host.api(`next/${deck}${id ? `?card=${id}` : ''}`).then((/** @type {State} */ next) => {
        if (busy || mine !== turn || !shown || !state) return;
        if (!id) { if (next.card) { state = next; draw(); } return; }
        if (next.card?.revision !== revision) { void load().catch(() => {}); return; }
        state = { ...next, card: state.card };
        drawBar();
      }).catch(() => { if (!busy && mine === turn && shown) void load().catch(() => {}); });
    },
  };
}
