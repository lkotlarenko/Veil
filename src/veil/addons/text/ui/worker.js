/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Does the work with text next to the page, so that the page never stands still.
// ``run.js`` stops it if something takes too long. It never uses the network.

import { t } from '../../kit/i18n.js';
import { CONVERSIONS, MAX_TEXT, TOO_LONG, TextProblem } from './convert.js';
import { decrypt, encrypt } from './cipher.js';
import { characters, count } from './count.js';
import { convertData, previewData } from './data.js';
import { compare } from './diff.js';
import { look, replaceAll } from './find.js';
import { checksums } from './hash.js';
import { clean, scan, sum } from './hidden.js';
import { apply } from './ops.js';
import { pack, packedAs, unpack } from './pack.js';
import { extract, test } from './patterns.js';
import { ACTIONS } from './tidy.js';
import { inspect } from './token.js';
import { statistics } from './writing.js';

const MAX_FINDS = 300;

/** @param {string} text */
const fitting = text => { if (text.length > MAX_TEXT) throw new TextProblem(TOO_LONG); return { text }; };

/** What the page can ask for. */
const TASKS = {
  /** @param {string} text */
  look: text => { const finds = scan(text); return { ...count(text), hidden: finds.length, groups: sum(finds), finds: finds.slice(0, MAX_FINDS) }; },
  clean,
  /** @param {string} text @param {string} name */
  change: (text, name) => fitting(ACTIONS[name](text)),
  /** @param {string} text @param {string} name */
  convert: (text, name) => fitting(CONVERSIONS[name](text)),
  characters: (/** @type {string} */ text, /** @type {number} */ most) => ({ list: characters(text, most) }),
  find: look, replace: replaceAll, compare, apply, test, extract, statistics, checksums, data: convertData, table: previewData,
  token: inspect, decrypt, pack, unpack,
  /** How small a text would be, or that it is a compressed one already. @param {string} text */
  measure: async text => { const packed = packedAs(text); return { packed, sizes: packed || !text ? null : await pack(text) }; },
  /** @param {Parameters<typeof encrypt>} args */
  encrypt: async (...args) => fitting(await encrypt(...args)).text,
};
/** @typedef {typeof TASKS} Tasks */

addEventListener('message', async ({ origin, data: { id, task, args } }) => {
  if (origin !== '') return; // Only the page that started this can write here, and such messages have no origin.
  try { postMessage({ id, result: await /** @type {any} */ (TASKS)[task](...args) }); } catch (error) { postMessage({ id, problem: error instanceof TextProblem ? error.message : t('This did not work with this text.') }); }
});
postMessage('ready');
