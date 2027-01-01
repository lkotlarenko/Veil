/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The edits of all chosen pictures. Nothing here touches the page.
//
// ``shared`` counts for every picture. ``own`` holds what is different in single ones.
// All of it is replaced and never changed in place, so an older state can be shown again.

import { t } from '../../kit/i18n.js';

/**
 * @typedef {'exposure' | 'contrast' | 'highlights' | 'shadows' | 'fade' | 'warmth' | 'saturation' | 'vibrance' | 'sharpen' | 'tint' | 'clarity' | 'structure' | 'vignette' | 'grain'} Slider
 * @typedef {'red' | 'orange' | 'yellow' | 'green' | 'aqua' | 'blue' | 'purple' | 'magenta'} Hue
 * @typedef {Partial<Record<Hue, [number, number, number]>>} Hues hue, saturation and brightness of a range of colours
 * @typedef {{ kind: 'cover' | 'pixels' | 'blur', box: Frame }} Hidden ``box`` belongs to the original, before it is turned or cropped
 * @typedef {'red' | 'orange' | 'yellow' | 'green' | 'blue' | 'black' | 'white'} Ink
 * @typedef {{ kind: 'arrow' | 'box' | 'text', colour: Ink, thick?: number, line?: [number, number, number, number], box?: Frame, text?: string, plate?: boolean }} Note places belong to the original, like those of ``Hidden``
 * @typedef {[number, number, number, number]} Frame left, top, width and height as parts of the picture
 * @typedef {{ kind: 'text' | 'picture', text?: string, colour?: 'light' | 'dark', ref?: string, name?: string, place: string, size: number, opacity: number }} Mark
 * @typedef {{ turn: number, mirror: boolean, angle: number, crop: Frame | null, ratio: [number, number] | null, size: [number, number], mark: Mark | null, hues: Hues | null, hide: Hidden[], notes: Note[] } & Record<Slider, number>} Recipe
 * @typedef {{ shared: Partial<Recipe>, own: Record<string, Partial<Recipe>> }} Edits
 */

/** @type {Slider[]} */
export const SLIDERS = ['exposure', 'contrast', 'highlights', 'shadows', 'fade', 'warmth', 'saturation', 'vibrance', 'sharpen', 'tint', 'clarity', 'structure', 'vignette', 'grain'];
/** @type {[Hue, string, number][]} */
export const HUES = [['red', t('Red'), 0], ['orange', t('Orange'), 30], ['yellow', t('Yellow'), 55], ['green', t('Green'), 120], ['aqua', t('Aqua'), 180], ['blue', t('Blue'), 225], ['purple', t('Purple'), 275], ['magenta', t('Magenta'), 320]];
/** What only fits one picture, so it is neither copied nor part of a preset. @type {(keyof Recipe)[]} */
const SHAPE = ['turn', 'mirror', 'angle', 'crop', 'hide', 'notes'];
const NO_COLOURS = /** @type {Record<Slider, number>} */ (Object.fromEntries(SLIDERS.map(name => [name, 0])));
/** @type {Recipe} */
export const PLAIN = { turn: 0, mirror: false, angle: 0, crop: null, ratio: null, size: [0, 0], mark: null, hues: null, hide: [], notes: [], ...NO_COLOURS };
/** @type {Edits} */
export const NOTHING = { shared: {}, own: {} };
const SMALLEST = 0.05;

/** @param {unknown} a @param {unknown} b */
export const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/** @param {Edits} edits @param {string} ref @returns {Recipe} */
export const recipeOf = (edits, ref) => ({ ...PLAIN, ...edits.shared, ...edits.own[ref] });

/** Leave out what changes nothing. @param {Partial<Recipe>} recipe @param {Partial<Recipe>} [usual] @returns {Partial<Recipe>} */
function trim(recipe, usual = {}) {
  const base = /** @type {Record<string, unknown>} */ ({ ...PLAIN, ...usual });
  return Object.fromEntries(Object.entries(recipe).filter(([key, value]) => !same(value, base[key])));
}

/** @param {Edits} edits @returns {Edits} */
function tidy({ shared, own }) {
  const own_ = Object.entries(own).map(([ref, recipe]) => /** @type {const} */ ([ref, trim(recipe, shared)])).filter(([, recipe]) => Object.keys(recipe).length);
  return { shared: trim(shared), own: Object.fromEntries(own_) };
}

/**
 * Change something for all pictures, or for one. In the first case, it also counts for the picture that
 * is shown, even if that had an own value. Other pictures keep theirs.
 * @param {Edits} edits @param {string} ref @param {Partial<Recipe>} values @param {boolean} forAll
 * @returns {Edits}
 */
