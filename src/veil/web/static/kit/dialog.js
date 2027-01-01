/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Dialogs, messages, and which of them is on top.

import { button, fill, h, icon } from './dom.js';
import { t } from './i18n.js';

/** @typedef {{ element: HTMLDialogElement, body: HTMLElement, close: () => void, closed: Promise<void> }} Dialog */

/** @type {HTMLDialogElement[]} */
const open = [];
/** @type {Set<HTMLElement>} */
const floating = new Set();

/** The top dialog. The browser tells a little later that one was closed, and until then it does not count any more. */
const top = () => open.filter(element => element.open).at(-1);

/** The part of the page that can be used now: the top dialog or everything. */
export function currentScope() {
  return top() || document.body;
}

/**
 * Show an element above every dialog. Each new dialog would cover it, so it is
 * shown again then.
 * @param {HTMLElement} element
 */
export function keepOnTop(element) {
  floating.add(element);
}

function raise() {
  // Outside of the newest dialog, the browser ignores every click, also on the buttons of a message.
  const home = top() || document.body;
  if (region.parentElement !== home) { home.append(region); region.showPopover(); }
  for (const element of floating) {
    if (element.matches(':popover-open')) { element.hidePopover(); element.showPopover(); }
  }
}

/**
 * Show a dialog element. The focus goes to ``[data-first]`` and returns to
 * where it was when the dialog closes.
 * @param {HTMLDialogElement} element
 * @param {{ dismissible?: boolean }} [options]
 * @returns {Promise<void>} resolved when it is closed
 */
export function showModal(element, { dismissible = true } = {}) {
  const before = document.activeElement;
  document.body.append(element);
  element.showModal();
  open.push(element);
  raise();
  const first = /** @type {HTMLElement | null} */ (element.querySelector('[data-first]'));
  first?.focus();
  if (!dismissible) element.addEventListener('cancel', event => event.preventDefault());
  return new Promise(resolve => {
    element.addEventListener('close', () => {
      open.splice(open.indexOf(element), 1);
      raise(); // Messages move on before their dialog disappears.
      element.remove();
      if (before instanceof HTMLElement && before.isConnected) before.focus({ preventScroll: true });
      resolve();
    }, { once: true });
  });
}

/** Close the top dialog like the Escape key would. Returns false if there is none. */
export function dismissTop() {
  const element = top();
  if (!element) return false;
  if (element.dispatchEvent(new Event('cancel', { cancelable: true }))) element.close();
  return true;
}

/** Close all dialogs, for example because the page changes. */
export function closeAll() {
  for (const element of [...open].reverse()) if (element.open && !('locked' in element.dataset)) element.close();
}

/**
 * With ``top`` or ``foot``, only the content between them scrolls, for long lists. What is in ``top`` stays above it, such as a
 * search, and the buttons in ``foot`` below it.
 * @param {{ title: string, content: import('./dom.js').Child[], className?: string, top?: import('./dom.js').Child[], foot?: import('./dom.js').Child[] }} options
 * @returns {Dialog}
 */
export function openDialog({ title, content, className = '', top: above, foot }) {
  const id = `dialog-${Math.random().toString(36).slice(2)}`;
  const body = h('div', { class: 'dialog-body' }, content);
  const element = h('dialog', { class: `dialog ${className} ${above || foot ? 'listing' : ''}`, 'aria-labelledby': id },
    h('div', { class: 'dialog-head' }, h('h2', { id }, title),
      button({ label: t('Close'), icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => element.close() })),
    above && h('div', { class: 'dialog-top' }, above), body, foot && h('div', { class: 'dialog-foot dialog-actions' }, foot));
  element.addEventListener('click', event => { if (event.target === element) element.close(); });
  return { element, body, close: () => element.close(), closed: showModal(element) };
}

/**
 * Ask before something that cannot be undone.
 * @param {{ title: string, text: string, confirm: string }} options
 * @returns {Promise<boolean>}
 */
export async function ask({ title, text, confirm }) {
  let answer = false;
  const dialog = openDialog({ title, content: [
    h('p', {}, text),
    h('div', { class: 'dialog-actions' },
      button({ label: t('Cancel'), first: true, onClick: () => dialog.close() }),
      button({ label: confirm, kind: 'danger', onClick: () => { answer = true; dialog.close(); } })),
  ] });
  await dialog.closed;
  return answer;
}

const MAX_TOASTS = 3;
// Screen readers only notice news in a place that existed before, so this one is always there.
const region = h('div', { class: 'toasts', popover: 'manual', role: 'status', 'aria-live': 'polite' });
keepOnTop(region);
document.body.append(region);
region.showPopover();

/**
 * Show a short message.
 * @param {string} message
 * @param {{ problem?: boolean, action?: { label: string, run: () => void } }} [options]
 */
export function toast(message, { problem = false, action } = {}) {
  if (!region.isConnected) { (top() || document.body).append(region); region.showPopover(); }
  const element = h('div', { class: 'toast' }, icon(problem ? 'triangle-exclamation-point' : 'check'), h('span', {}, message),
    action && button({ label: action.label, onClick: () => { element.remove(); action.run(); } }));
  while (region.childElementCount >= MAX_TOASTS) region.firstElementChild?.remove();
  region.append(element);
  setTimeout(() => element.remove(), action || problem ? 9000 : 3500);
}

/**
 * The same friendly message wherever there is nothing to show. With ``page`` it is all there is to see.
 * @param {{ icon: string, title: string, text?: string, page?: boolean, action?: { label: string, icon?: string, run: () => void }, also?: { label: string, icon?: string, run: () => void } }} options ``also`` is a second way that is less usual
 */
export function emptyState({ icon: name, title, text, action, also, page = false }) {
  return h('div', { class: 'empty' }, icon(name), page ? h('h1', { tabIndex: -1 }, title) : h('h2', {}, title), text && h('p', { class: 'soft' }, text),
    action && h('div', { class: 'row' }, button({ label: action.label, icon: action.icon, kind: 'primary', first: true, onClick: action.run }), also && button({ label: also.label, icon: also.icon, onClick: also.run })));
}

/** @param {Element} element */
export function showLoading(element) {
  fill(element, h('div', { class: 'empty', role: 'status' }, icon('loader-circle', 'spinner'), h('p', { class: 'soft' }, t('Loading…'))));
}
