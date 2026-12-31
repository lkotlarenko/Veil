/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How Veil looks.

import { h } from '../kit/dom.js';
import { choiceField, switchField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { prefs, setPrefs, TEXT_SIZES } from '../kit/prefs.js';
import { section } from './settings-parts.js';
import { themeStudio } from './themes.js';

const SIZE_NAMES = [t('Normal'), t('Large'), t('Larger'), t('Largest')];

function comfort() {
  return section(t('Accessibility'), 'circle-person-arms-spread',
    choiceField({ label: t('Text and button size'), options: TEXT_SIZES.map((size, index) => [String(size), SIZE_NAMES[index]]), value: String(prefs.textSize), onChange: size => setPrefs({ textSize: Number(size) }) }),
    choiceField({ label: t('Contrast'), options: [['system', t('Match this device')], ['high', t('High')], ['normal', t('Normal')]], value: prefs.contrast, onChange: contrast => setPrefs({ contrast }) }),
    h('p', { class: 'soft small' }, t('High contrast works with every theme. It strengthens text, borders and the focus outline.')),
    switchField({ label: t('Thicker focus outline'), help: t('Makes the selected item easier to spot with a keyboard or gamepad.'), checked: prefs.strongFocus, onChange: strongFocus => setPrefs({ strongFocus }) }).element,
    h('p', { class: 'soft small' }, t('These settings apply to this device only.')));
}

function pictures() {
  const range = h('input', { type: 'range', class: 'range', min: 8, max: 60, step: 4, value: prefs.blurLevel, on: { input: () => setPrefs({ blurLevel: Number(range.value) }) } });
  return section(t('Privacy blur'), 'eye-off',
    switchField({ label: t('Blur pictures and videos'), help: t('Handy when others can see your screen.'), checked: prefs.blur, onChange: blur => setPrefs({ blur }) }).element,
    h('label', { class: 'field' }, h('span', { class: 'label' }, t('Blur strength')), range),
    h('p', { class: 'soft small' }, t('These settings apply to this device only.')));
}

/** How Veil looks. Theme, text and focus belong to the device, the layout to the person. @param {HTMLElement} shape @returns {import('./settings.js').Part} */
export function appearancePart(shape) {
  const themes = themeStudio();
  return { element: h('div', { class: 'settings-part' }, themes.element, shape, comfort(), pictures()), stop: themes.stop };
}
