/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Preferences of this device only. They stay in this browser.

const KEY = 'veil.prefs';

const DEFAULTS = {
  theme: /** @type {'system' | 'light' | 'dark'} */ ('system'),
  keyboard: /** @type {'auto' | 'always' | 'never'} */ ('auto'),
  wideRail: false,
  blur: false,
  blurLevel: 24,
  volume: 0.8,
  muted: false,
  loop: true,
  slideSeconds: 5,
  guideSeen: false,
};

/** @typedef {typeof DEFAULTS} Prefs */

/** @returns {Prefs} */
function load() {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) || '{}') };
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
  try { localStorage.setItem(KEY, JSON.stringify(prefs)); } catch { /* A private window may refuse. */ }
  applyPrefs();
}

const dark = matchMedia('(prefers-color-scheme: dark)');

export function applyPrefs() {
  const root = document.documentElement;
  const theme = prefs.theme === 'system' ? (dark.matches ? 'dark' : 'light') : prefs.theme;
  root.dataset.theme = theme;
  root.dataset.blur = prefs.blur ? 'on' : 'off';
  root.dataset.rail = prefs.wideRail ? 'wide' : 'slim';
  root.style.setProperty('--blur', `${prefs.blurLevel}px`);
  const colour = getComputedStyle(root).getPropertyValue('--surface').trim();
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', colour);
}

dark.addEventListener('change', applyPrefs);
