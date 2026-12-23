/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The parts of a film and where things are in it. Nothing here touches the page.
//
// A film is a list of parts, each from one video. Splitting makes two parts of one, cutting something
// out deletes a part, and joining puts parts of several videos into one list. A list is never changed
// in place, so an older state can be shown again.

import { flipped, same, turned } from './edits.js';

/**
 * @typedef {import('./edits.js').Frame} Frame
 * @typedef {{ turn: number, mirror: boolean, crop: Frame | null, ratio: [number, number] | null, speed: number, volume: number }} Look
 * @typedef {{ id: number, ref: string, from: number, to: number } & Look} Part times in seconds of its video
 * @typedef {{ seconds: number, width: number, height: number, rate: number, sound: boolean }} Source
 * @typedef {{ index: number, at: number }} Spot a part, and a time of its video
 */

export const MAX_PARTS = 100;
export const SHORTEST = 0.1;
/** @type {Look} */
export const PLAIN_LOOK = { turn: 0, mirror: false, crop: null, ratio: null, speed: 1, volume: 100 };

/** @param {number} value @param {number} low @param {number} high */
export const clamp = (value, low, high) => Math.min(Math.max(value, low), Math.max(low, high));
/** @param {number} seconds */
export const tidy = seconds => Math.round(seconds * 1000) / 1000;
/** @param {Part[]} parts */
const nextId = parts => parts.reduce((highest, part) => Math.max(highest, part.id), 0) + 1;

/** How long a part takes in the film. @param {Part} part */
export const lengthOf = part => (part.to - part.from) / part.speed;
/** @param {Part[]} parts */
export const totalOf = parts => parts.reduce((sum, part) => sum + lengthOf(part), 0);

/** Add a whole video at the end. @param {Part[]} parts @param {string} ref @param {number} seconds @returns {Part[]} */
export const append = (parts, ref, seconds) => [...parts, { id: nextId(parts), ref, from: 0, to: tidy(seconds), ...PLAIN_LOOK }];

/** The time in the film. A spot outside of its part counts as its beginning or end. @param {Part[]} parts @param {Spot} spot */
export function timeOf(parts, { index, at }) {
  const part = parts[index];
  return totalOf(parts.slice(0, index)) + (part ? (clamp(at, part.from, part.to) - part.from) / part.speed : 0);
}

/** @param {Part[]} parts @param {number} time @returns {Spot} */
export function spotAt(parts, time) {
  let rest = Math.max(0, time);
  for (const [index, part] of parts.entries()) {
    const length = lengthOf(part);
    if (rest < length || index === parts.length - 1) return { index, at: tidy(Math.min(part.from + rest * part.speed, part.to)) };
    rest -= length;
  }
  return { index: 0, at: 0 };
}

/** The next beginning or end of a part. @param {Part[]} parts @param {number} time @param {1 | -1} way @returns {number} */
export function nextMark(parts, time, way) {
  const marks = parts.map((_part, index) => totalOf(parts.slice(0, index))).concat(totalOf(parts));
  const near = 0.05;
  return (way > 0 ? marks.find(mark => mark > time + near) : marks.reverse().find(mark => mark < time - near)) ?? (way > 0 ? totalOf(parts) : 0);
}

/** Whether something is left on both sides. @param {Part[]} parts @param {Spot} spot @param {number} [most] */
export const canSplit = (parts, { index, at }, most = MAX_PARTS) => parts.length < most && !!parts[index] && at - parts[index].from >= SHORTEST && parts[index].to - at >= SHORTEST;

/** @param {Part[]} parts @param {Spot} spot @param {number} [most] @returns {Part[]} */
export function split(parts, spot, most = MAX_PARTS) {
  if (!canSplit(parts, spot, most)) return parts;
  const part = parts[spot.index];
  const at = tidy(spot.at);
  return parts.toSpliced(spot.index, 1, { ...part, to: at }, { ...part, id: nextId(parts), from: at });
}

/** @param {Part[]} parts @param {number} index */
export const remove = (parts, index) => (parts.length > 1 ? parts.toSpliced(index, 1) : parts);

/** @param {Part[]} parts @param {number} index @param {1 | -1} way */
export function move(parts, index, way) {
  if (!parts[index] || !parts[index + way]) return parts;
  const next = [...parts];
  [next[index], next[index + way]] = [next[index + way], next[index]];
  return next;
}

/** Change where a part begins or ends. @param {Part[]} parts @param {number} index @param {'from' | 'to'} side @param {number} at @param {number} seconds of the video */
export function trim(parts, index, side, at, seconds) {
  const part = parts[index];
  const value = side === 'from' ? clamp(at, 0, part.to - SHORTEST) : clamp(at, part.from + SHORTEST, seconds);
  return parts.with(index, { ...part, [side]: tidy(value) });
}

/**
 * Change how one part looks and sounds, or all of them. A frame only fits other parts of the same video.
 * @param {Part[]} parts @param {number} index @param {boolean} forAll @param {(part: Part) => Partial<Look>} step
 */
export function restyle(parts, index, forAll, step) {
  return parts.map((part, number) => {
    if (number !== index && !forAll) return part;
    const { crop, ...rest } = step(part);
    return { ...part, ...rest, ...(crop !== undefined && (crop === null || part.ref === parts[index].ref) ? { crop } : {}) };
  });
}

/** @param {Part[]} parts @param {number} index @param {boolean} forAll @param {1 | -1} way */
export const turnPart = (parts, index, forAll, way) => restyle(parts, index, forAll, part => turned(part, way));
/** @param {Part[]} parts @param {number} index @param {boolean} forAll @param {boolean} upsideDown */
export const flipPart = (parts, index, forAll, upsideDown) => restyle(parts, index, forAll, part => flipped(part, upsideDown));

/** What Veil needs to know. Everything that is as usual is left out. @param {Part} part */
export function toSend(part) {
  const look = Object.entries(PLAIN_LOOK).map(([key, usual]) => /** @type {const} */ ([key, part[/** @type {keyof Look} */ (key)], usual])).filter(([, value, usual]) => !same(value, usual));
  return { ref: part.ref, from: part.from, to: part.to, ...Object.fromEntries(look.map(([key, value]) => [key, value])) };
}

/** @param {number} seconds @param {number} [digits] */
export function timeText(seconds, digits = 1) {
  const unit = 10 ** digits;
  const all = Math.round(Math.max(0, seconds) * unit);
  const rest = (all % (60 * unit)) / unit;
  const minutes = Math.floor(all / (60 * unit));
  const end = rest.toFixed(digits).padStart(digits ? digits + 3 : 2, '0');
  return minutes < 60 ? `${minutes}:${end}` : `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, '0')}:${end}`;
}

/** Understand “1:02.5”, “62.5” or “1:00:02”. @param {string} text @returns {number | null} */
export function readTime(text) {
  const clean = text.trim().replace(',', '.');
  if (!/^(\d{1,3}:){0,2}\d{1,6}(\.\d{0,3})?$/.test(clean)) return null;
  return clean.split(':').reduce((sum, value) => sum * 60 + Number(value), 0);
}
