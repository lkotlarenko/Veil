/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A navigation bar that hides, so that the page has the whole window. It comes back at the edge of the window, by a button
// in the corner, by a key and by the menu button of a gamepad. It never keeps the focus: whoever leaves it closes it.

import { h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';

const LINGER = 500; // So long after the pointer has left, somebody may come back.

/** @param {HTMLElement} rail */
export function createHiding(rail) {
  const root = document.documentElement;
  rail.id ||= 'bar-of-veil';
  let timer = 0;
  /** What had the focus before, to go back there. @type {Element | null} */
  let before = null;
  const hides = () => root.hasAttribute('data-bar-hide') && !root.hasAttribute('data-calm');
  const isOpen = () => root.hasAttribute('data-bar-open');
  const pill = h('button', { type: 'button', class: 'bar-pill', 'aria-controls': rail.id, 'aria-expanded': 'false', 'aria-label': t('Show the navigation'), title: t('Show the navigation (Alt + M)'), on: { click: () => { if (!close()) open(true); } } }, icon('panel-left'));
  const edge = h('div', { class: 'bar-edge', 'aria-hidden': 'true' });

  /** @param {boolean} enter whether the focus goes into it */
  const open = enter => {
    clearTimeout(timer);
    if (!isOpen()) before = document.activeElement;
    root.setAttribute('data-bar-open', '');
    pill.setAttribute('aria-expanded', 'true');
    if (enter) /** @type {HTMLElement | null} */ (rail.querySelector('[aria-current="page"]') || rail.querySelector('a, button'))?.focus({ preventScroll: true });
  };
  /** Return whether it was open. */
  const close = () => {
    clearTimeout(timer);
    if (!isOpen()) return false;
    const inside = rail.contains(document.activeElement);
    root.removeAttribute('data-bar-open');
    pill.setAttribute('aria-expanded', 'false');
    if (inside) /** @type {HTMLElement} */ (before instanceof HTMLElement && before.isConnected && before !== document.body ? before : pill).focus({ preventScroll: true });
    return true;
  };
  const later = () => { clearTimeout(timer); timer = setTimeout(() => { if (!rail.matches(':hover, :focus-within')) close(); }, LINGER); };

  edge.addEventListener('pointerenter', event => { if (hides() && event.pointerType === 'mouse') open(false); });
  edge.addEventListener('pointerleave', later);
  rail.addEventListener('pointerleave', () => { if (isOpen()) later(); });
  rail.addEventListener('pointerenter', () => clearTimeout(timer));
  rail.addEventListener('focusout', event => { if (isOpen() && event.relatedTarget instanceof Node && !rail.contains(event.relatedTarget) && event.relatedTarget !== pill) { before = null; close(); } });
  document.addEventListener('pointerdown', event => { if (isOpen() && event.target instanceof Node && ![rail, pill].some(part => part.contains(/** @type {Node} */ (event.target)))) { before = null; close(); } }, true);
  document.addEventListener('keydown', event => {
    if (event.code !== 'KeyM' || !event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.defaultPrevented || !hides()) return;
    event.preventDefault();
    if (!close()) open(true);
  });
  document.addEventListener('veil:prefs', () => { if (!hides()) close(); });
  return { pill, edge, close, /** For the menu button of a gamepad. Return whether it was hidden until now. */ reveal: () => { if (!hides() || isOpen()) return false; open(true); return true; } };
}
