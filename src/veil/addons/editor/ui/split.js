/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Before and after side by side, with a line in between that can be moved.

import { t } from '../../kit/i18n.js';

const STEP = 5;
const START = 50;

/**
 * ``canvas`` shows the original above the result, and is only seen on the left of the line.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ area: HTMLElement, canvas: HTMLCanvasElement }} options
 */
export function createSplit(host, { area, canvas }) {
  const { h, icon } = host;
  let value = START;
  let on = false;
  const line = h('div', { class: 'ed-split', role: 'slider', tabIndex: 0, 'aria-label': t('Line between before and after'), 'aria-valuemin': 0, 'aria-valuemax': 100 }, h('span', { class: 'ed-split-grip' }, icon('arrow-left-right')));
  const names = [h('p', { class: 'ed-badge ed-split-before' }, t('Before')), h('p', { class: 'ed-badge ed-split-after' }, t('After'))];
  const element = h('div', { class: 'ed-split-area', hidden: true }, names, line);

  /** The part of the area in which the picture can be seen, from left to right, and where the whole picture is. */
  const places = () => {
    const outside = area.getBoundingClientRect();
    const box = canvas.getBoundingClientRect(); // With zoom. The picture is in its middle.
    const width = Math.min(box.width, (box.height * canvas.width) / canvas.height);
    const left = box.left + (box.width - width) / 2 - outside.left;
    return { left, width, from: Math.max(0, left), to: Math.min(outside.width, left + width), box: { left: box.left - outside.left, width: box.width } };
  };
  const draw = () => {
    if (!on || canvas.hidden || !area.clientWidth) return;
    const { from, to, box } = places();
    const at = from + ((to - from) * value) / 100;
    line.style.left = `${at}px`;
    canvas.style.clipPath = `inset(0 ${Math.max(0, Math.min(100, 100 - ((at - box.left) / box.width) * 100))}% 0 0)`;
    names[0].classList.toggle('unseen', value < 20);
    names[1].classList.toggle('unseen', value > 80);
  };
  /** @param {number} next */
  const set = next => {
    value = Math.max(0, Math.min(100, next));
    line.setAttribute('aria-valuenow', String(Math.round(value)));
    line.setAttribute('aria-valuetext', t`${Math.round(value)} % before, ${100 - Math.round(value)} % after`);
    draw();
  };
  set(START);

  line.addEventListener('pointerdown', event => {
    if (event.button) return;
    event.stopPropagation(); // Otherwise, a zoomed picture would move along.
    line.setPointerCapture(event.pointerId);
    line.focus({ preventScroll: true });
    const shift = event.clientX - area.getBoundingClientRect().left - line.offsetLeft;
    const slide = (/** @type {PointerEvent} */ now) => {
      const { from, to } = places();
      set(((now.clientX - area.getBoundingClientRect().left - shift - from) / Math.max(1, to - from)) * 100);
    };
    line.addEventListener('pointermove', slide);
    line.addEventListener('lostpointercapture', () => line.removeEventListener('pointermove', slide), { once: true });
  });
  line.addEventListener('keydown', event => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const next = { Home: 0, End: 100, PageUp: value + STEP * 2, PageDown: value - STEP * 2 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    set(next);
  });
  host.onAction(line, ({ action, x }) => {
    const step = { left: -STEP, right: STEP, zoomOut: -1, zoomIn: 1, pan: x * 2 }[/** @type {string} */ (action)];
    if (step === undefined) return false;
    set(value + step);
    return true;
  });

  return {
    element, line, draw,
    /** @param {boolean} next */
    show: next => { on = next; element.hidden = !next; canvas.classList.toggle('unseen', !next); draw(); },
  };
}
