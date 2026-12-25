/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Makes all colours of Veil from the few that somebody chose, so that everything stays readable.

import { t } from './i18n.js';

/**
 * What somebody chooses. Everything else follows from it.
 * @typedef {{ name: string, accent: string, surface: string, raised: string, text: string, roundness: number, density: 'comfortable' | 'compact', contrast: 'normal' | 'high' }} Theme
 * @typedef {[number, number, number]} Lab lightness from 0 to 1, and two axes of colour
 */

const HEX = /^#[0-9a-f]{6}$/;
export const COLOURS = /** @type {const} */ (['accent', 'surface', 'raised', 'text']);
/** A background may not come closer to the middle, where neither dark nor light text is readable. */
const LIMITS = { normal: { light: 0.83, dark: 0.37 }, high: { light: 0.88, dark: 0.32 } };
const MIDDLE = 0.6;
const ROUNDING = 0.005; // Eight bits for each colour are not exact.
const MAX_ROUNDS = 8;

// --- Colours ---

/** @param {number} value */
const linear = value => (value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
/** @param {number} value */
const gamma = value => (value <= 0.0031308 ? value * 12.92 : 1.055 * value ** (1 / 2.4) - 0.055);
/** @param {number} value @param {number} low @param {number} high */
const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
/** @param {string} hex */
const channels = hex => [1, 3, 5].map(at => linear(parseInt(hex.slice(at, at + 2), 16) / 255));

/** @param {string} hex @returns {Lab} */
export function toLab(hex) {
  const [r, g, b] = channels(hex);
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
}

/** @param {Lab} lab @returns {number[]} may lie outside of what a screen can show */
function toLinear([lightness, a, b]) {
  const l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (lightness - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s, -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
}

/** The nearest colour that a screen can show: with the same lightness, but less colourful. @param {Lab} lab */
export function toHex([lightness, a, b]) {
  const fits = (/** @type {number} */ part) => toLinear([lightness, a * part, b * part]).every(value => value > -0.0005 && value < 1.0005);
  let part = 1;
  if (!fits(1)) {
    let low = 0;
    for (let step = 0; step < 18; step += 1) { const middle = (low + part) / 2; if (fits(middle)) low = middle; else part = middle; }
    part = low;
  }
  return `#${toLinear([lightness, a * part, b * part]).map(value => Math.round(gamma(clamp(value, 0, 1)) * 255).toString(16).padStart(2, '0')).join('')}`;
}

/** @param {string} hex */
function brightness(hex) { const [r, g, b] = channels(hex); return 0.2126 * r + 0.7152 * g + 0.0722 * b; }

/** The contrast after WCAG, from 1 to 21. @param {string} one @param {string} other */
export function contrast(one, other) {
  const [dark, light] = [brightness(one), brightness(other)].sort((a, b) => a - b);
  return (light + 0.05) / (dark + 0.05);
}

/** @param {string} one @param {string} other @param {number} part of the other */
function mix(one, other, part) {
  const [first, second] = [toLab(one), toLab(other)];
  return toHex(/** @type {Lab} */ (first.map((value, at) => value * (1 - part) + second[at] * part)));
}

/** @param {string} hex @param {number} amount */
function lighten(hex, amount) { const [l, a, b] = toLab(hex); return toHex([clamp(l + amount, 0, 1), a, b]); }

/** @param {string} hex @param {string[]} grounds */
const weakest = (hex, grounds) => Math.min(...grounds.map(ground => contrast(hex, ground)));

/**
 * Keep a colour if it can be read on all grounds. Otherwise change its lightness as little as possible.
 * @param {string} hex @param {string[]} grounds @param {number} ratio @param {boolean} dark whether the grounds are dark
 */
function readable(hex, grounds, ratio, dark) {
  if (weakest(hex, grounds) >= ratio) return hex;
  const [lightness, a, b] = toLab(hex);
  let [bad, good] = [lightness, dark ? 1 : 0];
  for (let step = 0; step < 14; step += 1) {
    const middle = (bad + good) / 2;
    if (weakest(toHex([middle, a, b]), grounds) >= ratio) good = middle; else bad = middle;
  }
  return toHex([good, a, b]);
}

// --- Themes ---

/** Whether something is a complete theme. A page never trusts what it finds in its storage. @param {any} theme @returns {theme is Theme} */
export function isTheme(theme) {
  return !!theme && typeof theme === 'object' && typeof theme.name === 'string' && COLOURS.every(name => typeof theme[name] === 'string' && HEX.test(theme[name]))
    && Number.isInteger(theme.roundness) && theme.roundness >= 0 && theme.roundness <= 200 && ['comfortable', 'compact'].includes(theme.density) && ['normal', 'high'].includes(theme.contrast);
}

/** @param {string} hex */
export const isDark = hex => toLab(hex)[0] < MIDDLE;

/** @param {string} hex @param {boolean} dark @param {{ light: number, dark: number }} limits */
function asGround(hex, dark, limits) {
  const [l, a, b] = toLab(hex);
  const wanted = dark ? Math.min(l, limits.dark) : Math.max(l, limits.light);
  return Math.abs(wanted - l) < ROUNDING ? hex : toHex([wanted, a, b]);
}

const FIXED = {
  light: { danger: '#a3261d', good: '#1c6635', warn: '#7a4b00', info: '#1d5a96', shadow: '0 1px 2px rgb(16 32 29 / 8%), 0 8px 24px rgb(16 32 29 / 8%)', veil: 'rgb(16 28 26 / 55%)' },
  dark: { danger: '#ff9d92', good: '#83d69d', warn: '#f0c06a', info: '#8ec3f5', shadow: '0 1px 2px rgb(0 0 0 / 40%), 0 8px 24px rgb(0 0 0 / 35%)', veil: 'rgb(0 0 0 / 65%)' },
};
/** Colours for people's own things, such as a calendar. @type {{ light: Record<string, string>, dark: Record<string, string> }} */
const TAGS = {
  light: { red: '#b3362b', orange: '#a85400', yellow: '#856800', green: '#2b7743', teal: '#0c7a70', blue: '#2866ab', purple: '#7549b3', pink: '#b02f7b', gray: '#5f6d6a' },
  dark: { red: '#ff9084', orange: '#f5a663', yellow: '#e3c552', green: '#82d198', teal: '#5fcfc0', blue: '#8ebef2', purple: '#c2a6f2', pink: '#f294c6', gray: '#a5b3af' },
};
/** Their names, in the order in which people choose. */
export const TAG_NAMES = Object.keys(TAGS.light);
const RADII = { 'radius-1': 0.5, 'radius-2': 0.875, 'radius-3': 1.25 };
const SPACES = { 'space-2': 0.375, 'space-3': 0.5, 'space-4': 0.75, 'space-5': 1, 'space-6': 1.375, 'space-7': 2.25 };
const USUAL_SPACES = { 'space-2': 0.5, 'space-3': 0.75, 'space-4': 1, 'space-5': 1.5, 'space-6': 2, 'space-7': 3 };
const COZY = { 'space-2': 0.5, 'space-3': 0.875, 'space-4': 1.25, 'space-5': 1.875, 'space-6': 2.5, 'space-7': 3.75 };
const CORNERS = { sharp: { 'radius-1': 0.125, 'radius-2': 0.1875, 'radius-3': 0.25 }, rounded: RADII, pill: { 'radius-1': 1.375, 'radius-2': 1.5, 'radius-3': 2 } };

/**
 * Work out every colour. ``used`` are the chosen colours after they were made readable.
 * @param {Theme} theme
 */
export function derive(theme) {
  let result = work(theme);
  // One corrected colour can make another one hard to read, so look again until nothing changes.
  for (let round = 0; round < MAX_ROUNDS && corrected(theme, result.used).length; round += 1) {
    theme = result.used;
    result = work(theme);
  }
  return result;
}

/**
 * @param {Theme} theme
 * @returns {{ dark: boolean, tokens: Record<string, string>, used: Theme, pairs: { name: string, ratio: number, needed: number }[] }}
 */
function work(theme) {
  const high = theme.contrast === 'high';
  const [body, edge] = high ? [7, 4.5] : [4.5, 3];
  const dark = isDark(theme.surface);
  const fixed = dark ? FIXED.dark : FIXED.light;
  const surface = asGround(theme.surface, dark, LIMITS[theme.contrast]);
  const raised = asGround(theme.raised, dark, LIMITS[theme.contrast]);
  const sunken = lighten(surface, -0.035);
  const hover = lighten(surface, dark ? 0.09 : -0.06);
  const grounds = [surface, raised, sunken, hover];
  /** A quiet version of a colour as ground, and the colour itself so that it can be read there. @param {string} hex @returns {[string, string]} */
  const pair = hex => {
    const colour = readable(hex, grounds, body, dark);
    let soft = raised;
    for (const part of dark ? [0.26, 0.2, 0.14, 0.09] : [0.16, 0.12, 0.08]) {
      soft = mix(raised, colour, part);
      if (contrast(colour, soft) >= body) break;
    }
    return [readable(colour, [...grounds, soft], body, dark), soft];
  };
  const [accent, accentSoft] = pair(theme.accent);
  const [danger, dangerSoft] = pair(fixed.danger);
  const all = [...grounds, accentSoft, dangerSoft];
  const text = readable(theme.text, all, body, dark);
  const accentHover = readable(lighten(accent, dark ? 0.06 : -0.06), all, body, dark);
  const inkOn = (/** @type {string} */ hex) => readable(mix(hex, dark ? '#000000' : '#ffffff', 0.92), [hex, accentHover], body, !dark);
  const used = { ...theme, accent, surface, raised, text };
  const tokens = {
    surface, 'surface-raised': raised, 'surface-sunken': sunken, 'surface-hover': hover, text, 'text-soft': readable(mix(text, surface, 0.3), all, body, dark),
    line: high ? readable(mix(surface, text, 0.5), grounds, edge, dark) : mix(raised, text, 0.18), 'line-strong': readable(mix(surface, text, 0.5), grounds, edge, dark),
    accent, 'accent-hover': accentHover, 'accent-soft': accentSoft, 'on-accent': inkOn(accent),
    danger, 'danger-soft': dangerSoft, 'on-danger': readable(mix(danger, dark ? '#000000' : '#ffffff', 0.92), [danger], body, !dark),
    good: readable(fixed.good, all, body, dark), warn: readable(fixed.warn, all, body, dark), info: readable(fixed.info, all, body, dark),
    ...Object.fromEntries(Object.entries(dark ? TAGS.dark : TAGS.light).map(([name, colour]) => [`tag-${name}`, readable(colour, grounds, body, dark)])),
    focus: accentHover, 'focus-gap': dark ? '#000000' : '#ffffff', shadow: fixed.shadow, veil: fixed.veil,
  };
  const pairs = [
    { name: t('Text on the background'), ratio: contrast(text, surface), needed: body }, { name: t('Text on cards'), ratio: contrast(text, raised), needed: body },
    { name: t('Quiet text on cards'), ratio: contrast(tokens['text-soft'], raised), needed: body }, { name: t('Links on cards'), ratio: contrast(accent, raised), needed: body },
    { name: t('Text on buttons'), ratio: contrast(tokens['on-accent'], accent), needed: body }, { name: t('Borders of fields'), ratio: contrast(tokens['line-strong'], raised), needed: edge },
    { name: t('Frame around the selected element'), ratio: weakest(tokens.focus, grounds), needed: edge },
  ];
  return { dark, tokens, used, pairs };
}

/** Which chosen colours cannot be used exactly as they are. @param {Theme} theme @param {Theme} used */
export function corrected(theme, used) { return COLOURS.filter(name => theme[name] !== used[name]); }

/** All values that a theme changes, as custom properties. @param {Theme} theme @returns {{ dark: boolean, values: Record<string, string> }} */
export function propertiesOf(theme) {
  const { dark, tokens } = derive(theme);
  const values = Object.fromEntries(Object.entries(tokens).map(([name, value]) => [`--${name}`, value]));
  for (const [name, size] of Object.entries(RADII)) values[`--${name}`] = `${size * theme.roundness / 100}rem`;
  if (theme.density === 'compact') for (const [name, size] of Object.entries(SPACES)) values[`--${name}`] = `${size}rem`;
  return { dark, values };
}

/**
 * The shape that somebody chose for all of Veil, whatever the theme says about it.
 * @param {{ density?: string, corners?: string } | null} shape @returns {Record<string, string>}
 */
export function shapeOf(shape) {
  const spaces = { cozy: COZY, balanced: USUAL_SPACES, compact: SPACES }[shape?.density || ''];
  const corners = CORNERS[/** @type {keyof typeof CORNERS} */ (shape?.corners)];
  return Object.fromEntries(Object.entries({ ...spaces, ...corners }).map(([name, size]) => [`--${name}`, `${size}rem`]));
}

/**
 * The strongest quiet colour for a homepage on which everything can still be read.
 * @param {string} surface @param {string} accent @param {string[]} texts @param {number} needed the contrast
 */
export function tintOf(surface, accent, texts, needed) {
  for (const part of [0.14, 0.11, 0.08, 0.05, 0.03]) {
    const tint = mix(surface, accent, part);
    if (texts.every(text => contrast(text, tint) >= needed)) return tint;
  }
  return surface;
}

/** @param {string} name @param {string} surface @param {string} raised @param {string} text @param {string} accent @param {Partial<Theme>} [more] @returns {Theme} */
const preset = (name, surface, raised, text, accent, more = {}) => ({ name, accent, surface, raised, text, roundness: 100, density: 'comfortable', contrast: 'normal', ...more });

/** The themes that come with Veil. Light and Dark are also in tokens.css, for the time before this file is loaded. @type {Record<string, Theme>} */
export const PRESETS = {
  light: preset(t('Light'), '#f5f7f6', '#ffffff', '#15201e', '#0a6157'),
  dark: preset(t('Dark'), '#0f1413', '#181f1e', '#eaf1ef', '#74d6c5'),
  'contrast-light': preset(t('High contrast, light'), '#ffffff', '#ffffff', '#000000', '#00458f', { contrast: 'high' }),
  'contrast-dark': preset(t('High contrast, dark'), '#000000', '#000000', '#ffffff', '#ffdf5e', { contrast: 'high' }),
  midnight: preset(t('Midnight'), '#000000', '#0d1014', '#e6ebf2', '#86b6ff'),
  paper: preset(t('Warm paper'), '#f3ead6', '#fbf5e7', '#3b2f1f', '#8a4a14'),
  lavender: preset(t('Lavender'), '#f4f1fb', '#ffffff', '#261e3a', '#6843b5'),
  forest: preset(t('Forest'), '#111b15', '#1a271f', '#e7f0e9', '#93d3a2'),
  arctic: preset(t('Arctic'), '#242a35', '#2e3643', '#e9edf4', '#97cfe0'),
  sunset: preset(t('Sunset'), '#23141f', '#321d2c', '#fbe9e2', '#ff9d78'),
};
