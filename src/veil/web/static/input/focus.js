/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Moves the focus in a direction, like on a TV.

import { currentScope } from '../kit/dialog.js';

const FOCUSABLE = 'button:not(:disabled), a[href], summary, input:not(:disabled), textarea:not(:disabled), [tabindex="0"], iframe';

/** @typedef {'up' | 'down' | 'left' | 'right'} Direction */

/** @param {Element} element */
function isVisible(element) {
  const box = element.getBoundingClientRect();
  if (!box.width || !box.height) return false;
  return element.checkVisibility ? element.checkVisibility({ visibilityProperty: true }) : true;
}

/**
 * @param {ParentNode} scope
 * @returns {HTMLElement[]}
 */
export function focusables(scope) {
  return /** @type {HTMLElement[]} */ ([...scope.querySelectorAll(FOCUSABLE)])
    .filter(element => element.tabIndex >= 0 && !element.closest('[inert]') && isVisible(element));
}

/** @param {HTMLElement} element */
export function focusElement(element) {
  element.focus({ preventScroll: true });
  element.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}

/** Focus the best starting point of the current view. */
export function focusFirst() {
  const scope = currentScope();
  const inMain = scope.querySelector('main') || scope;
  const target = /** @type {HTMLElement[]} */ ([...inMain.querySelectorAll('[data-first]')]).find(isVisible) || focusables(inMain)[0] || focusables(scope)[0];
  if (target) focusElement(target);
}

/** @typedef {{ element: HTMLElement, box: DOMRect, gap: number, aside: number, offset: number }} Candidate */

/**
 * Describe a box that lies in a direction, or return null if it lies elsewhere.
 * ``gap`` is the way to go, ``aside`` how far the box is out of line.
 * @param {DOMRect} from
 * @param {HTMLElement} element
 * @param {Direction} direction
 * @returns {Candidate | null}
 */
function lookAhead(from, element, direction) {
  const to = element.getBoundingClientRect();
  const around = to.left <= from.left && to.right >= from.right && to.top <= from.top && to.bottom >= from.bottom;
  if (around) return null;
  const [start, end, otherStart, otherEnd] = direction === 'left' || direction === 'right'
    ? /** @type {const} */ (['left', 'right', 'top', 'bottom'])
    : /** @type {const} */ (['top', 'bottom', 'left', 'right']);
  const forward = direction === 'right' || direction === 'down';
  const ahead = forward ? to[start] + to[end] - from[start] - from[end] : from[start] + from[end] - to[start] - to[end];
  if (ahead <= 2) return null;
  // Boxes that only touch are not in one line.
  const aside = Math.max(0, to[otherStart] - from[otherEnd] + 1, from[otherStart] - to[otherEnd] + 1);
  const overlaps = forward ? to[start] < from[end] - 1 : to[end] > from[start] + 1;
  if (overlaps && aside > 0) return null; // Beside the current one, not ahead of it.
  return {
    element, box: to, aside,
    gap: Math.max(0, forward ? to[start] - from[end] : from[start] - to[end]),
    offset: Math.abs(to[otherStart] + to[otherEnd] - from[otherStart] - from[otherEnd]) / 2,
  };
}

/**
 * Up and down go to the next row, whatever is in it, so that nothing is ever
 * skipped. Left and right stay in the row.
 * @param {Candidate[]} candidates
 * @param {Direction} direction
 * @param {boolean} inside whether they are in the same region
 */
function choose(candidates, direction, inside) {
  let row = candidates;
  if (direction === 'up' || direction === 'down') {
    const nearest = candidates.reduce((best, item) => (item.gap < best.gap ? item : best));
    row = candidates.filter(item => item.gap < nearest.gap + nearest.box.height / 2);
  } else if (inside) row = candidates.filter(item => item.aside === 0);
  /** @param {Candidate} item */
  const score = item => (direction === 'left' || direction === 'right' ? item.gap : 0) + item.aside * 3 + item.offset * 0.05;
  return row.length ? row.reduce((best, item) => (score(item) < score(best) ? item : best)).element : null;
}

/**
 * Move to the nearest element in a direction. The navigation and the page are
 * separate regions, which are only left if there is nothing more inside.
 * Up and down also stay in a ``data-column`` as long as they can, for example in tools next to a picture.
 * @param {Direction} direction
 * @returns {boolean} whether there was one
 */
export function moveFocus(direction) {
  const scope = currentScope();
  const current = document.activeElement;
  if (!(current instanceof HTMLElement) || current === document.body || !scope.contains(current) || current.tabIndex < 0 || !isVisible(current)) {
    // A page can jump to a whole section. Then go on inside of it, and not at the top of the page.
    const inside = current instanceof HTMLElement && current.matches('section, article') && scope.contains(current) ? focusables(current)[0] : null;
    if (inside) focusElement(inside); else focusFirst();
    return true;
  }
  const from = current.getBoundingClientRect();
  const region = current.closest('[data-region]');
  const all = /** @type {Candidate[]} */ (focusables(scope).filter(element => element !== current).map(element => lookAhead(from, element, direction)).filter(Boolean));
  const column = (direction === 'up' || direction === 'down') && current.closest('[data-column]');
  const below = column ? all.filter(item => column.contains(item.element)) : [];
  const inside = below.length ? below : all.filter(item => item.element.closest('[data-region]') === region);
  const outside = all.filter(item => !inside.includes(item));
  const target = (inside.length && choose(inside, direction, true)) || (outside.length && choose(outside, direction, false));
  if (!target) return false;
  focusElement(target);
  return true;
}
