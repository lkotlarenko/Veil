/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The on-screen keyboard and the gamepad are only loaded when somebody uses them.

import { attempt } from '../kit/attempt.js';
import { prefs } from '../kit/prefs.js';
import { fieldOf, setKeyboard } from './actions.js';
import { learn } from '../kit/i18n.js';

const keyboard = () => learn('shell').then(() => import('./keyboard.js'));

/** Get the on-screen keyboard the first time that a field asks for it. */
export function keyboardLater() {
  let loading = false;
  /** @param {HTMLInputElement | HTMLTextAreaElement} field */
  const open = field => attempt(async () => {
    loading = true;
    try {
      const { openKeyboard, startScreenKeyboard } = await keyboard();
      document.removeEventListener('focusin', watch);
      startScreenKeyboard();
      // Somebody may have gone on in the meantime.
      const now = document.activeElement;
      const wanted = fieldOf(now);
      if (wanted) openKeyboard(wanted); else if (field.isConnected && now === document.body) openKeyboard(field);
    } finally { loading = false; }
  });
  /** @param {FocusEvent} event */
  const watch = ({ target }) => {
    const field = prefs.keyboard === 'always' ? fieldOf(target) : null;
    if (!field) return;
    /** @type {HTMLElement} */ (target).inputMode = 'none'; // Keep the keyboard of the device away.
    if (!loading) void open(field);
  };
  setKeyboard(field => { if (!loading) void open(field); });
  document.addEventListener('focusin', watch);
}

/** Read gamepads as soon as there is one. Browsers only tell about it after somebody pressed a button on it. */
export function gamepadLater() {
  if (!('getGamepads' in navigator)) return;
  const load = () => {
    removeEventListener('gamepadconnected', load);
    learn('shell').then(() => import('./gamepad.js')).then(({ startGamepad }) => startGamepad(), () => addEventListener('gamepadconnected', load));
  };
  if ([...navigator.getGamepads()].some(pad => pad?.connected)) load(); else addEventListener('gamepadconnected', load);
}

/** Keep what somebody types while something is still loading. ``stop`` returns it. */
export function keepTyping() {
  let text = '';
  let enter = false;
  /** @param {KeyboardEvent} event */
  const keep = event => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
    if (event.key === 'Enter') enter = true;
    else if (event.key === 'Backspace') text = [...text].slice(0, -1).join('');
    else if ([...event.key].length === 1) text += event.key; else return;
    event.preventDefault();
    event.stopPropagation();
  };
  addEventListener('keydown', keep, true);
  return { stop: () => { removeEventListener('keydown', keep, true); return { text, enter }; } };
}
