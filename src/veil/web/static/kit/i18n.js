/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The language of this page. The English text itself is the key of every translation, so English loads nothing.
// See docs/TRANSLATING.md. All files that need texts wait for this one, because the words are there before anything is drawn.

import { memory } from './memory.js';

/** @typedef {string | Partial<Record<Intl.LDMLPluralRule, string>>} Words one text, or one for every form that the language has for numbers */

const page = globalThis.document?.documentElement;
/** A worker has no document. It gets the language with its address. */
const asked = page ? page.lang : new URLSearchParams(globalThis.location?.search).get('language');
/** The language of all texts, such as ``pt-BR``. */
export const LANGUAGE = asked || 'en';
const given = page ? null : new URLSearchParams(globalThis.location?.search);
const version = (page ? page.dataset.version : given?.get('v')) || '';

/** How this person writes numbers and days: as the browser says, if that is a kind of the same language. */
const spoken = [...(globalThis.navigator?.languages || [])].find(name => name.split('-')[0] === LANGUAGE.split('-')[0]) || LANGUAGE;

/** The clock and the week that somebody chose. Browsers understand both as part of the language. */
function habits() {
  if (!page) return '';
  try {
    const { clock, week } = JSON.parse(memory.getItem('veil.prefs') || '{}').shape || {};
    const said = [week === 'monday' || week === 'sunday' ? `fw-${week.slice(0, 3)}` : '', clock === 'h12' || clock === 'h23' ? `hc-${clock}` : ''].filter(Boolean).join('-');
    return said && !spoken.includes('-u-') ? `-u-${said}` : '';
  } catch { return ''; }
}
export const LOCALE = spoken + habits();
/** Whether other habits are stored now than this page began with. A browser that keeps nothing never says so. */
export const newHabits = () => spoken + habits() !== LOCALE;

/**
 * The address of a worker, which then speaks the same language. It says ``ready`` as soon as it hears what it is asked.
 * @param {string} file @param {string} base the address of the script that starts it @param {string} part whose words it needs
 */
export const workerAddress = (file, base, part) => { const url = new URL(file, base); url.search = String(new URLSearchParams({ language: LANGUAGE, v: version, words: part })); return url; };

/** @type {Map<string, Words>} */
const words = new Map();
/** @type {Map<string, Promise<void>>} */
const parts = new Map();
/** The keys of texts with values, which stay the same for every place in the code. @type {WeakMap<TemplateStringsArray, string>} */
const keys = new WeakMap();
const plural = new Intl.PluralRules(LANGUAGE);

/**
 * Load the words for a part of Veil: ``home``, ``shell`` or the id of an addon. Without them, the texts stay in English.
 * @param {string} part
 * @returns {Promise<void>}
 */
export function learn(part) {
  if (LANGUAGE === 'en') return Promise.resolve();
  let loading = parts.get(part);
  if (!loading) {
    loading = import(`../words/${LANGUAGE}/${part}.js${version && `?v=${version}`}`).then(module => teach(module.default), () => { parts.delete(part); });
    parts.set(part, loading);
  }
  return loading;
}

/** Take words that are here already, such as those of an addon by others. @param {Record<string, Words>} more */
export function teach(more) {
  for (const [key, value] of Object.entries(more)) words.set(key, value);
}

/** Letters of scripts that run from right to left. */
const OTHER_WAY = /[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]/;
/** A name in a sentence that runs the other way keeps to itself, so that the words, signs and numbers around it stay in their order. @param {string} value */
const apart = value => (OTHER_WAY.test(value) ? `\u2068${value}\u2069` : value);

/** A text that people keep, such as a title, without those invisible signs. @param {string} text */
export const bare = text => text.replace(/[\u2068\u2069]/g, '');

/** @param {string} text @param {any[]} values either one object with names, or values in their order @param {boolean} [ordered] */
function put(text, values, ordered = false) {
  if (!values.length) return text;
  const named = !ordered && values.length === 1 && values[0] !== null && typeof values[0] === 'object' ? values[0] : values;
  return text.replace(/\{(\w+)\}/g, (whole, name) => (name in named ? apart(String(named[name])) : whole));
}