export function change(edits, ref, values, forAll) {
  const mine = edits.own[ref] || {};
  if (!forAll) return tidy({ shared: edits.shared, own: { ...edits.own, [ref]: { ...mine, ...values } } });
  const rest = Object.fromEntries(Object.entries(mine).filter(([key]) => !(key in values)));
  return tidy({ shared: { ...edits.shared, ...values }, own: { ...edits.own, [ref]: rest } });
}

/** @param {Partial<Recipe>} recipe @param {(recipe: Partial<Recipe>) => Partial<Recipe>} step */
const eachPart = (recipe, step) => ({ ...recipe, ...Object.fromEntries(Object.entries(step({ ...PLAIN, ...recipe })).filter(([key]) => key in recipe)) });

/**
 * Turn or flip what is seen, so a crop and a straightened horizon move along.
 * @param {Edits} edits @param {string} ref @param {boolean} forAll @param {(recipe: any) => Partial<Recipe>} step
 * @returns {Edits}
 */
function reshape(edits, ref, forAll, step) {
  if (!forAll) return change(edits, ref, step(recipeOf(edits, ref)), false);
  const shared = { ...edits.shared, ...step({ ...PLAIN, ...edits.shared }) };
  return tidy({ shared, own: Object.fromEntries(Object.entries(edits.own).map(([key, recipe]) => [key, eachPart(recipe, step)])) });
}

/** @param {number} part */
const round = part => Math.round(part * 1e5) / 1e5;

/** Turn what is seen. @param {Pick<Recipe, 'turn' | 'crop' | 'ratio'>} recipe @param {1 | -1} way 1 turns to the right @returns {Pick<Recipe, 'turn' | 'crop' | 'ratio'>} */
export const turned = ({ turn: now, crop, ratio }, way) => ({
  turn: (now + 90 * way + 360) % 360,
  crop: crop && (way > 0 ? [round(1 - crop[1] - crop[3]), crop[0], crop[3], crop[2]] : [crop[1], round(1 - crop[0] - crop[2]), crop[3], crop[2]]),
  ratio: ratio && [ratio[1], ratio[0]],
});

/** @param {Pick<Recipe, 'turn' | 'mirror' | 'crop'>} recipe @param {boolean} upsideDown @returns {Pick<Recipe, 'turn' | 'mirror' | 'crop'>} */
export const flipped = ({ turn: now, mirror, crop }, upsideDown) => ({
  // Flipping comes before turning, so the turn goes the other way round afterwards.
  mirror: !mirror, turn: (360 - now + (upsideDown ? 180 : 0)) % 360,
  crop: crop && (upsideDown ? [crop[0], round(1 - crop[1] - crop[3]), crop[2], crop[3]] : [round(1 - crop[0] - crop[2]), crop[1], crop[2], crop[3]]),
});

/** Where a place of the original is in the turned picture. @param {Pick<Recipe, 'turn' | 'mirror'>} recipe @param {Frame} box @returns {Frame} */
export function placeOf({ turn: angle, mirror }, box) {
  let crop = /** @type {Frame} */ (mirror ? [round(1 - box[0] - box[2]), box[1], box[2], box[3]] : box);
  for (let left = angle; left > 0; left -= 90) crop = /** @type {Frame} */ (turned({ turn: 0, crop, ratio: null }, 1).crop);
  return crop;
}
/** The other way round. @param {Pick<Recipe, 'turn' | 'mirror'>} recipe @param {Frame} place @returns {Frame} */
export function originOf({ turn: angle, mirror }, place) {
  let crop = place;
  for (let left = angle; left > 0; left -= 90) crop = /** @type {Frame} */ (turned({ turn: 0, crop, ratio: null }, -1).crop);
  return mirror ? [round(1 - crop[0] - crop[2]), crop[1], crop[2], crop[3]] : crop;
}

/** The same for an arrow, which is two points. @typedef {[number, number, number, number]} Line @param {(recipe: Pick<Recipe, 'turn' | 'mirror'>, box: Frame) => Frame} way @returns {(recipe: Pick<Recipe, 'turn' | 'mirror'>, line: Line) => Line} */
const points = way => (recipe, [x, y, toX, toY]) => /** @type {Line} */ ([...way(recipe, [x, y, 0, 0]).slice(0, 2), ...way(recipe, [toX, toY, 0, 0]).slice(0, 2)]);
export const lineOf = points(placeOf);
export const lineOrigin = points(originOf);

/** @param {Edits} edits @param {string} ref @param {boolean} forAll @param {1 | -1} way */
export const turn = (edits, ref, forAll, way) => reshape(edits, ref, forAll, recipe => turned(recipe, way));

