/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Where things lie on a page, in points from its upper left corner. Nothing here knows the browser.

/**
 * @typedef {[number, number]} Point
 * @typedef {{ k: 'text' | 'image' | 'ink' | 'mark' | 'shape', x: number, y: number, w: number, h: number, r?: number, o?: number, c?: string, text?: string, size?: number, face?: string, b?: number, i?: number,
 *   al?: string, fill?: string, src?: string, lines?: Point[][], width?: number, f?: 'rect' | 'oval' | 'line' | 'arrow' }} Item
 */

export const SMALLEST = 6;
const RAD = Math.PI / 180;

/** @param {number} value */
export const round = value => Math.round(value * 100) / 100;
/** @param {number} angle */
export const upright = angle => ((angle % 360) + 360) % 360;
/** @param {Item} item */
export const isLine = item => item.k === 'shape' && (item.f === 'line' || item.f === 'arrow');
/** @param {Item} item whether its sides keep their relation */
const isFixed = item => item.k === 'image' || item.k === 'ink';

/** @param {number} x @param {number} y @param {number} angle @returns {Point} */
export function turned(x, y, angle) {
  const [cos, sin] = [Math.cos(angle * RAD), Math.sin(angle * RAD)];
  return [x * cos - y * sin, x * sin + y * cos];
}

/** Move something, but never so far that nobody could reach it any more. @param {Item} item @param {number} dx @param {number} dy @param {Point} page @returns {Item} */
export function moved(item, dx, dy, [wide, high]) {
  const middle = [item.x + item.w / 2 + dx, item.y + item.h / 2 + dy];
  return { ...item, x: round(Math.max(0, Math.min(wide, middle[0])) - item.w / 2), y: round(Math.max(0, Math.min(high, middle[1])) - item.h / 2) };
}

/**
 * Pull a corner. The opposite one stays where it is, also when the thing is turned.
 * @param {Item} item @param {string} part such as "top-left" @param {number} dx @param {number} dy on the page @returns {Item}
 */
export function sized(item, part, dx, dy) {
  const angle = item.r || 0;
  const [sx, sy] = [part.includes('left') ? -1 : 1, part.includes('top') ? -1 : 1];
  const [x, y] = turned(dx, dy, -angle);
  let w = Math.max(SMALLEST, item.w + x * sx);
  let h = item.k === 'text' ? item.h : Math.max(SMALLEST, item.h + y * sy);
  if (isFixed(item)) {
    const scale = Math.max(SMALLEST / Math.min(item.w, item.h), Math.abs(w / item.w - 1) > Math.abs(h / item.h - 1) ? w / item.w : h / item.h);
    [w, h] = [item.w * scale, item.h * scale];
  }
  const [mx, my] = turned(((w - item.w) / 2) * sx, ((h - item.h) / 2) * (item.k === 'text' ? 1 : sy), angle);
  return { ...item, w: round(w), h: round(h), x: round(item.x + item.w / 2 + mx - w / 2), y: round(item.y + item.h / 2 + my - h / 2) };
}

/** The two ends of a line. @param {Item} item @returns {[Point, Point]} */
export function endsOf(item) {
  const [x, y] = [item.x + item.w / 2, item.y + item.h / 2];
  const [dx, dy] = turned(item.w / 2, 0, item.r || 0);
  return [[x - dx, y - dy], [x + dx, y + dy]];
}

/** Lay a line between two places. @param {Item} item @param {Point} from @param {Point} to @returns {Item} */
export function between(item, from, to) {
  const [dx, dy] = [to[0] - from[0], to[1] - from[1]];
  const w = Math.max(SMALLEST, Math.hypot(dx, dy));
  return { ...item, w: round(w), x: round((from[0] + to[0]) / 2 - w / 2), y: round((from[1] + to[1]) / 2 - item.h / 2), r: round(upright(Math.atan2(dy, dx) / RAD)) };
}

/** Pull one end of a line. @param {Item} item @param {string} part "start" or "end" @param {number} dx @param {number} dy */
export function pulled(item, part, dx, dy) {
  const [from, to] = endsOf(item);
  return part === 'start' ? between(item, [from[0] + dx, from[1] + dy], to) : between(item, from, [to[0] + dx, to[1] + dy]);
}

/** Turn something towards a place. It stops at the usual angles by itself. @param {Item} item @param {Point} place @returns {Item} */
export function towards(item, [x, y]) {
  const angle = upright(Math.atan2(y - item.y - item.h / 2, x - item.x - item.w / 2) / RAD + 90);
  const near = Math.round(angle / 45) * 45;
  return { ...item, r: upright(Math.abs(angle - near) < 4 ? near : Math.round(angle)) };
}

/** What somebody drew becomes one thing with a box around it. @param {Point[][]} strokes in points @param {string} c @param {number} width @returns {Item | null} */
export function inked(strokes, c, width) {
  const all = strokes.flat();
  if (!all.length) return null;
  const [xs, ys] = [all.map(([x]) => x), all.map(([, y]) => y)];
  let [left, top] = [Math.min(...xs), Math.min(...ys)];
  let [w, h] = [Math.max(...xs) - left, Math.max(...ys) - top];
  if (w < SMALLEST) { left -= (SMALLEST - w) / 2; w = SMALLEST; }
  if (h < SMALLEST) { top -= (SMALLEST - h) / 2; h = SMALLEST; }
  const part = (/** @type {number} */ value) => Math.round(value * 10000) / 10000;
  return { k: 'ink', x: round(left), y: round(top), w: round(w), h: round(h), c, width, lines: strokes.map(stroke => stroke.map(([x, y]) => [part((x - left) / w), part((y - top) / h)])) };
}

/** Leave out points that change nothing one could see. @param {Point[]} stroke @param {number} least the distance @returns {Point[]} */
export function thinned(stroke, least) {
  const kept = [stroke[0]];
  for (const point of stroke.slice(1)) { const [x, y] = kept[kept.length - 1]; if (Math.hypot(point[0] - x, point[1] - y) >= least) kept.push(point); }
  const last = stroke[stroke.length - 1];
  if (kept[kept.length - 1] !== last) kept.push(last);
  return kept;
}

/** The same curves as in compose.py. @param {Point[]} stroke parts of the box @param {number} w @param {number} h */
export function curve(stroke, w, h) {
  const at = stroke.map(([x, y]) => [round(x * w), round(y * h)]);
  if (at.length === 1) return `M${at[0]}l0.01 0`;
  if (at.length === 2) return `M${at[0]}L${at[1]}`;
  let path = `M${at[0]}`;
  for (let index = 1; index < at.length - 1; index += 1) path += `Q${at[index]} ${[round((at[index][0] + at[index + 1][0]) / 2), round((at[index][1] + at[index + 1][1]) / 2)]}`;
  return `${path}L${at[at.length - 1]}`;
}

/** How large a page is once it is turned. @param {Point} size @param {number} turn @returns {Point} */
export const seen = ([wide, high], turn) => (turn % 180 ? [high, wide] : [wide, high]);