/**
 * A text in the language of this page. ``t`Delete ${name}` `` has the key ``Delete {0}``. A text without values is ``t('Delete')``.
 * @param {TemplateStringsArray | string} text
 * @param {...any} values
 * @returns {string}
 */
export function t(text, ...values) {
  let key = /** @type {string} */ (text);
  if (typeof text !== 'string') {
    key = keys.get(text) || text.map((piece, index) => (index ? `{${index - 1}}${piece}` : piece)).join('');
    keys.set(text, key);
  }
  const found = words.get(key);
  return put(typeof found === 'string' ? found : found?.other ?? key, values, typeof text !== 'string');
}

/**
 * A text about a number. ``{n}`` stands for the number. The key is the text for many.
 * @param {number} count
 * @param {string} one
 * @param {string} other
 * @param {...any} values
 */
export function many(count, one, other, ...values) {
  const found = words.get(other);
  const text = found === undefined ? (count === 1 ? one : other) : typeof found === 'string' ? found : found[plural.select(count)] ?? found.other ?? other;
  return put(text, values).replaceAll('{n}', number(count));
}

/**
 * The English text of a translation, or the text itself. Addresses use it, so that a link leads to the same place in every language.
 * @param {string} text
 */
export function original(text) {
  for (const [key, value] of words) if (value === text) return key;
  return text;
}

/** @param {number} value @param {Intl.NumberFormatOptions} [style] */
export const number = (value, style) => value.toLocaleString(LOCALE, style);

/**
 * A text with elements in it: ``woven(t('Open {0} on your phone.'), strong)``. Every language can put them where they belong.
 * @param {string} text @param {...(Node | string)} parts @returns {(Node | string)[]}
 */
export const woven = (text, ...parts) => text.split(/\{(\d+)\}/).map((piece, index) => (index % 2 ? parts[Number(piece)] : piece));

/** Whole sentences after each other. @param {...(string | false | null | undefined)} said */
export const sentences = (...said) => said.filter(Boolean).join(' ');

/** Several things in one sentence, such as "red, green and blue". @param {string[]} items */
export const together = items => new Intl.ListFormat(LANGUAGE).format(items);

const COOKIE = 'veil_language';
/** @param {string} value @param {number} age */
const remember = (value, age) => { document.cookie = `${COOKIE}=${value}; path=/; max-age=${age}; samesite=strict${location.protocol === 'https:' ? '; secure' : ''}`; };

/** What somebody chose on this device, or an empty text. */
export const chosenLanguage = () => document.cookie.split('; ').find(item => item.startsWith(`${COOKIE}=`))?.split('=')[1] || '';

/**
 * Show the page in another language from now on, or in that of the browser for ``auto``. It loads again if it has to.
 * @param {string} chosen
 * @returns {boolean} whether the page is about to load again
 */
export function speak(chosen) {
  const before = chosenLanguage();
  if (chosen === 'auto' ? !before : before === chosen && LANGUAGE === chosen) return false;
  remember(chosen === 'auto' ? '' : chosen, chosen === 'auto' ? 0 : 365 * 24 * 3600);
  // Without cookies, loading the page again would change nothing, over and over.
  const kept = document.cookie.includes(`${COOKIE}=${chosen}`);
  if (chosen === 'auto' ? document.cookie.includes(`${COOKIE}=`) : !kept || LANGUAGE === chosen) return false;
  location.reload();
  return true;
}

// Everything else on the homepage waits here. Tools and the settings bring their own words.
if (LANGUAGE !== 'en') {
  if (page) page.dir = ['ar', 'fa', 'he', 'ur'].includes(LANGUAGE.split('-')[0]) ? 'rtl' : 'ltr';
  await learn('home');
  const more = page ? page.dataset.words : given?.get('words');
  if (more) await learn(more);
}
