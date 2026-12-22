/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Reads gamepads. It only runs while one is connected and the page is visible.

import { perform, setInputKind } from './actions.js';

/** @typedef {import('./actions.js').Action} Action */

/** Buttons of the standard layout. @type {Record<number, Action>} */
const BUTTONS = {
  0: 'confirm', 1: 'back', 2: 'extra', 3: 'search', 4: 'prevTab', 5: 'nextTab', 6: 'zoomOut', 7: 'zoomIn',
  9: 'menu', 12: 'up', 13: 'down', 14: 'left', 15: 'right',
};
const REPEATING = new Set(['up', 'down', 'left', 'right', 'zoomIn', 'zoomOut']);
const FIRST_REPEAT = 380;
const NEXT_REPEAT = 110;
const PRESSED = 0.5;
const DEAD_ZONE = 0.25;

/** @type {Map<string, number>} when a held button acts again */
const held = new Map();
let frame = 0;
let ready = false;

/** @param {Gamepad} pad */
function pressedActions(pad) {
  /** @type {Set<Action>} */
  const actions = new Set();
  pad.buttons.forEach((button, index) => {
    const action = BUTTONS[index];
    if (action && (button.pressed || button.value > PRESSED)) actions.add(action);
  });
  const [x = 0, y = 0] = pad.axes;
  if (Math.abs(x) > PRESSED || Math.abs(y) > PRESSED) {
    if (Math.abs(x) > Math.abs(y)) actions.add(x < 0 ? 'left' : 'right');
    else actions.add(y < 0 ? 'up' : 'down');
  }
  return actions;
}

/** @returns {Gamepad[]} */
function pads() {
  return /** @type {Gamepad[]} */ ([...navigator.getGamepads()].filter(pad => pad?.connected));
}

/** @param {number} now */
function read(now) {
  frame = 0;
  const connected = pads();
  if (!connected.length || document.hidden) { held.clear(); return; }
  frame = requestAnimationFrame(read);
  /** @type {Set<string>} */
  const down = new Set();
  for (const pad of connected) {
    for (const action of pressedActions(pad)) {
      const key = `${pad.index} ${action}`;
      down.add(key);
      const next = held.get(key);
      if (next !== undefined && (now < next || !REPEATING.has(action))) continue;
      held.set(key, now + (next === undefined ? FIRST_REPEAT : NEXT_REPEAT));
      if (!ready) continue;
      setInputKind('gamepad');
      document.documentElement.dataset.pad = padFamily(pad.id);
      perform(action, { repeated: next !== undefined });
    }
    const x = pad.axes[2] || 0;
    const y = pad.axes[3] || 0;
    if (Math.hypot(x, y) > DEAD_ZONE) { setInputKind('gamepad'); perform('pan', { x, y, repeated: true }); }
  }
  for (const key of held.keys()) if (!down.has(key)) held.delete(key);
  ready = true; // Buttons that were already held when Veil opened do nothing.
}

function start() {
  if (!frame && !document.hidden && pads().length) { ready = false; frame = requestAnimationFrame(read); }
}

/**
 * @param {string} id
 * @returns {'xbox' | 'playstation' | 'generic'}
 */
export function padFamily(id) {
  if (/054c|playstation|dualsense|dualshock|sony/i.test(id)) return 'playstation';
  return /045e|xbox|xinput/i.test(id) ? 'xbox' : 'generic';
}

export function startGamepad() {
  if (!navigator.getGamepads) return;
  addEventListener('gamepadconnected', start);
  document.addEventListener('visibilitychange', start);
  start();
}
