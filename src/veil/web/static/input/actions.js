/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Touch, mouse, keyboard and gamepad all end up as the same few actions.
//
// An action is sent as a "veil:action" event from the focused element upwards.
// Whatever handles it calls preventDefault(). Otherwise the usual thing happens.

import { currentScope, dismissTop, toast } from '../kit/dialog.js';
import { t } from '../kit/i18n.js';
import { prefs, setPrefs } from '../kit/prefs.js';
import { focusElement, moveFocus } from './focus.js';

/**
 * @typedef {'up' | 'down' | 'left' | 'right' | 'confirm' | 'back' | 'extra' | 'search'
 *   | 'prevTab' | 'nextTab' | 'menu' | 'keyboard' | 'zoomIn' | 'zoomOut' | 'pan' | 'blur'} Action
 * @typedef {{ action: Action, x: number, y: number, repeated: boolean }} ActionDetail
 */

/** Whether this is a Mac, where the command key does what elsewhere the control key does. */
export const isMac = /mac|iphone|ipad/i.test(navigator.platform);
const NOT_TEXT = new Set(['checkbox', 'radio', 'range', 'button', 'submit', 'file', 'color']);

/**
 * @param {unknown} element
 * @returns {element is HTMLInputElement | HTMLTextAreaElement}
 */
export function isTextField(element) {
  return element instanceof HTMLTextAreaElement || (element instanceof HTMLInputElement && !NOT_TEXT.has(element.type));
}

/**
 * The text field that belongs to an element. A page for formatted texts has a field of its own, which holds the paragraph
 * with the cursor. ``data-typing`` has its id, so the on-screen keyboard works there, too.
 * @param {unknown} element @returns {HTMLInputElement | HTMLTextAreaElement | null}
 */
export function fieldOf(element) {
  if (isTextField(element)) return element;
  const page = element instanceof Element ? element.closest('[data-typing]') : null;
  const field = page instanceof HTMLElement ? document.getElementById(page.dataset.typing || '') : null;
  return isTextField(field) ? field : null;
}

const OWN_ARROWS = 'select, input:is([type="number"], [type="date"], [type="time"], [type="datetime-local"], [type="month"], [type="week"], [type="radio"])';

/** A gamepad cannot open the list of a browser, so it goes from one choice to the next. @param {HTMLSelectElement} select @param {1 | -1} step */
function nextChoice(select, step) {
  const choices = [...select.options].filter(option => !option.disabled);
  if (select.disabled || !choices.length) return;
  const at = choices.indexOf(select.options[select.selectedIndex]);
  select.value = choices[(at + step + choices.length) % choices.length].value;
  for (const kind of ['input', 'change']) select.dispatchEvent(new Event(kind, { bubbles: true }));
}

/** @type {(field: HTMLInputElement | HTMLTextAreaElement) => void} */
let openKeyboard = () => {};
/** ``edge`` learns that there is nothing more in a direction. @type {{ switchTab: (step: number) => void, menu: () => void, back: () => void, search?: () => void, edge?: (direction: import('./focus.js').Direction) => void }} */
let page = { switchTab: () => {}, menu: () => {}, back: () => {} };

/** @param {typeof openKeyboard} open */
export function setKeyboard(open) { openKeyboard = open; }

/** @param {typeof page} handlers what the shell does */
export function setPageActions(handlers) { page = handlers; }

/**
 * Do what the user asked for.
 * @param {Action} action
 * @param {{ x?: number, y?: number, repeated?: boolean }} [more]
 */
export function perform(action, { x = 0, y = 0, repeated = false } = {}) {
  const scope = currentScope();
  const active = document.activeElement;
  const target = active && scope.contains(active) ? active : scope;
  const event = new CustomEvent('veil:action', { bubbles: true, cancelable: true, detail: { action, x, y, repeated } });
  if (target.dispatchEvent(event)) usual(action, target, y);
}

/**
 * Handle actions of an element and everything inside it. The handler returns
 * true if it did something.
 * @param {EventTarget} element
 * @param {(detail: ActionDetail) => boolean | void} handler
 */
export function onAction(element, handler) {
  element.addEventListener('veil:action', event => {
    if (event.defaultPrevented) return;
    if (handler(/** @type {CustomEvent<ActionDetail>} */ (event).detail)) event.preventDefault();
  });
}

/** What a browser does by itself when somebody presses a field, but not for a gamepad. @param {Element} element @returns {boolean} whether it was a field */
export function openFor(element) {
  const near = element.closest('button, a[href], label, input, textarea, select');
  const field = near instanceof HTMLLabelElement ? near.control : near || fieldOf(element);
  if (isTextField(field) && !field.disabled) openKeyboard(field);
  else if (field instanceof HTMLSelectElement && !field.multiple) nextChoice(field, 1);
  else return false;
  return true;
}

