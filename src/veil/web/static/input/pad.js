/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What people can choose about their gamepad: which button does what, and how the sticks feel.

import { t } from '../kit/i18n.js';

/**
 * @typedef {'confirm' | 'back' | 'extra' | 'search' | 'prevTab' | 'nextTab' | 'zoomOut' | 'zoomIn' | 'cursor' | 'menu' | 'keyboard' | 'blur' | 'click'} Job
 * @typedef {'button' | 'stick' | 'off'} CursorWay
 * @typedef {'auto' | 'xbox' | 'playstation' | 'nintendo' | 'generic'} Glyphs
 * @typedef {{ buttons: Record<Job, number>, cursor: CursorWay, deadZone: number, speed: number, curve: number, scroll: number, invert: boolean, glyphs: Glyphs }} PadSettings
 */

/** What a button can do, and what people call it. @type {Record<Job, string>} */
export const JOBS = {
  confirm: t('Select'), back: t('Back'), extra: t('More, or save'), search: t('Search'), prevTab: t('Page before'), nextTab: t('Next page'), menu: t('Settings'),
  zoomIn: t('Zoom in, or scroll down'), zoomOut: t('Zoom out, or scroll up'), keyboard: t('On-screen keyboard'), cursor: t('Show or hide the pointer'), blur: t('Blur pictures and videos'), click: t('Click with the pointer'),
};
/** Numbers of the standard layout, which browsers use for every known gamepad. */
export const PLACES = ['south', 'east', 'west', 'north', 'l1', 'r1', 'l2', 'r2', 'select', 'start', 'l3', 'r3', 'up', 'down', 'left', 'right', 'home'];
/** The direction buttons always move, so that nobody can lock themselves out. */
const FIXED = [12, 13, 14, 15];
const LAST = 31;
/** @type {Readonly<PadSettings>} */
export const USUAL = {
  buttons: { confirm: 0, back: 1, extra: 2, search: 3, prevTab: 4, nextTab: 5, zoomOut: 6, zoomIn: 7, cursor: 8, menu: 9, keyboard: 10, blur: 11, click: 7 },
  cursor: 'button', deadZone: 25, speed: 50, curve: 50, scroll: 50, invert: false, glyphs: 'auto',
};
/** A click with the pointer may share its button with these, because they rest while the pointer is there. @type {Job[]} */
const SHARES = ['zoomIn', 'zoomOut', 'prevTab', 'nextTab', 'search', 'keyboard', 'blur'];
const JOB_NAMES = /** @type {Job[]} */ (Object.keys(USUAL.buttons));

/** @param {Job} one @param {Job} other */
const canShare = (one, other) => (one === 'click' && SHARES.includes(other)) || (other === 'click' && SHARES.includes(one));
/** Whether a job can have a button. @param {number} index */
export const isFree = index => Number.isInteger(index) && index >= 0 && index <= LAST && !FIXED.includes(index);
/** What a button does already, if both cannot be there at once. @param {Record<Job, number>} buttons @param {Job} job @param {number} index */
export const conflictOf = (buttons, job, index) => JOB_NAMES.find(other => other !== job && buttons[other] === index && !canShare(job, other)) || null;

/**
 * Give a job another button. What was there before gets the old one, so that every job always has a button.
 * @param {Record<Job, number>} buttons @param {Job} job @param {number} index @returns {Record<Job, number>}
 */
export function assign(buttons, job, index) {
  if (!isFree(index)) return buttons;
  const next = { ...buttons, [job]: index };
  for (const other of JOB_NAMES) {
    if (other === job || next[other] !== index || canShare(job, other)) continue;
    const places = [buttons[job], ...Array.from({ length: LAST + 1 }, (_, place) => place)];
    next[other] = /** @type {number} */ (places.find(place => isFree(place) && place !== index && !conflictOf(next, other, place)));
  }
  return next;
}

/** @param {unknown} value @param {number} usual @param {number} from @param {number} to */
const within = (value, usual, from, to) => (typeof value === 'number' && Number.isFinite(value) ? Math.min(to, Math.max(from, value)) : usual);
/** @template {string} T @param {unknown} value @param {readonly T[]} all @param {T} usual @returns {T} */
const oneOf = (value, all, usual) => (all.includes(/** @type {T} */ (value)) ? /** @type {T} */ (value) : usual);

