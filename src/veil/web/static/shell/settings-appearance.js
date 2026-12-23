/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How Veil looks and is controlled on this device.

import { h } from '../kit/dom.js';
import { choiceField, switchField } from '../kit/form.js';
import { prefs, setPrefs } from '../kit/prefs.js';
import { section } from './settings-parts.js';

function appearance() {
  const range = h('input', { type: 'range', class: 'range', min: 8, max: 60, step: 4, value: prefs.blurLevel, on: { input: () => setPrefs({ blurLevel: Number(range.value) }) } });
  return section('Appearance', 'palette',
    choiceField({ label: 'Colours', options: [['system', 'Like this device'], ['light', 'Light'], ['dark', 'Dark']], value: prefs.theme, onChange: theme => setPrefs({ theme }) }),
    switchField({ label: 'Blur pictures and videos', help: 'Useful when somebody is looking over your shoulder.', checked: prefs.blur, onChange: blur => setPrefs({ blur }) }).element,
    h('label', { class: 'field' }, h('span', { class: 'label' }, 'Strength of the blur'), range),
    h('p', { class: 'soft small' }, 'These choices apply only to this device.'));
}

function controls() {
  const keys = [['Arrow keys', 'Move'], ['Enter', 'Open or press'], ['Escape', 'Back'], ['/', 'Search'], ['[ and ]', 'Previous or next page'], ['+ and −', 'Scroll or zoom'],
    ['S, I, B, F, M', 'In the viewer: save, details, blur, full screen, sound'], ['Space', 'In the viewer: play or pause']];
  return section('Controls', 'gamepad-2',
    choiceField({ label: 'On-screen keyboard', options: [['auto', 'With a gamepad'], ['always', 'Always'], ['never', 'Never']], value: prefs.keyboard, onChange: keyboard => setPrefs({ keyboard }) }),
    h('p', { class: 'soft' }, 'Connect a gamepad and press any button. The bottom of the page then shows what each button does.'),
    h('details', {}, h('summary', {}, 'Keyboard shortcuts'), h('ul', { class: 'list' }, keys.map(([key, text]) => h('li', {}, h('strong', { class: 'grow' }, key), h('span', { class: 'grow' }, text))))));
}

export function appearancePart() {
  return { element: h('div', { class: 'settings-part' }, appearance(), controls()) };
}