/** Open the keyboard for the field that is selected, or for the one that is most likely meant. */
function keyboardHere() {
  const scope = currentScope();
  const active = document.activeElement;
  const seen = (/** @type {string} */ kind) => [...scope.querySelectorAll(kind)].find(field => isTextField(field) && !field.disabled && field.checkVisibility() && !field.closest('[inert]'));
  const field = fieldOf(active) || seen('[data-search]') || seen('input, textarea');
  if (!isTextField(field)) return;
  if (field === active || !fieldOf(active)) focusElement(field);
  openKeyboard(field);
}

/**
 * @param {Action} action
 * @param {Element} target
 * @param {number} y
 */
function usual(action, target, y) {
  switch (action) {
    case 'left':
    case 'right':
      if (target instanceof HTMLInputElement && target.type === 'range') {
        if (action === 'left') target.stepDown(); else target.stepUp();
        target.dispatchEvent(new Event('input', { bubbles: true }));
        target.dispatchEvent(new Event('change', { bubbles: true }));
        break;
      }
      if (target instanceof HTMLSelectElement && !target.multiple) { nextChoice(target, action === 'left' ? -1 : 1); break; }
      if (!moveFocus(action) && currentScope() === document.body) page.edge?.(action);
      break;
    case 'up':
    case 'down':
      if (!moveFocus(action) && currentScope() === document.body) page.edge?.(action);
      break;
    case 'confirm':
      if (target !== currentScope() && !openFor(target) && target instanceof HTMLElement) target.click();
      break;
    case 'back':
      if (!dismissTop()) page.back();
      break;
    case 'search': {
      if (currentScope() === document.body && page.search) { page.search(); break; }
      const field = /** @type {HTMLElement | null} */ (currentScope().querySelector('[data-search]'));
      if (field) focusElement(field);
      break;
    }
    case 'prevTab':
    case 'nextTab':
      if (currentScope() === document.body) page.switchTab(action === 'nextTab' ? 1 : -1);
      break;
    case 'menu':
      if (currentScope() === document.body) page.menu();
      break;
    case 'keyboard':
      keyboardHere();
      break;
    case 'blur':
      setPrefs({ blur: !prefs.blur });
      toast(prefs.blur ? t('Pictures and videos are blurred.') : t('Pictures and videos are clear again.'));
      break;
    case 'zoomIn':
    case 'zoomOut':
      scroller(target).scrollBy({ top: (action === 'zoomIn' ? 0.8 : -0.8) * innerHeight });
      break;
    case 'pan':
      scroller(target).scrollBy({ top: y * 24 });
      break;
    default:
  }
}

/** @param {Element} target */
function scroller(target) {
  return target.closest('.dialog-body') || currentScope().querySelector('.dialog-body') || document.scrollingElement || document.documentElement;
}

/** @type {Record<string, Action>} */
const KEYS = {
  ArrowUp: 'up', ArrowDown: 'down', ArrowLeft: 'left', ArrowRight: 'right',
  '+': 'zoomIn', '=': 'zoomIn', '-': 'zoomOut', '[': 'prevTab', ']': 'nextTab', '/': 'search',
};

/** @typedef {'touch' | 'mouse' | 'keyboard' | 'gamepad'} InputKind */

/** @param {InputKind} kind */
export function setInputKind(kind) {
  const root = document.documentElement;
  if (root.dataset.input === kind) return;
  root.dataset.input = kind;
  document.dispatchEvent(new CustomEvent('veil:input'));
}

export function startKeyboardAndPointer() {
  document.addEventListener('pointerdown', event => { if (event.isTrusted) setInputKind(event.pointerType === 'mouse' ? 'mouse' : 'touch'); }, true);
  document.addEventListener('keydown', event => {
    if (event.isTrusted && !['Shift', 'Control', 'Alt', 'Meta'].includes(event.key)) setInputKind('keyboard');
    // It also works while somebody types. A browser would do something else with it.
    if (event.key.toLowerCase() === 'k' && (isMac ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey) && !event.altKey && !event.shiftKey && !event.defaultPrevented) {
      event.preventDefault();
      if (!event.repeat) perform('search');
      return;
    }
    const writes = event.target instanceof HTMLElement && event.target.isContentEditable; // All signs belong to the text.
    if (writes && event.key !== 'Escape') return;
    if (event.defaultPrevented || event.ctrlKey || event.altKey || event.metaKey || event.isComposing) return;
    const target = event.target;
    const typing = isTextField(target);
    if (event.key === 'Escape') {
      if (target instanceof HTMLSelectElement && currentScope() !== document.body) return; // It may only close its list.
      event.preventDefault();
      // Left to itself, a browser closes a dialog at the second press, even if the dialog wants to stay.
      if (!dismissTop()) perform('back');
      return;
    }
    const action = KEYS[event.key];
    if (!action) return;
    // The browser changes these with the arrows, up and down as well.
    if (event.key.startsWith('Arrow') && target instanceof Element && target.matches(OWN_ARROWS)) return;
    if (typing && (target instanceof HTMLTextAreaElement || !['up', 'down'].includes(action))) return;
    if (target instanceof HTMLInputElement && target.type === 'range' && ['left', 'right'].includes(action)) return;
    event.preventDefault();
    perform(action, { repeated: event.repeat });
  });
}
