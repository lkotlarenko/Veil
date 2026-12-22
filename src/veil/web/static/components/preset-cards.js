/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A few choices as cards, each with a sentence that explains it.

import { h, icon } from '../kit/dom.js';

/**
 * @typedef {{ id: string, name: string, help: string, icon?: string }} Preset
 * @param {{ label: string, presets: Preset[], value: string, onChange: (id: string) => void }} options
 */
export function presetCards({ label, presets, value, onChange }) {
  const cards = presets.map(preset => h('button', {
    type: 'button', class: 'preset', 'aria-pressed': preset.id === value,
    on: { click: () => { cards.forEach((card, index) => card.setAttribute('aria-pressed', String(presets[index] === preset))); onChange(preset.id); } },
  }, preset.icon && icon(preset.icon), h('span', { class: 'grow stack stack-none' }, h('strong', {}, preset.name), h('span', { class: 'soft small' }, preset.help)), icon('circle-check', 'tick')));
  return h('div', { class: 'field wide' }, h('span', { class: 'label' }, label), h('div', { class: 'presets', role: 'group', 'aria-label': label }, cards));
}