/** The settings as they can be used, whatever was saved. @param {any} saved @returns {PadSettings} */
export function padSettings(saved) {
  const given = saved && typeof saved === 'object' ? saved : {};
  let buttons = USUAL.buttons;
  for (const job of JOB_NAMES) if (given.buttons && isFree(given.buttons[job]) && given.buttons[job] !== buttons[job]) buttons = assign(buttons, job, given.buttons[job]);
  return {
    buttons, cursor: oneOf(given.cursor, /** @type {const} */ (['button', 'stick', 'off']), USUAL.cursor),
    deadZone: within(given.deadZone, USUAL.deadZone, 5, 60), speed: within(given.speed, USUAL.speed, 0, 100), curve: within(given.curve, USUAL.curve, 0, 100),
    scroll: within(given.scroll, USUAL.scroll, 0, 100), invert: given.invert === true, glyphs: oneOf(given.glyphs, /** @type {const} */ (['auto', 'xbox', 'playstation', 'nintendo', 'generic']), USUAL.glyphs),
  };
}

/**
 * A stick as a direction with a strength from 0 to 1. A stick that rests is never exactly in the middle, so a part around it does nothing.
 * @param {number} x @param {number} y @param {number} deadZone in percent
 */
export function stick(x, y, deadZone) {
  const far = Math.hypot(x, y);
  const strength = Math.min(1, Math.max(0, (far - deadZone / 100) / (1 - deadZone / 100)));
  return strength ? { x: x / far, y: y / far, strength } : { x: 0, y: 0, strength: 0 };
}
/** 50 is the usual speed, 0 a quarter of it and 100 four times as much. @param {number} value */
export const factor = value => 4 ** ((value - 50) / 50);
/** Pixels in a second. With a larger curve, small movements are finer. @param {number} strength @param {PadSettings} settings */
export const speedOf = (strength, { speed, curve }) => 1300 * factor(speed) * strength ** (1 + curve / 50);

/** Which kind of gamepad it is. @param {string} id @returns {Exclude<Glyphs, 'auto'>} */
export function padFamily(id) {
  if (/054c|playstation|dualsense|dualshock|sony/i.test(id)) return 'playstation';
  if (/057e|nintendo|joy-con|switch pro/i.test(id)) return 'nintendo';
  return /045e|xbox|xinput/i.test(id) ? 'xbox' : 'generic';
}
/** What is written on the buttons. A generic one has nothing on its four large buttons that Veil could know. @type {Record<Exclude<Glyphs, 'auto'>, Record<string, string>>} */
export const NAMES = {
  xbox: { south: 'A', east: 'B', west: 'X', north: 'Y', l1: 'LB', r1: 'RB', l2: 'LT', r2: 'RT', select: 'View', start: '☰', l3: 'LS', r3: 'RS', home: 'Xbox', l3stick: 'LS', r3stick: 'RS' },
  playstation: { south: '✕', east: '○', west: '□', north: '△', l1: 'L1', r1: 'R1', l2: 'L2', r2: 'R2', select: 'Create', start: '☰', l3: 'L3', r3: 'R3', home: 'PS', l3stick: 'L', r3stick: 'R' },
  nintendo: { south: 'B', east: 'A', west: 'Y', north: 'X', l1: 'L', r1: 'R', l2: 'ZL', r2: 'ZR', select: '−', start: '+', l3: 'LS', r3: 'RS', home: 'Home', l3stick: 'LS', r3stick: 'RS' },
  generic: { l1: 'L1', r1: 'R1', l2: 'L2', r2: 'R2', select: t('Select'), start: '☰', l3: 'L3', r3: 'R3', home: 'Home', l3stick: 'L', r3stick: 'R' },
};
const WORDS = /** @type {Record<string, string>} */ ({ south: t('Lower button'), east: t('Right button'), west: t('Left button'), north: t('Upper button'), up: t('Up'), down: t('Down'), left: t('Left'), right: t('Right') });
/** A button in words. @param {number} index @param {Exclude<Glyphs, 'auto'>} family */
export const buttonName = (index, family) => { const place = PLACES[index]; return NAMES[family][place] || WORDS[place] || t`Button ${index + 1}`; };

/** Prompts name buttons by what they usually do. This finds the place where that is now. @param {string} place @param {PadSettings} settings */
export function placeNow(place, { buttons }) {
  const index = PLACES.indexOf(place);
  const job = JOB_NAMES.find(name => name !== 'click' && USUAL.buttons[name] === index);
  return job ? PLACES[buttons[job]] || `${buttons[job] + 1}` : place;
}
