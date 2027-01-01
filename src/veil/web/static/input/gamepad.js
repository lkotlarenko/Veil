/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Reads gamepads. It only runs while one is connected and the page is visible.

import { keepOnTop } from '../kit/dialog.js';
import { h, svg } from '../kit/dom.js';
import { prefs } from '../kit/prefs.js';
import { perform, setInputKind } from './actions.js';
import { factor, padFamily, padSettings, speedOf, stick } from './pad.js';
import { gesture, isPressableAt } from './pointer.js';

/** @typedef {import('./actions.js').Action} Action */
/** @typedef {import('./pad.js').Job} Job */

/** @type {Record<number, Action>} */
const DIRECTIONS = { 12: 'up', 13: 'down', 14: 'left', 15: 'right' };
const REPEATING = new Set(['up', 'down', 'left', 'right', 'zoomIn', 'zoomOut']);
const FIRST_REPEAT = 380;
const NEXT_REPEAT = 110;
const PRESSED = 0.5;
/** Pixels in a second, with the stick all the way. */
const SCROLL = 1500;

let settings = padSettings(prefs.pad);
/** @type {Map<string, number>} when a held button acts again */
const held = new Map();
let frame = 0;
let ready = false;
let before = 0;
/** Where the pointer is. It is only there after somebody asked for it. */
const pointer = { on: false, x: 0, y: 0, holds: '', rest: [0, 0] };
/** @type {((index: number) => boolean) | null} */
let waiting = null;
/** @type {Set<(pads: Gamepad[]) => void>} */
const watchers = new Set();

const arrow = h('div', { class: 'pad-pointer', popover: 'manual', 'aria-hidden': 'true' },
  svg('svg', { viewBox: '0 0 24 24' }));
arrow.firstElementChild?.append(svg('path', { d: 'M4 2v17l4.5-4 3 7 3-1.3-3-6.7H18z' }));
keepOnTop(arrow);

function draw() {
  arrow.style.translate = `${Math.round(pointer.x)}px ${Math.round(pointer.y)}px`;
  arrow.classList.toggle('over', isPressableAt(pointer.x, pointer.y));
  arrow.classList.toggle('held', !!pointer.holds);
}

/** @param {boolean} on */
function showPointer(on) {
  if (on === pointer.on) return;
  pointer.on = on;
  document.documentElement.dataset.pointer = on ? 'on' : 'off';
  if (on) {
    if (!pointer.x && !pointer.y) Object.assign(pointer, { x: innerWidth / 2, y: innerHeight / 2 });
    if (!arrow.isConnected) document.body.append(arrow);
    keepInside();
    arrow.showPopover();
    draw();
    gesture({ do: 'move', x: pointer.x, y: pointer.y });
  } else {
    pointer.holds = '';
    gesture({ do: 'leave', x: 0, y: 0 });
    arrow.hidePopover();
  }
  document.dispatchEvent(new CustomEvent('veil:input'));
}

function keepInside() {
  pointer.x = Math.max(0, Math.min(innerWidth - 1, pointer.x));
  pointer.y = Math.max(0, Math.min(innerHeight - 1, pointer.y));
}

/** @returns {Gamepad[]} */
function pads() {
  return /** @type {Gamepad[]} */ ([...navigator.getGamepads()].filter(pad => pad?.connected));
}

/** @param {Gamepad} pad @returns {number[]} */
const pressedButtons = pad => pad.buttons.flatMap((button, index) => (button.pressed || button.value > PRESSED ? [index] : []));

/** What a pressed button stands for now. @param {number} index @returns {(Action | 'cursor' | 'press')[]} */
function meaning(index) {
  if (DIRECTIONS[index]) return [DIRECTIONS[index]];
  const jobs = /** @type {Job[]} */ (Object.keys(settings.buttons)).filter(job => settings.buttons[job] === index);
  if (pointer.on && (jobs.includes('click') || jobs.includes('confirm'))) return ['press'];
  return /** @type {(Action | 'cursor')[]} */ (jobs.filter(job => job !== 'click' && (job !== 'cursor' || settings.cursor !== 'off')));
}

/** @param {Action | 'cursor' | 'press'} action @param {string} key @param {boolean} repeated */
function act(action, key, repeated) {
  if (action === 'cursor') { showPointer(!pointer.on); return; }
  if (action === 'press') {
    if (pointer.holds) return;
    pointer.holds = key;
    gesture({ do: 'press', x: pointer.x, y: pointer.y });
    return;
  }
  if (pointer.on && action === 'extra') { gesture({ do: 'context', x: pointer.x, y: pointer.y }); return; }
  // The right stick moves the pointer now, and pressing it by accident must not show what is hidden.
  if (pointer.on && action === 'blur') return;
  if (pointer.on && ['up', 'down', 'left', 'right'].includes(action)) showPointer(false);
  perform(action, { repeated });
}

