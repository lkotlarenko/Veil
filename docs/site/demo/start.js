/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Starts the real pages of Veil with answers from this browser. The program would choose the language, so this does it.

import LANGUAGES from './languages.js';

const known = Object.keys(LANGUAGES);
const chosen = /(?:^|; )veil_language=([\w-]+)/.exec(document.cookie)?.[1] || '';
const fits = (/** @type {string} */ wish) => known.find(name => name.toLowerCase() === wish.toLowerCase()) || known.find(name => name.split('-')[0] === wish.split('-')[0].toLowerCase());
document.documentElement.lang = [chosen, ...navigator.languages].map(wish => wish && fits(wish)).find(Boolean) || 'en';

const { askThrough } = await import('../kit/api.js');
const { learn } = await import('../kit/i18n.js');
await learn('demo');
const { answer, place } = await import('./api.js');
askThrough(answer, place);
await import('../shell/main.js');
