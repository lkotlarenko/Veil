/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Looks into a token (JWT). Anyone can read one, so this needs no key. It never proves that a token is genuine.

import { t } from '../../kit/i18n.js';
import { fromBase, textOf } from './codes.js';
import { formatJson, TextProblem } from './convert.js';

/** The names of dates, which are seconds since 1970. */
const DATES = /** @type {const} */ (['iat', 'nbf', 'exp']);

/** @param {string} part @returns {{ text: string, data: Record<string, unknown> }} */
function read(part) {
  try {
    const text = textOf(fromBase(part));
    const data = JSON.parse(text);
    if (!data || typeof data !== 'object' || Array.isArray(data)) throw new Error();
    return { text: formatJson(text, '  '), data };
  } catch { throw new TextProblem(t('This is not a complete token. It has three parts with dots between them.')); }
}

/**
 * Find the first token in a text and take it apart.
 * @param {string} text
 * @returns {{ head: string, body: string, method: string, signed: boolean, dates: [string, number][] }}
 */
export function inspect(text) {
  const found = /(eyJ[\w-]*={0,2})\.([\w-]+={0,2})\.([\w-]*={0,2})(\.[\w-]*\.[\w-]*)?/.exec(text.slice(0, 200_000));
  if (!found) throw new TextProblem(t('There is no token here. One begins with “eyJ” and has two dots.'));
  if (found[4]) throw new TextProblem(t('This token is encrypted (JWE), so nobody can look inside without its key.'));
  const [head, body] = [read(found[1]), read(found[2])];
  const method = typeof head.data.alg === 'string' ? head.data.alg.slice(0, 40) : '';
  const dates = DATES.flatMap(name => { const value = body.data[name]; return typeof value === 'number' && Math.abs(value) < 8.64e12 ? [/** @type {[string, number]} */ ([name, value * 1000])] : []; });
  return { head: head.text, body: body.text, method, signed: !!found[3] && method.toLowerCase() !== 'none', dates };
}
