/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Characters as strokes: shown, numbered, played, turned into a picture, and compared with what somebody draws.

import { STROKES } from './strokes.js';

/**
 * @typedef {[number, number]} Point
 * @typedef {{ d: string, shift: number }} Stroke
 */

const SIZE = 109;
/** A small ゃ stands closer to the character in front of it. */
const STEP = 86;
const POINTS = 24;
const PICTURE = 320;

/** @param {string} sign @returns {Stroke[]} */
export const strokesOf = sign => [...sign].flatMap((part, index) => (STROKES[part] || []).map(d => ({ d, shift: index * STEP })));

/** @param {string} sign */
export const widthOf = sign => SIZE + ([...sign].length - 1) * STEP;

/** Whether somebody asked their device for less movement. */
export const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

/**
 * Points at equal distances along a stroke.
 * @param {import('./parts.js').Host} host @param {Stroke} stroke @returns {Point[]}
 */
export function pointsOf(host, { d, shift }) {
  const path = /** @type {SVGPathElement} */ (host.svg('path', { d }));
  const length = path.getTotalLength();
  return Array.from({ length: POINTS }, (_, index) => {
    const { x, y } = path.getPointAtLength(length * index / (POINTS - 1));
    return [x + shift, y];
  });
}

/** @param {Point[]} points @returns {Point[]} */
function even(points) {
  const lengths = [0];
  for (let index = 1; index < points.length; index += 1) lengths.push(lengths[index - 1] + Math.hypot(points[index][0] - points[index - 1][0], points[index][1] - points[index - 1][1]));
  const total = lengths[lengths.length - 1] || 1;
  let at = 0;
  return Array.from({ length: POINTS }, (_, index) => {
    const wanted = total * index / (POINTS - 1);
    while (at < points.length - 2 && lengths[at + 1] < wanted) at += 1;
    const next = points[at + 1] || points[at];
    const part = Math.max(0, Math.min(1, (wanted - lengths[at]) / ((lengths[at + 1] || lengths[at]) - lengths[at] || 1)));
    return [points[at][0] + (next[0] - points[at][0]) * part, points[at][1] + (next[1] - points[at][1]) * part];
  });
}

/** How far two strokes are apart, on average and at their ends. @param {Point[]} one @param {Point[]} other */
function distance(one, other) {
  const gaps = one.map(([x, y], index) => Math.hypot(x - other[index][0], y - other[index][1]));
  return Math.max(gaps.reduce((sum, gap) => sum + gap, 0) / gaps.length, (gaps[0] + gaps[gaps.length - 1]) / 2 * 0.8);
}

/** People draw a little beside the line. That is fine. */
const NEAR = 19;

/**
 * Compare what somebody drew with the stroke that should come now.
 * @param {Point[]} drawn @param {Point[][]} strokes all strokes @param {number} now @returns {'right' | 'backwards' | 'later' | 'different'}
 */
export function judge(drawn, strokes, now) {
  const line = even(drawn);
  const gap = distance(line, strokes[now]);
  const back = distance([...line].reverse(), strokes[now]);
  const others = strokes.map((stroke, index) => (index > now ? distance(line, stroke) : Infinity));
  if (gap <= NEAR && gap <= back) return 'right';
  if (back <= NEAR) return 'backwards';
  return Math.min(...others) <= NEAR * 0.8 ? 'later' : 'different';
}

/**
 * A character as a drawing.
 * @param {import('./parts.js').Host} host @param {string} sign
 * @param {{ numbers?: boolean, label?: string }} [options]
 */
