/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Takes the address of a web page apart, and puts it together again.

import { t } from '../../kit/i18n.js';
import { TextProblem } from './convert.js';

/** @typedef {{ name: string, value: string }} Part */
/** @typedef {{ start: string, parts: Part[], end: string }} Address ``start`` is everything before the “?”, and ``end`` is what comes after the “#” */

const MOST = 200;
/** Parts that only tell a website which link or which person somebody came from. */
const TRACKERS = /^(?:utm_[a-z_]{1,30}|[a-z]{2,6}clid|gclsrc|gbraid|wbraid|igshid|igsh|mc_[ce]id|_hs(?:enc|mi)|mkt_tok|vero_id|oly_(?:anon|enc)_id|ref_src|ref_url|si)$/i;

/** The first address in a text, or the text itself if it is only a list of values such as “a=1&b=2”. @param {string} text @returns {Address} */
export function readAddress(text) {
  const line = text.trim();
  const found = /[a-z][a-z0-9+.-]{1,20}:\/\/[^\s<>"'`]{1,20000}/i.exec(line)?.[0] || (/^\??[^\s=&?#]{1,200}=[^\s]{0,20000}$/.test(line) ? `?${line.replace(/^\?/, '')}` : /^[^\s/?#]{1,253}\.[^\s]{2,20000}$/.test(line) ? line : '');
  if (!found) throw new TextProblem(t('There is no web address here.'));
  const [before, ...rest] = found.split('#');
  const [start, ...query] = before.split('?');
  const parts = [...new URLSearchParams(query.join('?'))].map(([name, value]) => ({ name, value }));
  if (parts.length > MOST) throw new TextProblem(t`This address has more than ${MOST} parts.`);
  return { start, parts, end: readable(rest.join('#')) };
}

/** @param {string} text */
const readable = text => { try { return decodeURIComponent(text); } catch { return text; } };

/** @param {Address} address */
export function writeAddress({ start, parts, end }) {
  // Spaces as %20 work everywhere, also after the “#”.
  const encode = (/** @type {string} */ text) => encodeURIComponent(text.replace(/[\ud800-\udfff]/gu, '\ufffd'));
  const query = parts.filter(({ name, value }) => name || value).map(({ name, value }) => (value ? `${encode(name)}=${encode(value)}` : encode(name))).join('&');
  return `${start.trim().replace(/\s/g, '%20')}${query && `${start ? '?' : ''}${query}`}${end && `#${encode(end).replace(/%2F/g, '/').replace(/%3D/g, '=').replace(/%3A/g, ':')}`}`;
}

/** What the beginning of an address says. @param {string} start */
export function describe(start) {
  try {
    const url = new URL(start);
    return [[t('Kind'), url.protocol.replace(':', '')], [t('Website'), url.hostname], [t('Port'), url.port], [t('Name'), url.username], [t('Page'), readable(url.pathname)]].filter(([, value]) => value && value !== '/');
  } catch { return []; }
}

/** @param {Part} part */
export const isTracker = ({ name }) => TRACKERS.test(name);
