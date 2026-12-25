/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The language of this page. The English text itself is the key of every translation, so English loads nothing.
// See docs/TRANSLATING.md. All files that need texts wait for this one, because the words are there before anything is drawn.

/** @typedef {string | Partial<Record<Intl.LDMLPluralRule, string>>} Words one text, or one for every form that the language has for numbers */

const page = globalThis.document?.documentElement;
/** A worker has no document. It gets the language with its address. */
const asked = page ? page.lang : new URLSearchParams(globalThis.location?.search).get('language');
/** The language of all texts, such as ``pt-BR``. */
export const LANGUAGE = asked || 'en';
const version = page?.dataset.version || '';

/** How this person writes numbers and days: as the browser says, if that is a kind of the same language. */
export const LOCALE = [...(globalThis.navigator?.languages || [])].find(name => name.split('-')[0] === LANGUAGE.split('-')[0]) || LANGUAGE;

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

/** @param {string} text @param {any[]} values either one object with names, or values in their order @param {boolean} [ordered] */
function put(text, values, ordered = false) {
  if (!values.length) return text;
  const named = !ordered && values.length === 1 && values[0] !== null && typeof values[0] === 'object' ? values[0] : values;
  return text.replace(/\{(\w+)\}/g, (whole, name) => (name in named ? String(named[name]) : whole));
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

/** @param {number} value @param {Intl.NumberFormatOptions} [style] */
export const number = (value, style) => value.toLocaleString(LOCALE, style);

/** Several things in one sentence, such as "red, green and blue". @param {string[]} items */
export const together = items => new Intl.ListFormat(LANGUAGE).format(items);

// Everything else on the homepage waits here. Tools and the settings bring their own words.
if (LANGUAGE !== 'en') {
  if (page) page.dir = ['ar', 'fa', 'he', 'ur'].includes(LANGUAGE.split('-')[0]) ? 'rtl' : 'ltr';
  await learn('home');
}
