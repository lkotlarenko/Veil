/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Everything about one character: how it is written, how it sounds, and how to remember it.

import { t } from '../../kit/i18n.js';
import { createDrawing } from './draw.js';
import { calm, figure } from './glyph.js';
import { LEVELS, SCRIPTS } from './parts.js';

/** A button that says something. @param {import('./parts.js').Desk} desk @param {string} text @param {string} label @param {string} [sound] as it is said */
export function sayButton(desk, text, label, sound) {
  return desk.host.button({ label, icon: 'volume-2', iconOnly: true, kind: 'quiet', onClick: () => desk.voice.say(text, sound) });
}

/**
 * @param {import('./parts.js').Desk} desk @param {import('./parts.js').Kana} kana
 * @param {(id: string) => void} open another character
 */
export function detailOf(desk, kana, open) {
  const { host } = desk;
  const { h, button, fill } = host;
  const drawing = figure(host, kana.sign, { numbers: true, label: `${kana.sign}, ${drawnIn(kana.sign)}` });
  let shown = drawing.count;
  const place = h('div', { class: 'kn-place' });
  const step = h('span', { class: 'small soft', role: 'status' });
  /** @param {number} count */
  const stepTo = count => {
    shown = Math.max(1, Math.min(drawing.count, count));
    drawing.upTo(shown);
    step.textContent = t`${shown} of ${drawing.count}`;
    before.disabled = shown <= 1;
    after.disabled = shown >= drawing.count;
  };
  const before = button({ label: t('One stroke less'), icon: 'chevron-left', iconOnly: true, kind: 'quiet', onClick: () => stepTo(shown - 1) });
  const after = button({ label: t('Next stroke'), icon: 'chevron-right', iconOnly: true, kind: 'quiet', onClick: () => stepTo(shown + 1) });
  const play = button({ label: t('Show how'), icon: 'play', onClick: () => { if (calm()) stepTo(shown >= drawing.count ? 1 : shown + 1); else { stepTo(drawing.count); drawing.play(); } } });
  const view = h('div', { class: 'stack stack-tight fill' }, drawing.element, h('div', { class: 'row kn-steps' }, before, step, after, play));
  const try_ = button({ label: t('Try it'), icon: 'pen-line', onClick: () => {
    const inUse = document.documentElement.dataset.input;
    const board = createDrawing(host, { sign: kana.sign, outline: true, choosing: inUse === 'gamepad' || inUse === 'keyboard',
      done: right => { host.toast(right ? t('Well done.') : t('Look at the strokes once more, then try again.')); void host.attempt(() => desk.answer([{ id: kana.id, skill: 'draw', right }])); } });
    fill(place, board.element, button({ label: t('Back to the drawing'), icon: 'undo-2', onClick: () => { fill(place, view); try_.hidden = false; play.focus(); } }));
    try_.hidden = true;
    /** @type {HTMLElement | null} */ (place.querySelector('button'))?.focus();
  } });
  fill(place, view);
  stepTo(drawing.count);

  const twin = kana.twin ? desk.get(kana.twin) : null;
  const words = desk.content.words.filter(word => word.parts.includes(kana.id)).sort((one, other) => one.parts.length - other.parts.length).slice(0, 3);
  const pairs = desk.content.pairs.filter(pair => pair.ids.includes(kana.id));
  /** @param {string} id */
  const other = id => h('button', { type: 'button', class: 'chip kn-chip', lang: 'ja', 'aria-label': `${desk.get(id).sign}, ${desk.get(id).romaji}`, on: { click: () => open(id) } }, desk.get(id).sign);
  return {
    element: h('div', { class: 'kn-detail' },
      h('div', { class: 'stack fill' }, place, h('div', { class: 'row kn-steps' }, try_)),
      h('div', { class: 'stack' },
        h('div', { class: 'row' }, h('p', { class: 'kn-romaji' }, kana.romaji), sayButton(desk, kana.sign, t`Say ${kana.romaji}`), h('span', { class: 'soft small' }, SCRIPTS[kana.script])),
        h('p', {}, t`Sounds ${kana.sound}.`),
        h('p', { class: 'kn-aid' }, host.icon('lightbulb'), h('span', {}, kana.aid)),
        pairs.map(pair => h('div', { class: 'stack stack-tight' }, h('p', { class: 'small' }, h('strong', {}, t('Easy to mix up.')), ' ', pair.text), h('div', { class: 'row' }, pair.ids.filter(id => id !== kana.id).map(other)))),
        twin && h('div', { class: 'row' }, h('span', { class: 'small soft' }, t`In ${SCRIPTS[twin.script].toLowerCase()}:`), other(twin.id)),
        words.length ? h('ul', { class: 'kn-examples' }, words.map(word => h('li', {}, h('span', { lang: 'ja', class: 'kn-word' }, word.kana), h('span', { class: 'soft' }, `${word.romaji} · ${word.meaning}`)))) : null,
        h('p', { class: 'small soft' }, `${LEVELS[desk.level(kana.id)]}. ${practised(desk.state.progress[kana.id])}`))),
    play: drawing.play,
    stop: drawing.stop,
  };
}

/** @param {string} sign */
const drawnIn = sign => (sign.length > 1 ? t('two characters said as one') : t('with the order of its strokes'));

/** @param {import('./parts.js').Known | undefined} known */
const practised = known => (known ? t`${known.correct} of ${known.seen} answers were right.` : '');

/** Show a character in a dialog. @param {import('./parts.js').Desk} desk @param {string} id @param {() => void} [closed] */
export async function openDetail(desk, id, closed) {
  const kana = desk.get(id);
  /** @type {string} */
  let next = '';
  const detail = detailOf(desk, kana, other => { next = other; dialog.close(); });
  const dialog = desk.host.openDialog({ title: `${kana.sign} · ${kana.romaji}`, content: [detail.element], className: 'large' });
  detail.play();
  desk.voice.say(kana.sign);
  await dialog.closed;
  detail.stop();
  desk.voice.stop();
  if (next) await openDetail(desk, next, closed); else closed?.();
}
