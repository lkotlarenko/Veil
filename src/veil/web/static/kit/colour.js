/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Chooses a colour with sliders or by typing it. Unlike the dialog of a browser, a gamepad can use it.

import { sliderField } from '../components/slider-field.js';
import { h } from './dom.js';
import { textField } from './form.js';
import { t } from './i18n.js';

/** @param {string} hex @returns {[number, number, number]} hue to 359, strength and lightness to 100 */
export function toHsl(hex) {
  const [r, g, b] = [1, 3, 5].map(at => parseInt(hex.slice(at, at + 2), 16) / 255);
  const [low, high] = [Math.min(r, g, b), Math.max(r, g, b)];
  const lightness = (low + high) / 2;
  const spread = high - low;
  if (!spread) return [0, 0, lightness * 100];
  const hue = high === r ? ((g - b) / spread + 6) % 6 : high === g ? (b - r) / spread + 2 : (r - g) / spread + 4;
  return [Math.round(hue * 60) % 360, spread / (1 - Math.abs(2 * lightness - 1)) * 100, lightness * 100];
}

/** @param {number} hue @param {number} strength @param {number} lightness */
export function fromHsl(hue, strength, lightness) {
  const [s, l] = [strength / 100, lightness / 100];
  const part = (/** @type {number} */ at) => { const k = (at + hue / 30) % 12; return l - s * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1)); };
  return `#${[0, 8, 4].map(at => Math.round(part(at) * 255).toString(16).padStart(2, '0')).join('')}`;
}

/**
 * @param {{ label: string, help: string, value: string, changed: (hex: string) => void }} options
 */
export function colourField({ label, help, value, changed }) {
  let [hue, strength, lightness] = toHsl(value);
  let now = value;
  const swatch = h('span', { class: 'swatch' });
  const typed = textField({ label: t`${label} as a number`, value, maxLength: 7, help: t('Six digits after #, such as #0a6157.') });
  /** @param {string} hex */
  const paint = hex => { now = hex; swatch.style.setProperty('--swatch', hex); typed.input.value = hex; };
  const moved = () => { paint(fromHsl(hue, strength, lightness)); changed(now); };
  const sliders = [
    sliderField({ label: t`${label}: colour`, min: 0, max: 359, value: hue, usual: hue, text: value => `${value}°`, changed: next => { hue = next; moved(); } }),
    sliderField({ label: t`${label}: strength`, min: 0, max: 100, value: Math.round(strength), usual: Math.round(strength), text: value => `${value} %`, changed: next => { strength = next; moved(); } }),
    sliderField({ label: t`${label}: lightness`, min: 0, max: 100, value: Math.round(lightness), usual: Math.round(lightness), text: value => `${value} %`, changed: next => { lightness = next; moved(); } }),
  ];
  /** Show a colour that did not come from this field. @param {string} hex */
  const set = hex => {
    if (hex === now) return;
    [hue, strength, lightness] = toHsl(hex);
    [hue, strength, lightness].forEach((part, at) => sliders[at].set(Math.round(part)));
    paint(hex);
  };
  typed.input.addEventListener('change', () => {
    const hex = `#${typed.input.value.trim().toLowerCase().replace(/^#/, '')}`;
    if (/^#[0-9a-f]{6}$/.test(hex)) { set(hex); changed(hex); } else typed.input.value = now;
  });
  paint(value);
  return {
    element: h('details', { class: 'colour' }, h('summary', {}, h('span', { class: 'row' }, swatch, h('span', { class: 'grow' }, h('strong', {}, label), h('span', { class: 'soft small' }, help)))),
      h('div', { class: 'stack fill' }, sliders.map(slider => slider.element), typed.element)),
    set,
  };
}
