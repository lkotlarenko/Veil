/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Makes a whole theme from a base and one or two colours, for people who do not want to choose every colour.

import { t } from './i18n.js';
import { derive, toHex, toLab } from './theme.js';

/** @typedef {import('./theme.js').Theme} Theme */
/** @typedef {'light' | 'dark' | 'amoled' | 'sepia'} Base */
/** @typedef {'soft' | 'normal' | 'strong'} Feel */
/** @typedef {{ base: Base, accent: string, tint: string, corners: number, feel: Feel }} Recipe ``tint`` is empty, or the colour that the background gets a little of. */

/**
 * Lightness of the background, of cards and of text, and how much of a tint fits. Sepia has a colour of its own.
 * @type {Record<Base, { name: string, surface: number, raised: number, text: number, soft: number, most: number, own?: [number, number] }>}
 */
export const BASES = {
  light: { name: t('Light'), surface: 0.972, raised: 1, text: 0.235, soft: 0.36, most: 0.03 },
  dark: { name: t('Dark'), surface: 0.187, raised: 0.235, text: 0.95, soft: 0.84, most: 0.04 },
  amoled: { name: t('Black'), surface: 0, raised: 0.165, text: 0.94, soft: 0.82, most: 0.035 },
  sepia: { name: t('Sepia'), surface: 0.937, raised: 0.969, text: 0.32, soft: 0.42, most: 0.045, own: [0.004, 0.029] },
};
/** Good first choices. Any other colour is possible too. @type {Record<string, string>} */
export const ACCENTS = { teal: '#0c7a70', green: '#2b7743', blue: '#2866ab', purple: '#7549b3', pink: '#b02f7b', red: '#b3362b', orange: '#c46a12', yellow: '#c79a10', gray: '#5f6d6a' };
export const CORNERS = /** @type {const} */ ([[0, t('Sharp')], [50, t('Slightly rounded')], [100, t('Round')], [180, t('Fully rounded')]]);

/** @param {string} hex @param {number} most @returns {[number, number]} the two axes of its colour, but quiet */
function quiet(hex, most) {
  const [, a, b] = toLab(hex);
  const strength = Math.hypot(a, b);
  const part = strength > most ? most / strength : 1;
  return [a * part, b * part];
}

/** Everything is readable already: what would be hard to read is a little lighter or darker. @param {Recipe} recipe @param {string} name @param {Partial<Theme>} [more] @returns {Theme} */
export function fromRecipe({ base, accent, tint, corners, feel }, name, more = {}) {
  const { surface, raised, text, soft, most, own } = BASES[base];
  const [ownA, ownB] = own || [0, 0];
  const [tintA, tintB] = tint ? quiet(tint, own ? most / 2 : most) : [0, 0];
  const [a, b] = [ownA + tintA, ownB + tintB];
  // Pure black stays black: then the screen really switches these points off.
  return derive({
    density: 'comfortable', ...more, name, accent, roundness: corners, contrast: feel === 'strong' ? 'high' : 'normal',
    surface: toHex([surface, surface ? a : 0, surface ? b : 0]), raised: toHex([raised, a * 0.7, b * 0.7]), text: toHex([feel === 'soft' ? soft : text, a * 0.5, b * 0.5]),
  }).used;
}

/** The recipe that comes closest to a theme, so that somebody can go on from there. @param {Theme} theme @returns {Recipe} */
export function recipeOf(theme) {
  const [lightness, a, b] = toLab(theme.surface);
  const strength = Math.hypot(a, b);
  const warm = b > 0.02 && Math.abs(a) < b / 2;
  const base = lightness < 0.06 ? 'amoled' : lightness < 0.6 ? 'dark' : warm ? 'sepia' : 'light';
  const near = [...CORNERS].sort(([one], [other]) => Math.abs(one - theme.roundness) - Math.abs(other - theme.roundness))[0][0];
  const [text] = toLab(theme.text);
  const { text: usual, soft } = BASES[base];
  return {
    base, accent: theme.accent, tint: strength > 0.012 && base !== 'sepia' ? theme.surface : '', corners: near,
    feel: theme.contrast === 'high' ? 'strong' : Math.abs(text - soft) < Math.abs(text - usual) ? 'soft' : 'normal',
  };
}
