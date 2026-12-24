/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Goes to one entry of a list. An addon marks it with ``data-item``, and its address ends with the same text.

const LONGEST = 4000;

/** @param {Element} root @param {string} path */
function look(root, path) {
  const item = /** @type {HTMLElement | null} */ (root.querySelector(`[data-item="${CSS.escape(path)}"]`));
  if (!item) return false;
  const target = /** @type {HTMLElement} */ (item.matches('a, button') ? item : item.querySelector('a, button:not([hidden], [disabled])') || item);
  if (target === item && !item.matches('a, button')) item.tabIndex = -1;
  target.focus({ preventScroll: true });
  item.scrollIntoView({ block: 'center' });
  item.classList.add('pointed');
  item.addEventListener('animationend', () => item.classList.remove('pointed'), { once: true });
  return true;
}

/**
 * Focus an entry and mark it for a moment. If the list is still loading, it waits a little, unless somebody does something else.
 * @param {Element} root @param {string} path @returns {{ found: boolean, stop: () => void }}
 */
export function pointAt(root, path) {
  if (look(root, path)) return { found: true, stop: () => {} };
  const watcher = new MutationObserver(() => { if (look(root, path)) stop(); });
  const late = setTimeout(() => stop(), LONGEST);
  const stop = () => { watcher.disconnect(); clearTimeout(late); for (const kind of ['pointerdown', 'keydown', 'veil:action']) removeEventListener(kind, stop, true); };
  watcher.observe(root, { childList: true, subtree: true });
  for (const kind of ['pointerdown', 'keydown', 'veil:action']) addEventListener(kind, stop, true);
  return { found: false, stop };
}
