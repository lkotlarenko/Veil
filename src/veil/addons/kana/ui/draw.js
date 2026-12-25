/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Drawing a character with a finger, a pen or the mouse. Without them, somebody chooses the strokes in their order.

import { t } from '../../kit/i18n.js';
import { figure, judge, pointsOf, strokesOf, widthOf } from './glyph.js';
import { mixed } from './parts.js';

const SIZE = 109;
/** After so many tries, the stroke is shown. */
const HELP = 2;
const HINTS = { backwards: t('Right place, but start at the other end.'), later: t('This stroke comes later. Another one is first.'), different: t('Not quite. Try this stroke again.') };

/**
 * @param {import('./parts.js').Host} host
 * @param {{ sign: string, outline: boolean, choosing: boolean, done: (right: boolean, mistakes: number) => void }} options
 */
export function createDrawing(host, { sign, outline, choosing, done }) {
  const { h, svg, button, fill } = host;
  const strokes = strokesOf(sign).map(stroke => pointsOf(host, stroke));
  const drawing = figure(host, sign);
  drawing.upTo(0);
  const board = drawing.element;
  board.classList.add('kn-board');
  let now = 0;
  let mistakes = 0;
  let tries = 0;
  let ended = false;
  const say = h('p', { class: 'kn-say', role: 'status' });
  const letters = h('div', { class: 'kn-letters row' });
  const count = () => (ended ? t('Done.') : t`Stroke ${now + 1} of ${strokes.length}`);

  /** @param {boolean} on */
  const setOutline = on => { board.classList.toggle('with-outline', on); };
  setOutline(outline);

  /** @param {boolean} on */
  const help = on => { board.querySelectorAll('.kn-below').forEach((path, index) => path.classList.toggle('help', on && index === now)); };

  const finish = () => {
    ended = true;
    help(false);
    board.classList.add('done');
    fill(letters);
    say.textContent = count();
    // One slip is fine in a character with more strokes.
    done(mistakes === 0 || (mistakes === 1 && strokes.length > 2), mistakes);
  };
  const forward = () => {
    now += 1;
    tries = 0;
    help(false);
    drawing.upTo(now);
    if (now >= strokes.length) { finish(); return; }
    say.textContent = count();
  };
  /** @param {string} hint */
  const again = hint => {
    mistakes += 1;
    tries += 1;
    if (tries >= HELP) help(true);
    say.textContent = tries >= HELP ? t`${hint} Follow the line.` : hint;
  };

  // --- With a finger, a pen or the mouse ---

  /** @type {import('./glyph.js').Point[]} */
  let points = [];
  /** @type {number | null} */
  let pointer = null;
  const ink = svg('polyline', { class: 'kn-ink', points: '' });
  board.append(ink);
  /** @param {PointerEvent} event @returns {import('./glyph.js').Point} */
  const place = event => {
    const box = board.getBoundingClientRect();
    return [(event.clientX - box.left) / box.width * widthOf(sign), (event.clientY - box.top) / box.height * SIZE];
  };
  const showInk = () => ink.setAttribute('points', points.map(point => point.map(value => value.toFixed(1)).join(',')).join(' '));
  board.addEventListener('pointerdown', event => {
    if (ended || pointer !== null || event.button) return;
    event.preventDefault();
    pointer = event.pointerId;
    board.setPointerCapture(pointer);
    points = [place(event)];
  });
  board.addEventListener('pointermove', event => {
    if (event.pointerId !== pointer || points.length > 2000) return;
    for (const part of event.getCoalescedEvents?.() || [event]) points.push(place(part));
    showInk();
  });
  /** @param {PointerEvent} event */
  const lift = event => {
    if (event.pointerId !== pointer) return;
    pointer = null;
    const drawn = points;
    points = [];
    showInk();
    const long = drawn.reduce((sum, point, index) => sum + (index ? Math.hypot(point[0] - drawn[index - 1][0], point[1] - drawn[index - 1][1]) : 0), 0);
    if (event.type === 'pointercancel' || ended || long < 4) return; // Only a tap.
    const result = judge(drawn, strokes, now);
    if (result === 'right') forward(); else again(HINTS[result]);
  };
  board.addEventListener('pointerup', lift);
  board.addEventListener('pointercancel', lift);

  // --- With keys or a gamepad ---

  const choose = () => {
    // A single stroke has no order, so the question is at which end it starts.
    const ends = strokes.length === 1;
    /** @type {{ point: import('./glyph.js').Point, order: number }[]} */
    const starts = mixed(ends ? [{ point: strokes[0][0], order: 0 }, { point: strokes[0][strokes[0].length - 1], order: 1 }]
      : strokes.map((stroke, order) => ({ point: stroke[0], order })));
    setOutline(true);
    say.textContent = ends ? t('At which end does the stroke start?') : t('Which stroke comes first? Choose them in their order.');
    starts.forEach(({ point: [x, y] }, index) => {
      const mark = svg('text', { class: 'kn-letter', x: String(Math.max(7, Math.min(widthOf(sign) - 7, x))), y: String(Math.max(10, y + 3)) });
      mark.textContent = String.fromCharCode(65 + index);
      board.append(mark);
    });
    fill(letters, starts.map(({ order }, index) => {
      const letter = String.fromCharCode(65 + index);
      const item = button({ label: letter, onClick: () => {
        if (order !== now) { again(ends ? t('It starts at the other end.') : t('Another stroke comes before this one.')); return; }
        item.disabled = true;
        forward();
        /** @type {HTMLElement | null} */ (letters.querySelector('button:not(:disabled)'))?.focus();
      } });
      item.setAttribute('aria-label', ends ? t`End ${letter}` : t`Stroke ${letter}`);
      return item;
    }));
  };
  if (choosing) choose(); else say.textContent = count();

  return {
    element: h('div', { class: 'kn-draw' }, board, say, letters),
    setOutline,
    /** Show how it is written. */
    show: () => { mistakes += 1; ended = true; fill(letters); board.classList.add('done'); drawing.play(); say.textContent = t('Watch how it is written.'); done(false, mistakes); },
  };
}
