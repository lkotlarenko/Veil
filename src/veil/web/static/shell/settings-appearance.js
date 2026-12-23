/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How Veil looks and is controlled on this device.

import { h } from '../kit/dom.js';
import { choiceField, switchField } from '../kit/form.js';
import { prefs, setPrefs, TEXT_SIZES } from '../kit/prefs.js';
import { barSection } from './settings-bar.js';
import { section } from './settings-parts.js';
import { themeStudio } from './themes.js';

const SIZE_NAMES = ['Normal', 'Large', 'Larger', 'Largest'];

function comfort() {
  return section('Easier to see and use', 'circle-person-arms-spread',
    choiceField({ label: 'Size of text and buttons', options: TEXT_SIZES.map((size, index) => [String(size), SIZE_NAMES[index]]), value: String(prefs.textSize), onChange: size => setPrefs({ textSize: Number(size) }) }),
    choiceField({ label: 'Contrast', options: [['system', 'Like this device'], ['high', 'High'], ['normal', 'Normal']], value: prefs.contrast, onChange: contrast => setPrefs({ contrast }) }),
    h('p', { class: 'soft small' }, 'High contrast works with every theme. It makes text, borders and the frame around the selected element stronger.'),
    choiceField({ label: 'Motion', options: [['system', 'Like this device'], ['less', 'Less'], ['full', 'Full']], value: prefs.motion, onChange: motion => setPrefs({ motion }) }),
    switchField({ label: 'Wide frame around the selected element', help: 'Helps with a keyboard or a gamepad, also from the sofa.', checked: prefs.strongFocus, onChange: strongFocus => setPrefs({ strongFocus }) }).element,
    h('p', { class: 'soft small' }, 'These choices apply only to this device.'));
}

function pictures() {
  const range = h('input', { type: 'range', class: 'range', min: 8, max: 60, step: 4, value: prefs.blurLevel, on: { input: () => setPrefs({ blurLevel: Number(range.value) }) } });
  return section('Pictures', 'image',
    switchField({ label: 'Blur pictures and videos', help: 'Useful when somebody is looking over your shoulder.', checked: prefs.blur, onChange: blur => setPrefs({ blur }) }).element,
    h('label', { class: 'field' }, h('span', { class: 'label' }, 'Strength of the blur'), range),
    h('p', { class: 'soft small' }, 'These choices apply only to this device.'));
}

function controls() {
  const keys = [['Arrow keys', 'Move'], ['Enter', 'Open or press'], ['Escape', 'Back'], ['/', 'Search'], ['[ and ]', 'Previous or next page'], ['+ and −', 'Scroll or zoom'],
    ['S, I, B, C, F, M', 'In the viewer: save, details, blur, subtitles, full screen, sound'], ['Space', 'In the viewer: play or pause']];
  return section('Controls', 'gamepad-2',
    choiceField({ label: 'On-screen keyboard', options: [['auto', 'With a gamepad'], ['always', 'Always'], ['never', 'Never']], value: prefs.keyboard, onChange: keyboard => setPrefs({ keyboard }) }),
    h('p', { class: 'soft' }, 'Connect a gamepad and press any button. The bottom of the page then shows what each button does.'),
    h('details', {}, h('summary', {}, 'Keyboard shortcuts'), h('ul', { class: 'list' }, keys.map(([key, text]) => h('li', {}, h('strong', { class: 'grow' }, key), h('span', { class: 'grow' }, text))))));
}

/** @param {() => import('./settings-addons.js').AddonList} list @param {(list: import('./settings-addons.js').AddonList) => void} use */
export function appearancePart(list, use) {
  const themes = themeStudio();
  const bar = barSection(list, use);
  return {
    element: h('div', { class: 'settings-part' }, themes.element, bar.element, comfort(), pictures(), controls()), stop: themes.stop, show: bar.draw,
    open: () => { bar.element.scrollIntoView({ block: 'start' }); /** @type {HTMLElement | null} */ (bar.element.querySelector('button'))?.focus({ preventScroll: true }); },
  };
}
