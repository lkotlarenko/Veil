/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How Veil looks on this device.

import { h } from '../kit/dom.js';
import { choiceField, switchField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { prefs, setPrefs, TEXT_SIZES } from '../kit/prefs.js';
import { section } from './settings-parts.js';
import { themeStudio } from './themes.js';

const SIZE_NAMES = [t('Normal'), t('Large'), t('Larger'), t('Largest')];

function comfort() {
  return section(t('Easier to see and use'), 'circle-person-arms-spread',
    choiceField({ label: t('Size of text and buttons'), options: TEXT_SIZES.map((size, index) => [String(size), SIZE_NAMES[index]]), value: String(prefs.textSize), onChange: size => setPrefs({ textSize: Number(size) }) }),
    choiceField({ label: t('Contrast'), options: [['system', t('Like this device')], ['high', t('High')], ['normal', t('Normal')]], value: prefs.contrast, onChange: contrast => setPrefs({ contrast }) }),
    h('p', { class: 'soft small' }, t('High contrast works with every theme. It makes text, borders and the frame around the selected element stronger.')),
    choiceField({ label: t('Motion'), options: [['system', t('Like this device')], ['less', t('Less')], ['full', t('Full')]], value: prefs.motion, onChange: motion => setPrefs({ motion }) }),
    switchField({ label: t('Wide frame around the selected element'), help: t('Helps with a keyboard or a gamepad, also from the sofa.'), checked: prefs.strongFocus, onChange: strongFocus => setPrefs({ strongFocus }) }).element,
    h('p', { class: 'soft small' }, t('These choices apply only to this device.')));
}

function pictures() {
  const range = h('input', { type: 'range', class: 'range', min: 8, max: 60, step: 4, value: prefs.blurLevel, on: { input: () => setPrefs({ blurLevel: Number(range.value) }) } });
  return section(t('Pictures'), 'image',
    switchField({ label: t('Blur pictures and videos'), help: t('Useful when somebody is looking over your shoulder.'), checked: prefs.blur, onChange: blur => setPrefs({ blur }) }).element,
    h('label', { class: 'field' }, h('span', { class: 'label' }, t('Strength of the blur')), range),
    h('p', { class: 'soft small' }, t('These choices apply only to this device.')));
}

/** The cards about how Veil looks. ``shape`` holds on all devices, the others on this one. @param {HTMLElement} shape */
export function lookCards(shape) {
  const themes = themeStudio();
  return { elements: [themes.element, comfort(), shape, pictures()], stop: themes.stop };
}
