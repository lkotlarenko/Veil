/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Shows which gamepad button does what, with the names of the connected one.

import { keepOnTop } from '../kit/dialog.js';
import { fill, h, svg } from '../kit/dom.js';

/** @type {Record<string, Record<string, string>>} */
const NAMES = {
  xbox: { south: 'A', east: 'B', west: 'X', north: 'Y', l1: 'LB', r1: 'RB', l2: 'LT', r2: 'RT', start: '☰', stick: 'RS' },
  playstation: { south: '✕', east: '○', west: '□', north: '△', l1: 'L1', r1: 'R1', l2: 'L2', r2: 'R2', start: '☰', stick: 'R' },
  generic: { l1: 'L1', r1: 'R1', l2: 'L2', r2: 'R2', start: '☰', stick: 'R' },
};
/** @type {Record<string, [number, number]>} */
const PLACES = { north: [12, 5], east: [19, 12], south: [12, 19], west: [5, 12] };

/** What the buttons do in each part of the page. @type {Record<string, [string[], string][]>} */
const SETS = {
  page: [[['south'], 'Select'], [['east'], 'Back'], [['l1', 'r1'], 'Switch page'], [['north'], 'Search'], [['start'], 'Settings']],
  grid: [[['south'], 'Open'], [['west'], 'Save'], [['east'], 'Back'], [['l2', 'r2'], 'Scroll'], [['north'], 'Search']],
  dialog: [[['south'], 'Select'], [['east'], 'Close']],
  viewer: [[['west'], 'Save'], [['north'], 'Details'], [['l2', 'r2'], 'Zoom or skip'], [['stick'], 'Move'], [['east'], 'Close']],
  keyboard: [[['south'], 'Type'], [['west'], 'Delete'], [['north'], 'Space'], [['l1', 'r1'], 'Move cursor'], [['start'], 'Done'], [['east'], 'Close']],
};

/** An addon can say what the buttons do on its page. @param {string} name @param {[string[], string][]} set */
export function definePrompts(name, set) { SETS[name] = set; }

const bar = h('div', { class: 'prompts', popover: 'manual', 'aria-hidden': 'true' });
keepOnTop(bar);

/** @param {string} place */
function glyph(place) {
  const family = document.documentElement.dataset.pad || 'generic';
  const name = NAMES[family][place];
  if (name) return h('span', { class: 'glyph' }, name);
  // Without known letters, show where the button is.
  const picture = svg('svg', { viewBox: '0 0 24 24', class: 'glyph-place' });
  for (const [key, [cx, cy]] of Object.entries(PLACES)) picture.append(svg('circle', { cx: `${cx}`, cy: `${cy}`, r: '4', class: key === place ? 'on' : '' }));
  return picture;
}

function update() {
  // The page of an addon by others shows its own ones.
  const active = document.documentElement.dataset.input === 'gamepad' && !(document.activeElement instanceof HTMLIFrameElement);
  if (!active) { if (bar.matches(':popover-open')) bar.hidePopover(); return; }
  if (!bar.isConnected) document.body.append(bar);
  const area = document.activeElement?.closest('[data-prompts]');
  const name = area instanceof HTMLElement ? area.dataset.prompts : document.activeElement?.closest('dialog') ? 'dialog' : 'page';
  fill(bar, (SETS[name || 'page'] || SETS.page).map(([places, label]) => h('span', { class: 'prompt' }, places.map(glyph), label)));
  if (!bar.matches(':popover-open')) bar.showPopover();
}

export function startPrompts() {
  document.addEventListener('veil:input', update);
  document.addEventListener('focusin', update);
}
