/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Preferences of this device only. They stay in this browser.

import { PRESETS, isTheme, propertiesOf, shapeOf, tintOf } from './theme.js';
import { memory } from './memory.js';
import { drawTabSign } from './tab-sign.js';

/** @typedef {import('./theme.js').Theme} Theme */

const KEY = 'veil.prefs';
/** Before the names of themes that the owner made. The rest is their id. */
export const OWN = 'own:';

const DEFAULTS = {
  /** "system", the name of a theme that comes with Veil, or an own one. */
  theme: 'system',
  /** The values of an own theme, so that the page has them before anybody logs in. @type {Theme | null} */
  look: null,
  /** What the homepage says about all devices, so that a page has it before Veil answers. @type {{ density: string, corners: string, surfaces?: string, motion?: string, clock?: string, week?: string }} */
  shape: { density: 'theme', corners: 'theme' },
  /** In percent. Every size of Veil follows the size of the text. */
  textSize: 100,
  contrast: /** @type {'system' | 'high' | 'normal'} */ ('system'),
  /** Only from earlier versions, and as long as nobody chose something for all devices. */
  motion: /** @type {'system' | 'less' | 'full'} */ ('system'),
  strongFocus: false,
  keyboard: /** @type {'auto' | 'always' | 'never'} */ ('auto'),
  /** What somebody chose about their gamepad. ``input/pad.js`` knows the rest. @type {Partial<import('../input/pad.js').PadSettings> | null} */
  pad: null,
  /** Whether fields for searching have a microphone. */
  speak: true,
  wideRail: false,
  /** What the homepage says about the navigation, like ``shape``. */
  sidebar: 'device',
  /** Where the navigation is in a large window, and what it shows. */
  bar: { side: 'left', hide: false, names: true, lines: true, signs: true },
  blur: false,
  blurLevel: 24,
  volume: 0.8,
  muted: false,
  loop: true,
  slideSeconds: 5,
  subtitles: true,
  subtitleSize: 100,
  subtitleColour: 'white',
  subtitleBox: 60,
  subtitleOutline: true,
  subtitlePlace: 6,
  guideSeen: false,
};

/** @typedef {typeof DEFAULTS} Prefs */

/** @returns {Prefs} */
function load() {
  try {
    return { ...DEFAULTS, ...JSON.parse(memory.getItem(KEY) || '{}') };
  } catch {
    return { ...DEFAULTS };
  }
}

/** @type {Readonly<Prefs>} */
export const prefs = load();

/** Read the preferences again, after something else wrote them. */
export function reloadPrefs() { Object.assign(prefs, load()); applyPrefs(); }

/** @param {Partial<Prefs>} changes */
export function setPrefs(changes) {
  Object.assign(prefs, changes);
  try { memory.setItem(KEY, JSON.stringify(prefs)); } catch { /* A private window may refuse. */ }
  applyPrefs();
}

const dark = matchMedia('(prefers-color-scheme: dark)');
const moreContrast = matchMedia('(prefers-contrast: more)');
const lessMotion = matchMedia('(prefers-reduced-motion: reduce)');
export const TEXT_SIZES = [100, 115, 130, 150];
/** A theme that somebody is working on. @type {Theme | null} */
let draft = null;
/** The properties of the theme that is shown now. @type {string[]} */
let shown = [];

/** Show a theme without choosing it, or go back to the chosen one. @param {Theme | null} theme */
export function tryTheme(theme) { draft = theme; applyPrefs(); }

/** The theme of this device. Null means the usual colours, which are in tokens.css. */
function chosenTheme() {
  const { theme, look } = prefs;
  if (typeof theme !== 'string' || ['system', 'light', 'dark'].includes(theme)) return null;
  return theme.startsWith(OWN) ? (isTheme(look) ? look : null) : Object.hasOwn(PRESETS, theme) ? PRESETS[theme] : null;
}

const roomy = matchMedia('(min-width: 75rem)');
const small = matchMedia('(max-width: 47.99rem)');
/** How the navigation at the side looks. ``sidebar`` holds for all devices, unless it leaves the choice to each. */
function railOf() {
  if (prefs.sidebar === 'auto') return roomy.matches ? 'wide' : 'icons';
  if (prefs.sidebar === 'wide' || prefs.sidebar === 'icons') return prefs.sidebar;
  return prefs.sidebar === 'device' && prefs.wideRail ? 'wide' : 'slim';
}

export function applyPrefs() {
  const root = document.documentElement;
  const plain = prefs.theme === 'light' || prefs.theme === 'dark' ? prefs.theme : dark.matches ? 'dark' : 'light';
  const high = prefs.contrast === 'high' || (prefs.contrast === 'system' && moreContrast.matches);
  const chosen = chosenTheme();
  const theme = draft || (high ? { .../** @type {Theme} */ (chosen || PRESETS[plain]), contrast: /** @type {const} */ ('high') } : chosen);
  const made = theme && propertiesOf(theme);
  root.dataset.theme = made ? (made.dark ? 'dark' : 'light') : plain;
  const motion = prefs.shape?.motion && prefs.shape.motion !== 'system' ? prefs.shape.motion : prefs.motion;
  root.dataset.motion = motion === 'system' ? (lessMotion.matches ? 'less' : 'full') : motion;
  root.dataset.contrast = high || (draft || chosen)?.contrast === 'high' ? 'high' : 'normal';
  root.dataset.surfaces = prefs.shape?.surfaces || 'theme';
  root.dataset.focus = prefs.strongFocus || high ? 'strong' : 'normal';
  root.style.fontSize = TEXT_SIZES.includes(prefs.textSize) && prefs.textSize !== 100 ? `${prefs.textSize}%` : '';
  root.dataset.speak = prefs.speak ? 'on' : 'off';
  root.dataset.blur = prefs.blur ? 'on' : 'off';
  root.dataset.rail = railOf();
  const { side, hide, names, lines, signs } = { ...DEFAULTS.bar, ...prefs.bar };
  root.dataset.bar = small.matches || side === 'bottom' ? 'bottom' : side === 'right' ? 'right' : 'left';
  root.toggleAttribute('data-bar-hide', hide);
  root.dataset.barNames = names ? 'on' : 'off';
  root.dataset.barLines = lines ? 'on' : 'off';
  root.dataset.barSigns = signs ? 'on' : 'off';
  shown.forEach(name => root.style.removeProperty(name));
  // Somebody who works on a theme sees that theme.
  const values = { ...made?.values, ...(draft ? {} : shapeOf(prefs.shape)) };
  shown = Object.keys(values);
  for (const [name, value] of Object.entries(values)) root.style.setProperty(name, value);
  root.style.setProperty('--blur', `${prefs.blurLevel}px`);
  const style = getComputedStyle(root);
  const read = (/** @type {string} */ name) => style.getPropertyValue(name).trim();
  const colour = read('--surface');
  root.style.setProperty('--tint', tintOf(colour, read('--accent'), [read('--text'), read('--text-soft'), read('--accent'), read('--danger')], high || theme?.contrast === 'high' ? 7 : 4.5));
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', colour);
  drawTabSign(read('--accent'), dark.matches);
  document.dispatchEvent(new CustomEvent('veil:prefs'));
}

for (const wish of [dark, moreContrast, lessMotion, roomy, small]) wish.addEventListener('change', applyPrefs);