/** @param {Edits} edits @param {string} ref @param {boolean} forAll @param {boolean} upsideDown */
export const flip = (edits, ref, forAll, upsideDown) => reshape(edits, ref, forAll, recipe => ({ ...flipped(recipe, upsideDown), angle: -recipe.angle || 0 }));

/** The part of a recipe that other pictures can use, too. @param {Recipe} recipe @returns {Partial<Recipe>} */
export const lookOf = recipe => /** @type {Partial<Recipe>} */ (Object.fromEntries(Object.entries(recipe).filter(([key]) => !SHAPE.includes(/** @type {keyof Recipe} */ (key)))));

/** A preset sets all sliders. It only touches the watermark or the size if it has one. @param {Partial<Recipe>} recipe */
export const presetValues = recipe => ({ ...NO_COLOURS, hues: null, ...recipe });

/** @param {Recipe} recipe @param {Partial<Recipe>} preset */
export function followsPreset(recipe, preset) {
  return Object.entries(presetValues(preset)).every(([key, value]) => same(value, recipe[/** @type {keyof Recipe} */ (key)]));
}

/** The largest frame with a ratio, in the middle. @param {number} aspect width by height of the picture @param {[number, number]} ratio @returns {Frame} */
export function middleFrame(aspect, [across, down]) {
  const wanted = across / down / aspect;
  const [width, height] = wanted > 1 ? [1, 1 / wanted] : [wanted, 1];
  return [round((1 - width) / 2), round((1 - height) / 2), round(width), round(height)];
}

/**
 * Move a corner or the whole frame. The frame stays inside the picture and keeps its ratio.
 * @param {Frame} frame @param {string} part such as "top-left", or "all" @param {number} dx @param {number} dy
 * @param {number} ratio height for each width, as parts of the picture. 0 leaves it free
 * @param {number} [smallest]
 * @returns {Frame}
 */
export function moveFrame([left, top, width, height], part, dx, dy, ratio, smallest = SMALLEST) {
  const clamp = (/** @type {number} */ value, /** @type {number} */ low, /** @type {number} */ high) => Math.min(Math.max(value, low), Math.max(low, high));
  if (part === 'all') return [round(clamp(left + dx, 0, 1 - width)), round(clamp(top + dy, 0, 1 - height)), width, height];
  const atLeft = part.endsWith('left');
  const atTop = part.startsWith('top');
  const [roomX, roomY] = [atLeft ? left + width : 1 - left, atTop ? top + height : 1 - top];
  let nextWidth = clamp(width + (atLeft ? -dx : dx), smallest, roomX);
  let nextHeight = clamp(height + (atTop ? -dy : dy), smallest, roomY);
  if (ratio) {
    // Follow the direction in which the corner went further.
    nextWidth = Math.abs(dx) * ratio >= Math.abs(dy) ? nextWidth : nextHeight / ratio;
    nextWidth = clamp(nextWidth, Math.max(smallest, smallest / ratio), Math.min(roomX, roomY / ratio));
    nextHeight = nextWidth * ratio;
  }
  return [round(atLeft ? left + width - nextWidth : left), round(atTop ? top + height - nextHeight : top), round(nextWidth), round(nextHeight)];
}

const MAX_STEPS = 100;
const SAME_CHANGE = 1000;

/**
 * Remembers earlier states. Changes with the same name that follow quickly are one step.
 * @template T
 * @param {T} nothing the state at the beginning
 * @param {(state: T) => void} changed
 */
export function createHistory(nothing, changed) {
  let now = nothing;
  /** @type {T[]} */
  let before = [];
  /** @type {T[]} */
  let after = [];
  let last = { name: '', time: 0 };
  /** @param {T} next */
  const go = next => { now = next; last = { name: '', time: 0 }; changed(now); };
  return {
    now: () => now,
    /** @param {T} next @param {string} [name] */
    set: (next, name = '') => {
      if (same(next, now)) return;
      const time = Date.now();
      if (!name || name !== last.name || time - last.time > SAME_CHANGE) before = [...before, now].slice(-MAX_STEPS);
      after = [];
      now = next;
      last = { name, time };
      changed(now);
    },
    /** Start again with another state. @param {T} edits */
    start: edits => { before = []; after = []; go(edits); },
    undo: () => { const next = before.pop(); if (next) { after.push(now); go(next); } },
    redo: () => { const next = after.pop(); if (next) { before.push(now); go(next); } },
    canUndo: () => before.length > 0,
    canRedo: () => after.length > 0,
  };
}
