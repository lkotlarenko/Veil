/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Shows which gamepad button does what, with the names of the connected one.

import { keepOnTop } from '../kit/dialog.js';
import { fill, h, svg } from '../kit/dom.js';
import { prefs } from '../kit/prefs.js';
import { NAMES, padSettings, placeNow } from './pad.js';

/** Where a button is, for one that has no name. @type {Record<string, [number, number]>} */
const SPOTS = { north: [12, 5], east: [19, 12], south: [12, 19], west: [5, 12] };

/** What the buttons do in each part of the page. @type {Record<string, [string[], string][]>} */
const SETS = {
  page: [[['south'], 'Select'], [['east'], 'Back'], [['l1', 'r1'], 'Switch page'], [['north'], 'Search'], [['start'], 'Settings']],
  grid: [[['south'], 'Open'], [['west'], 'Save'], [['east'], 'Back'], [['l2', 'r2'], 'Scroll'], [['north'], 'Search']],
  dialog: [[['south'], 'Select'], [['east'], 'Close']],
  viewer: [[['west'], 'Save'], [['north'], 'Details'], [['l2', 'r2'], 'Zoom or skip'], [['r3stick'], 'Move'], [['east'], 'Close']],
  pointer: [[['r3stick'], 'Move'], [['south'], 'Click, or hold and drag'], [['west'], 'More'], [['l3stick'], 'Scroll'], [['select'], 'Hide the pointer'], [['east'], 'Back']],
  keyboard: [[['south'], 'Type'], [['west'], 'Delete'], [['north'], 'Space'], [['l1', 'r1'], 'Move cursor'], [['start'], 'Done'], [['east'], 'Close']],
};

/** An addon can say what the buttons do on its page. @param {string} name @param {[string[], string][]} set */
export function definePrompts(name, set) { SETS[name] = set; }

const bar = h('div', { class: 'prompts', popover: 'manual', 'aria-hidden': 'true' });
keepOnTop(bar);

/** The picture of a button. Without known letters, it shows where the button is. @param {string} place @param {string} family */
export function glyph(place, family) {
  const name = NAMES[/** @type {keyof typeof NAMES} */ (family)][place];
  if (name) return h('span', { class: 'glyph' }, name);
  if (!SPOTS[place]) return h('span', { class: 'glyph' }, place);
  const picture = svg('svg', { viewBox: '0 0 24 24', class: 'glyph-place', 'aria-hidden': 'true' });
  for (const [key, [cx, cy]] of Object.entries(SPOTS)) picture.append(svg('circle', { cx: `${cx}`, cy: `${cy}`, r: '4', class: key === place ? 'on' : '' }));
  return picture;
}

function update() {
  // The page of an addon by others shows its own ones.
  const active = document.documentElement.dataset.input === 'gamepad' && !(document.activeElement instanceof HTMLIFrameElement);
  if (!active) { if (bar.matches(':popover-open')) bar.hidePopover(); return; }
  if (!bar.isConnected) document.body.append(bar);
  const root = document.documentElement.dataset;
  const settings = padSettings(prefs.pad);
  const family = root.pad && Object.hasOwn(NAMES, root.pad) ? root.pad : 'generic';
  const area = document.activeElement?.closest('[data-prompts]');
  const name = root.pointer === 'on' ? 'pointer' : area instanceof HTMLElement ? area.dataset.prompts : document.activeElement?.closest('dialog') ? 'dialog' : 'page';
  fill(bar, (SETS[name || 'page'] || SETS.page).map(([places, label]) => h('span', { class: 'prompt' }, places.map(place => glyph(placeNow(place, settings), family)), label)));
  if (!bar.matches(':popover-open')) bar.showPopover();
  // From now on there is always room for it. If that came and went, the page would jump under a finger that just touches it.
  root.hints = 'seen';
}

export function startPrompts() {
  document.addEventListener('veil:input', update);
  document.addEventListener('focusin', update);
  document.addEventListener('veil:prefs', update);
}
