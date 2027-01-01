/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Kanji with small characters above them that say how they are read.

const READ = /([一-龯々]+)\[([ぁ-ゖ]+)\]/g;

/** ``学校[がっこう]`` as a text with its reading above. @param {import('./parts.js').Host} host @param {string} text */
export function ruby(host, text) {
  const { h } = host;
  /** @type {(string | HTMLElement)[]} */
  const parts = [];
  let end = 0;
  for (const found of text.matchAll(READ)) {
    parts.push(text.slice(end, found.index), h('ruby', {}, found[1], h('rt', {}, found[2])));
    end = found.index + found[0].length;
  }
  return h('span', { class: 'kn-ruby', lang: 'ja' }, [...parts, text.slice(end)].filter(Boolean));
}

/** Only how it is written. @param {string} text */
export const written = text => text.replaceAll(READ, '$1');

/** Only how it is read. @param {string} text */
export const reading = text => text.replaceAll(READ, '$2');
