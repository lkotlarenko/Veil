/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A slider with its name, its value and a button that takes it back.

import { onAction } from '../input/actions.js';
import { button, h } from '../kit/dom.js';
import { t } from '../kit/i18n.js';

/** One press of a direction button moves this many steps, a trigger only one. */
const BIG_STEP = 5;

/**
 * ``changed`` is called while the slider moves. ``reset`` tells that the button took it back.
 * @param {{ label: string, min: number, max: number, step?: number, value: number, usual?: number, text?: (value: number) => string,
 *   changed: (value: number, reset: boolean) => void }} options
 */
export function sliderField({ label, min, max, step = 1, value, usual = 0, text = String, changed }) {
  const shown = h('output', { class: 'small' });
  const input = h('input', { type: 'range', class: 'range', min, max, step, 'aria-label': label });
  const reset = button({ label: t`Reset ${label.toLowerCase()}`, icon: 'rotate-ccw', iconOnly: true, kind: 'quiet', onClick: () => { set(usual); input.focus(); changed(usual, true); } });
  const show = () => {
    const now = Number(input.value);
    shown.textContent = text(now);
    input.setAttribute('aria-valuetext', text(now));
    reset.classList.toggle('unseen', now === usual);
  };
  /** @param {number} next */
  const set = next => { input.value = String(next); show(); };
  input.addEventListener('input', () => { show(); changed(Number(input.value), false); });
  onAction(input, ({ action }) => {
    const steps = /** @type {Record<string, number>} */ ({ left: -BIG_STEP, right: BIG_STEP, zoomOut: -1, zoomIn: 1 })[action];
    if (!steps) return false;
    const next = Math.max(min, Math.min(max, Number(input.value) + steps * step));
    if (next !== Number(input.value)) { set(next); changed(Number(input.value), false); }
    return true;
  });
  set(value);
  return { element: h('div', { class: 'slider' }, h('div', { class: 'slider-head' }, h('span', { class: 'grow' }, label), shown, reset), input), input, set };
}
