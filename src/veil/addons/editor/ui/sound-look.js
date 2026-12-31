/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What is done to a sound, and where it is silent. Nothing here touches the page.

import { t } from '../../kit/i18n.js';
import { SHORTEST, tidy } from './cuts.js';
import { same } from './edits.js';

/**
 * @typedef {import('./cuts.js').Part} Part
 * @typedef {{ noise: number, hum: number, low: number, high: number, gain: number, loudness: string, bands: number[], speed: number, tape: boolean, mono: boolean, fade_in: number, fade_out: number }} Look
 * @typedef {{ points: Uint8Array, step: number }} Wave the loudest place of every step, from 0 for silence to 255
 */

/** The same as in sound_recipe.py. */
export const MAX_CUTS = 500;
export const BANDS = [60, 150, 400, 1000, 2400, 6000, 10000, 15000];
const FLAT = BANDS.map(() => 0);
/** @type {Look} */
export const PLAIN = { noise: 0, hum: 0, low: 0, high: 0, gain: 0, loudness: 'off', bands: FLAT, speed: 1, tape: false, mono: false, fade_in: 0, fade_out: 0 };
/** @type {[string, string, number[]][]} */
export const TONES = [
  ['flat', t('Unchanged'), FLAT], ['voice', t('Voice clarity'), [-4, -2, -2, 0, 3, 3, 1, 0]], ['bass', t('Bass boost'), [6, 4, 1, 0, 0, 0, 0, 0]],
  ['warm', t('Warm'), [2, 3, 2, 0, -1, -2, -2, -2]], ['treble', t('Treble'), [0, 0, 0, 0, 1, 3, 4, 4]],
];
const QUIET = -64;
/** Shorter pauses belong to the way somebody speaks. */
const PAUSE = 0.6;
/** What stays before and after each voice. */
const REST = 0.12;

/** Everything that is as usual is left out. @param {Look} look @returns {Partial<Look>} */
export const lookToSend = look => Object.fromEntries(Object.entries(look).filter(([key, value]) => !same(value, PLAIN[/** @type {keyof Look} */ (key)])));

/** Changes that the browser cannot play by itself. @param {Look} look */
export const needsTrying = look => look.noise > 0 || look.loudness !== 'off';

/** @param {number} point */
export const levelOf = point => QUIET - (point / 255) * QUIET;
/** @param {number} level */
const pointOf = level => ((level - QUIET) / -QUIET) * 255;

/** A good border between silence and everything else, in decibels. @param {Wave[]} waves */
export function silenceLevel(waves) {
  const often = new Array(256).fill(0);
  let all = 0;
  for (const { points } of waves) for (const point of points) { often[point] += 1; all += 1; }
  let seen = 0;
  const quiet = often.findIndex(count => { seen += count; return seen > all / 10; });
  return Math.round(Math.min(Math.max(levelOf(Math.max(quiet, 0)) + 8, -55), -25));
}

/** Where something is heard in a part, with a little rest around it. @param {Part} part @param {Wave} wave @param {number} level @returns {[number, number][]} */
function loudPlaces(part, { points, step }, level) {
  const border = pointOf(level);
  /** @type {[number, number][]} */
  const found = [];
  const end = Math.min(points.length, Math.ceil(part.to / step));
  for (let index = Math.floor(part.from / step); index < end; index += 1) {
    if (points[index] < border) continue;
    const last = found[found.length - 1];
    if (last && index * step - last[1] < PAUSE) last[1] = (index + 1) * step; else found.push([index * step, (index + 1) * step]);
  }
  return found.map(([from, to]) => [tidy(Math.max(part.from, from - REST)), tidy(Math.min(part.to, to + REST))]);
}

/**
 * Cut out silence: only at the beginning and the end, or everywhere. Return the same list if there is none.
 * @param {Part[]} parts @param {(ref: string) => Wave | undefined} waveOf @param {number} level @param {boolean} everywhere
 * @returns {Part[]}
 */
export function withoutSilence(parts, waveOf, level, everywhere) {
  let id = parts.reduce((highest, part) => Math.max(highest, part.id), 0);
  const places = parts.map(part => { const wave = waveOf(part.ref); return wave ? loudPlaces(part, wave, level) : [/** @type {[number, number]} */ ([part.from, part.to])]; });
  const [first, last] = [places.findIndex(list => list.length), places.findLastIndex(list => list.length)];
  if (first < 0) return parts; // Nothing would be left.
  /** @type {Part[]} */
  const next = [];
  for (const [index, part] of parts.entries()) {
    if (index < first || index > last) continue;
    const found = places[index];
    if (everywhere) for (const [number, [from, to]] of found.entries()) { if (to - from >= SHORTEST) next.push({ ...part, id: number ? id += 1 : part.id, from, to }); }
    else next.push({ ...part, from: index === first ? found[0][0] : part.from, to: index === last ? found[found.length - 1][1] : part.to });
  }
  return next.length && !same(next, parts) ? next : parts;
}