/** Move the pointer, scroll below it, or move what is shown. @param {Gamepad} pad @param {number} seconds */
function useSticks(pad, seconds) {
  const right = stick(pad.axes[2] || 0, pad.axes[3] || 0, settings.deadZone);
  const way = settings.invert ? -1 : 1;
  if (right.strength) {
    setInputKind('gamepad');
    if (!pointer.on && settings.cursor === 'stick') showPointer(true);
    if (!pointer.on) {
      const by = right.strength * factor(settings.scroll) * seconds * 60;
      perform('pan', { x: right.x * by, y: right.y * by * way, repeated: true });
      return;
    }
    const by = speedOf(right.strength, settings) * seconds;
    pointer.x += right.x * by;
    pointer.y += right.y * by;
    keepInside();
    gesture({ do: 'move', x: pointer.x, y: pointer.y });
  }
  if (!pointer.on) return;
  const left = stick(pad.axes[0] || 0, pad.axes[1] || 0, settings.deadZone);
  if (left.strength) {
    setInputKind('gamepad');
    const by = SCROLL * factor(settings.scroll) * left.strength ** 2 * seconds;
    // Pages scroll by whole pixels. What is left over counts next time.
    const wanted = [left.x * by + pointer.rest[0], left.y * by * way + pointer.rest[1]];
    const [x, y] = wanted.map(Math.trunc);
    pointer.rest = [wanted[0] - x, wanted[1] - y];
    if (x || y) gesture({ do: 'scroll', x, y, at: [pointer.x, pointer.y] });
  }
  if (left.strength || right.strength) draw();
}

/** @param {number} now */
function read(now) {
  frame = 0;
  const connected = pads();
  watchers.forEach(watch => watch(document.hidden ? [] : connected));
  if (!connected.length || document.hidden) { held.clear(); showPointer(false); return; }
  frame = requestAnimationFrame(read);
  // After a pause, nothing may jump.
  const seconds = Math.min(50, Math.max(0, now - before)) / 1000;
  before = now;
  /** @type {Set<string>} */
  const down = new Set();
  /** @param {string} key @param {() => (Action | 'cursor' | 'press')[]} actions @param {Gamepad} pad */
  const hold = (key, actions, pad) => {
    down.add(key);
    const next = held.get(key);
    if (next !== undefined && now < next) return;
    const all = next === undefined ? actions() : actions().filter(action => REPEATING.has(action));
    held.set(key, now + (next === undefined ? FIRST_REPEAT : NEXT_REPEAT));
    if (!ready || !all.length) return;
    document.documentElement.dataset.pad = settings.glyphs === 'auto' ? padFamily(pad.id) : settings.glyphs;
    setInputKind('gamepad');
    all.forEach(action => act(action, key, next !== undefined));
  };
  for (const pad of connected) {
    for (const index of pressedButtons(pad)) {
      const key = `${pad.index} ${index}`;
      if (!waiting) { hold(key, () => meaning(index), pad); continue; }
      const fresh = ready && !held.has(key);
      down.add(key);
      held.set(key, Infinity); // It does nothing else until it is released.
      const listener = waiting;
      if (fresh && !listener(index) && waiting === listener) waiting = null;
    }
    if (waiting) continue;
    const [x = 0, y = 0] = pad.axes;
    const far = Math.max(PRESSED, settings.deadZone / 100);
    if (!pointer.on && (Math.abs(x) > far || Math.abs(y) > far)) {
      const way = Math.abs(x) > Math.abs(y) ? (x < 0 ? 'left' : 'right') : y < 0 ? 'up' : 'down';
      hold(`${pad.index} ${way}`, () => [way], pad);
    }
    if (ready) useSticks(pad, seconds);
  }
  for (const key of held.keys()) {
    if (down.has(key)) continue;
    held.delete(key);
    if (pointer.holds === key) { pointer.holds = ''; gesture({ do: 'release', x: pointer.x, y: pointer.y }); draw(); }
  }
  if (pointer.on && pointer.holds) draw();
  ready = true; // Buttons that were already held when Veil opened do nothing.
}

function start() {
  if (!frame && !document.hidden && pads().length) { ready = false; before = performance.now(); frame = requestAnimationFrame(read); }
}

/** Learn what the gamepads do while something shows it. @param {(pads: Gamepad[]) => void} watch @returns {() => void} the way to stop */
export function watchPads(watch) {
  watchers.add(watch);
  watch('getGamepads' in navigator ? pads() : []);
  return () => watchers.delete(watch);
}

/**
 * Get the buttons that somebody presses, which do nothing else meanwhile. It ends as soon as ``found`` returns false.
 * @param {(index: number) => boolean} found @returns {() => void} the way to stop
 */
export function waitForButton(found) {
  waiting = found;
  return () => { if (waiting === found) waiting = null; };
}

let started = false;

/** Read the gamepads from now on. It starts once, however often somebody asks. */
export function startGamepad() {
  if (started || !('getGamepads' in navigator)) return;
  started = true;
  addEventListener('gamepadconnected', start);
  document.addEventListener('visibilitychange', start);
  document.addEventListener('veil:prefs', () => {
    settings = padSettings(prefs.pad);
    if (settings.cursor === 'off') showPointer(false);
    if (settings.glyphs !== 'auto') document.documentElement.dataset.pad = settings.glyphs;
    else { const [pad] = pads(); if (pad) document.documentElement.dataset.pad = padFamily(pad.id); }
  });
  // A real mouse, a finger or a key takes over.
  document.addEventListener('pointermove', event => { if (pointer.on && event.isTrusted && (event.movementX || event.movementY)) showPointer(false); }, true);
  document.addEventListener('veil:input', () => { if (pointer.on && document.documentElement.dataset.input !== 'gamepad') showPointer(false); });
  addEventListener('resize', () => { if (pointer.on) { keepInside(); draw(); } });
  start();
}
