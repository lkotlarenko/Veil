/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The frames of a moving picture that is being made. Nothing here touches the page.
//
// Every step is one frame of a file and how long it is shown. A list is never changed in place, so an older state can be
// shown again. The server checks everything once more, see core/media/frame_plan.py.

import { LOCALE } from '../../kit/i18n.js';

/**
 * @typedef {[string, number, number]} Step the file, which of its frames, and how many milliseconds
 */

export const SHORTEST = 20;
export const LONGEST = 60_000;
export const MAX_PLAYS = 1000;

/** @param {number} value @param {number} low @param {number} high */
export const clamp = (value, low, high) => Math.min(Math.max(value, low), Math.max(low, high));
/** @param {number} delay */
const fair = delay => clamp(Math.round(delay), SHORTEST, LONGEST);
/** @param {Step[]} steps */
export const lengthOf = steps => steps.reduce((sum, step) => sum + step[2], 0);
/** @param {number} time in milliseconds */
export const secondsText = time => `${(time / 1000).toLocaleString(LOCALE, { maximumFractionDigits: 2 })} s`;

/** Keep the frames from one to another, both included. @param {Step[]} steps @param {number} first @param {number} last */
export const trim = (steps, first, last) => steps.slice(first, last + 1);
/** @param {Step[]} steps @param {number[]} places */
export const remove = (steps, places) => { const gone = new Set(places); return steps.filter((_step, place) => !gone.has(place)); };
/** Each copy stands right behind its frame. @param {Step[]} steps @param {number[]} places */
export const duplicate = (steps, places) => { const twice = new Set(places); return steps.flatMap((step, place) => (twice.has(place) ? [step, step] : [step])); };

/**
 * Move frames by one place. Those next to each other stay together, and none leaves the list.
 * @param {Step[]} steps @param {number[]} places in their order @param {1 | -1} way
 * @returns {{ steps: Step[], places: number[] }}
 */
export function move(steps, places, way) {
  const next = [...steps];
  /** @type {number[]} */
  const moved = [];
  let edge = way < 0 ? 0 : steps.length - 1; // The nearest place that is not taken by one that could not move.
  for (const place of way < 0 ? places : [...places].reverse()) {
    if (place === edge) { edge -= way; moved.push(place); continue; }
    [next[place], next[place + way]] = [next[place + way], next[place]];
    moved.push(place + way);
  }
  return { steps: next, places: moved.sort((one, two) => one - two) };
}

/** @param {Step[]} steps @param {number[]} places @param {(delay: number, index: number) => number} change */
export const retime = (steps, places, change) => {
  const chosen = new Map(places.map((place, index) => [place, index]));
  return steps.map((step, place) => { const index = chosen.get(place); return index === undefined ? step : /** @type {Step} */ ([step[0], step[1], fair(change(step[2], index))]); });
};
/** How long frame number ``index`` is shown if there are so many each second. 30 a second are 33 and 34 milliseconds in turns. @param {number} rate */
export const evenly = rate => (/** @type {number} */ _delay, /** @type {number} */ index) => Math.round(((index + 1) * 1000) / rate) - Math.round((index * 1000) / rate);

/** @param {Step[]} steps */
export const reverse = steps => [...steps].reverse();
/** Forth and back. The first and the last frame are not shown twice in a row. @param {Step[]} steps */
export const boomerang = steps => [...steps, ...steps.slice(1, -1).reverse()];
