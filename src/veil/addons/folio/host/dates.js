/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Reads dates as they are written on web pages, with patterns such as "MMM d, yyyy" (Unicode TR 35).

const HERE = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

/** @param {string} locale @param {'long' | 'short'} length @returns {string[]} */
function months(locale, length) {
  const names = [];
  for (const parts of [{ month: length, day: 'numeric' }, { month: length }]) {
    const format = new Intl.DateTimeFormat(locale, { .../** @type {any} */ (parts), timeZone: 'UTC' });
    for (let month = 0; month < 12; month += 1) names.push(format.formatToParts(Date.UTC(2001, month, 5)).find(part => part.type === 'month')?.value || '');
  }
  return names;
}

/** @param {string} text */
const fold = text => text.toLowerCase().replace(/\.$/, '');

/** How far a zone is from UTC at some moment, in milliseconds. @param {string} zone @param {number} moment */
function distance(zone, moment) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: zone, hourCycle: 'h23', year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric', second: 'numeric' })
    .formatToParts(moment).map(part => [part.type, Number(part.value)]));
  return Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour, parts.minute, parts.second) - Math.floor(moment / 1000) * 1000;
}

/** @param {string} text @returns {number | null} milliseconds from UTC */
function fixed(text) {
  if (/^(?:z|utc|gmt)$/i.test(text)) return 0;
  const found = /^(?:utc|gmt)?([+-])(\d{1,2}):?(\d{2})?$/i.exec(text);
  return found ? (found[1] === '-' ? -1 : 1) * (Number(found[2]) * 60 + Number(found[3] || 0)) * 60_000 : null;
}

/**
 * @param {string} text @param {string} pattern @param {string} locale @param {string} zone
 * @returns {number | null} seconds since 1970, or nothing if the text does not fit
 */
export function readDate(text, pattern, locale, zone) {
  const language = !locale || locale === 'current' ? 'en-US' : locale.replaceAll('_', '-').replace(/-POSIX$/i, '').replace(/^en-US-.*/, 'en-US');
  const found = { year: 2000, month: 0, day: 1, hour: 0, minute: 0, second: 0, part: 0 };
  let [rest, afternoon, half] = [text.trim(), false, false];
  /** @type {number | null} */
  let away = null;
  /** @param {RegExp} expression */
  const take = expression => { const match = expression.exec(rest); if (!match) throw new Error('This date is written differently.'); rest = rest.slice(match[0].length); return match[0]; };
  /** @param {string[]} names */
  const name = names => {
    const known = names.map((item, index) => ({ item: fold(item), index: index % 12 })).filter(entry => entry.item).sort((a, b) => b.item.length - a.item.length);
    const match = known.find(entry => rest.toLowerCase().startsWith(entry.item));
    if (!match) throw new Error('This month is not known.');
    rest = rest.slice(match.item.length).replace(/^\./, '');
    return match.index;
  };
  try {
    for (const [token] of pattern.trim().matchAll(/'(?:[^']|'')*'|([a-zA-Z])\1*|\s+|[^a-zA-Z\s]/g)) {
      const digits = token.length > 1 ? /^\s*\d{1,2}/ : /^\s*\d{1,2}/;
      switch (token[0]) {
        case "'": { const literal = token === "''" ? "'" : token.slice(1, -1).replaceAll("''", "'"); if (!rest.toLowerCase().startsWith(literal.toLowerCase())) return null; rest = rest.slice(literal.length); break; }
        case 'y': case 'u': case 'Y': { const year = Number(take(token.length === 2 ? /^\s*\d{2,4}/ : /^\s*\d{1,4}/)); found.year = token.length === 2 && year < 100 ? year + (year < 70 ? 2000 : 1900) : year; break; }
        case 'M': case 'L': found.month = token.length > 2 ? name([...months(language, 'long'), ...months(language, 'short'), ...months('en-US', 'long'), ...months('en-US', 'short')]) : Number(take(digits)) - 1; break;
        case 'd': found.day = Number(take(digits)); break;
        case 'H': case 'k': found.hour = Number(take(digits)) % 24; break;
        case 'h': case 'K': found.hour = Number(take(digits)) % 12; half = true; break;
        case 'm': found.minute = Number(take(digits)); break;
        case 's': found.second = Number(take(digits)); break;
        case 'S': found.part = Number(`0.${take(/^\d+/)}`); break;
        case 'a': afternoon = /^p/i.test(take(/^\s*[ap]\.?\s?m\.?/i).trim()); break;
        case 'E': case 'c': take(/^\s*[\p{L}\p{M}]+\.?/u); break;
        case 'z': case 'Z': case 'X': case 'x': case 'O': case 'V': case 'v': {
          const word = take(/^\s*(?:(?:utc|gmt)?[+-]\d{1,2}(?::?\d{2})?|[A-Za-z]+(?:\/[\w/+-]+)?)/i).trim();
          away = fixed(word);
          if (away === null) away = distance(word, Date.UTC(found.year, found.month, found.day, found.hour));
          break;
        }
        default:
          if (/[a-zA-Z]/.test(token)) return null;
          if (/^\s/.test(token)) rest = rest.trimStart();
          else { rest = rest.trimStart(); if (!rest.startsWith(token)) return null; rest = rest.slice(token.length); }
      }
    }
    if (rest.trim()) return null;
    if (half && afternoon) found.hour += 12;
    if (found.month < 0 || found.month > 11 || found.day < 1 || found.day > new Date(Date.UTC(found.year, found.month + 1, 0)).getUTCDate() || found.minute > 59 || found.second > 60) return null;
    const moment = new Date(0);
    moment.setUTCFullYear(found.year, found.month, found.day);
    moment.setUTCHours(found.hour, found.minute, found.second);
    if (away === null) { const place = !zone ? 'UTC' : zone === 'current' ? HERE : zone; away = fixed(place) ?? distance(place, moment.getTime() - distance(place, moment.getTime())); }
    return (moment.getTime() - away) / 1000 + found.part;
  } catch { return null; }
}
