/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How pages are put side by side, and how large they have to be. Nothing here touches the page of the browser.

/** @typedef {[number, number]} Size the width and height of a page, or zeros if nobody knows */

/** The longer sides that Veil offers, see EDGES in books.py. */
const EDGES = [1200, 1800, 2200, 3200, 4400];
/** What is used for a page of which nobody knows the size. @type {Size} */
const USUAL = [1000, 1500];
/** Pages this much higher than wide are made for scrolling. */
const TALL = 2.2;

/** @param {Size | undefined} size @returns {Size} */
export const known = size => (size && size[0] > 0 && size[1] > 0 ? size : USUAL);

/** Two pages in one picture. @param {Size} size */
export const isWide = size => { const [width, height] = known(size); return width > height * 1.1; };

/** @param {Size[]} sizes */
export function looksLikeStrip(sizes) {
  const shapes = sizes.map(known).map(([width, height]) => height / width).sort((a, b) => a - b);
  return shapes.length > 0 && shapes[Math.floor(shapes.length / 2)] > TALL;
}

/**
 * Put pages together that are seen at the same time. A wide page is a whole spread already.
 * @param {Size[]} sizes @param {boolean} two @param {boolean} alone whether the first page is a cover
 * @returns {number[][]}
 */
export function spreads(sizes, two, alone) {
  /** @type {number[][]} */
  const all = [];
  for (let at = 0; at < sizes.length; at += 1) {
    const pair = two && !(alone && at === 0) && at + 1 < sizes.length && !isWide(sizes[at]) && !isWide(sizes[at + 1]);
    all.push(pair ? [at, at + 1] : [at]);
    if (pair) at += 1;
  }
  return all;
}

/**
 * How large the pages of a spread are on the screen, all with the same height.
 * @param {Size[]} sizes @param {Size} room @param {string} fit @param {number} percent for ``custom`` @param {number} density
 * @returns {Size[]}
 */
export function fitted(sizes, [width, height], fit, percent, density) {
  const highest = Math.max(...sizes.map(size => known(size)[1]));
  const shapes = sizes.map(size => { const [w, h] = known(size); return /** @type {Size} */ ([(w * highest) / h, highest]); });
  const across = shapes.reduce((sum, [w]) => sum + w, 0);
  const scale = fit === 'width' ? width / across : fit === 'height' ? height / highest : fit === 'original' ? 1 / density
    : fit === 'custom' ? ((width / across) * percent) / 100 : Math.min(width / across, height / highest);
  return shapes.map(([w, h]) => [w * scale, h * scale]);
}

/**
 * Choose the size to ask for. 0 is the picture as it is. A drawn page, such as of a PDF, can be sharper than that.
 * @param {Size} size @param {number} shown the width on the screen in real dots @param {boolean} drawn @param {boolean} original
 */
export function edgeFor(size, shown, drawn, original) {
  const [width, height] = known(size);
  if (original && !drawn) return 0;
  const wanted = (shown / width) * Math.max(width, height);
  if (!drawn && wanted >= Math.max(width, height)) return 0;
  return EDGES.find(edge => edge >= wanted * 0.95) || (drawn ? EDGES[EDGES.length - 1] : 0);
}