export function figure(host, sign, { numbers = false, label = '' } = {}) {
  const { svg } = host;
  const strokes = strokesOf(sign);
  const width = widthOf(sign);
  const drawing = /** @type {SVGSVGElement} */ (svg('svg', { viewBox: `0 0 ${width} ${SIZE}`, class: 'kn-figure', ...(label ? { role: 'img', 'aria-label': label } : { 'aria-hidden': 'true' }) }));
  const guides = svg('path', { class: 'kn-guides', d: [...sign].map((_, index) => `M${index * STEP + SIZE / 2} 4V${SIZE - 4}`).join('') + `M4 ${SIZE / 2}H${width - 4}` });
  const below = strokes.map(({ d, shift }) => svg('path', { d, transform: `translate(${shift} 0)`, class: 'kn-below' }));
  const above = /** @type {SVGPathElement[]} */ (strokes.map(({ d, shift }) => svg('path', { d, transform: `translate(${shift} 0)`, class: 'kn-stroke', pathLength: '1' })));
  const marks = numbers ? strokes.map((stroke, index) => {
    const [[x, y], [nextX, nextY]] = pointsOf(host, stroke);
    const length = Math.hypot(nextX - x, nextY - y) || 1;
    const mark = svg('text', { class: 'kn-number', x: String(Math.max(6, Math.min(width - 6, x - (nextX - x) / length * 7))), y: String(Math.max(9, Math.min(SIZE - 3, y - (nextY - y) / length * 7 + 3))) });
    mark.textContent = String(index + 1);
    return mark;
  }) : [];
  drawing.append(guides, ...below, ...above, ...marks);
  /** @type {Animation[]} */
  let running = [];
  const stop = () => { running.forEach(item => item.cancel()); running = []; };
  /** Show the first strokes only. @param {number} count */
  const upTo = count => { stop(); above.forEach((path, index) => { path.style.visibility = index < count ? '' : 'hidden'; }); marks.forEach((mark, index) => { /** @type {SVGElement} */ (mark).style.visibility = index < Math.max(1, count) ? '' : 'hidden'; }); };
  return {
    element: drawing, count: strokes.length, upTo, stop,
    /** Write the character, stroke by stroke. */
    play: () => {
      upTo(strokes.length);
      if (calm()) return;
      let wait = 150;
      running = above.map(path => {
        const time = 250 + path.getTotalLength() * 5;
        const item = path.animate([{ strokeDashoffset: 1 }, { strokeDashoffset: 0 }], { duration: time, delay: wait, fill: 'backwards', easing: 'ease-in-out' });
        wait += time + 200;
        return item;
      });
    },
  };
}

/**
 * The strokes with their numbers as a small picture for another addon. Returns base64.
 * @param {import('./parts.js').Host} host @param {string} sign
 */
export function pictureOf(host, sign) {
  const scale = PICTURE / SIZE;
  const canvas = host.h('canvas', { width: Math.round(widthOf(sign) * scale), height: PICTURE });
  const pen = /** @type {CanvasRenderingContext2D} */ (canvas.getContext('2d'));
  const style = getComputedStyle(document.documentElement);
  /** The picture has its own paper, so it can be read in every theme. @param {string} name */
  const colour = name => style.getPropertyValue(name).trim();
  pen.fillStyle = colour('--qr-paper');
  pen.fillRect(0, 0, canvas.width, canvas.height);
  pen.scale(scale, scale);
  pen.lineCap = 'round';
  pen.lineJoin = 'round';
  pen.lineWidth = 4;
  pen.strokeStyle = colour('--qr-ink');
  const strokes = strokesOf(sign);
  for (const { d, shift } of strokes) { pen.save(); pen.translate(shift, 0); pen.stroke(new Path2D(d)); pen.restore(); }
  pen.font = '700 10px sans-serif';
  pen.textAlign = 'center';
  strokes.forEach((stroke, index) => {
    const [[x, y], [nextX, nextY]] = pointsOf(host, stroke);
    const length = Math.hypot(nextX - x, nextY - y) || 1;
    const place = /** @type {[number, number]} */ ([Math.max(6, x - (nextX - x) / length * 8), Math.max(10, y - (nextY - y) / length * 8 + 3)]);
    pen.lineWidth = 3;
    pen.strokeStyle = colour('--qr-paper');
    pen.strokeText(String(index + 1), ...place);
    pen.fillStyle = colour('--paper-ink');
    pen.fillText(String(index + 1), ...place);
  });
  return canvas.toDataURL('image/png').split(',')[1];
}
