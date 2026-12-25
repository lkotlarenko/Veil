/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Makes a flat, clean page out of the part of a photo between four corners.

import { t } from '../../kit/i18n.js';

/** @typedef {import('./find.js').Pixels} Pixels */
/** @typedef {import('./find.js').Corners} Corners */
/** @typedef {'colour' | 'grey' | 'black' | 'photo'} Look */
/** @typedef {{ corners: Corners, look: Look, turn: number }} Recipe */

const PAPERS = [Math.SQRT2, 11 / 8.5];
const BLOCK = 24; // Pixels of the page for which the colour of the paper is measured together.

/** Solve equations by elimination. @param {number[][]} rows each with its result at the end */
function solve(rows) {
  const size = rows.length;
  for (let column = 0; column < size; column += 1) {
    let top = column;
    for (let row = column + 1; row < size; row += 1) if (Math.abs(rows[row][column]) > Math.abs(rows[top][column])) top = row;
    [rows[column], rows[top]] = [rows[top], rows[column]];
    const lead = rows[column][column];
    if (Math.abs(lead) < 1e-12) throw new Error(t('The corners lie in one line.'));
    for (let row = 0; row < size; row += 1) {
      if (row === column) continue;
      const part = rows[row][column] / lead;
      for (let at = column; at <= size; at += 1) rows[row][at] -= part * rows[column][at];
    }
  }
  return rows.map((row, at) => row[size] / row[at]);
}

/** Where each place of the page is in the photo. @param {number[][]} corners in pixels @param {number} width @param {number} height */
export function projection(corners, width, height) {
  const places = [[0, 0], [width, 0], [width, height], [0, height]];
  return solve(places.flatMap(([x, y], at) => {
    const [u, v] = corners[at];
    return [[x, y, 1, 0, 0, 0, -u * x, -u * y, u], [0, 0, 0, x, y, 1, -v * x, -v * y, v]];
  }));
}

/**
 * The size of the page. A sheet that was photographed from the side looks too short. How the sides run towards each
 * other tells by how much (Zhang and He, "Whiteboard scanning and image enhancement"). Usual papers get their exact form.
 * @param {number[][]} corners in pixels @param {number} width @param {number} height of the photo @param {number} edge
 * @returns {[number, number]}
 */
export function pageSize(corners, width, height, edge) {
  const far = (/** @type {number} */ a, /** @type {number} */ b) => Math.hypot(corners[a][0] - corners[b][0], corners[a][1] - corners[b][1]);
  const [across, down] = [Math.max(far(0, 1), far(3, 2)), Math.max(far(0, 3), far(1, 2))];
  let ratio = down / across;
  const [m1, m2, m4, m3] = corners.map(([x, y]) => [x - width / 2, y - height / 2]);
  const cross = (/** @type {number[]} */ a, /** @type {number[]} */ b) => a[0] * b[1] - a[1] * b[0];
  /** Twice the area of a triangle. @param {number[]} a @param {number[]} b @param {number[]} c */
  const triangle = (a, b, c) => cross(a, b) + cross(b, c) + cross(c, a);
  const k2 = triangle(m1, m4, m3) / triangle(m2, m4, m3);
  const k3 = triangle(m1, m4, m2) / triangle(m3, m4, m2);
  const n2 = [k2 * m2[0] - m1[0], k2 * m2[1] - m1[1], k2 - 1];
  const n3 = [k3 * m3[0] - m1[0], k3 * m3[1] - m1[1], k3 - 1];
  // How strong the lens is. Only a photo that is tilted both ways tells it, so the answer must be possible for a phone.
  const long = Math.max(width, height);
  const told = Math.abs(n2[2]) > 0.05 && Math.abs(n3[2]) > 0.05 ? -(n2[0] * n3[0] + n2[1] * n3[1]) / (n2[2] * n3[2]) : 0;
  const lens = told > (0.6 * long) ** 2 && told < (1.2 * long) ** 2 ? told : (0.77 * long) ** 2;
  const worked = Math.sqrt(((n3[0] ** 2 + n3[1] ** 2) / lens + n3[2] ** 2) / ((n2[0] ** 2 + n2[1] ** 2) / lens + n2[2] ** 2));
  if (worked > ratio / 1.8 && worked < ratio * 1.8) ratio = worked; // What is far from the visible form is a mistake.
  const form = Math.max(ratio, 1 / ratio);
  const paper = PAPERS.reduce((best, item) => (Math.abs(item / form - 1) < Math.abs(best / form - 1) ? item : best));
  if (Math.abs(paper / form - 1) < 0.05) ratio = ratio > 1 ? paper : 1 / paper;
  const size = Math.min(edge, Math.max(across, down));
  return ratio > 1 ? [Math.max(1, Math.round(size / ratio)), Math.round(size)] : [Math.round(size), Math.max(1, Math.round(size * ratio))];
}

/** @param {Pixels} photo @param {Corners} corners @param {number} edge the longest side of the page @returns {Pixels} */
export function flatten({ width, height, data }, corners, edge) {
  const places = corners.map(([x, y]) => [x * width, y * height]);
  const [w, h] = pageSize(places, width, height, edge);
  const [a, b, c, d, e, f, g, i] = projection(places, w, h);
  const page = new Uint8ClampedArray(w * h * 4);
  let to = 0;
  for (let y = 0.5; y < h; y += 1) for (let x = 0.5; x < w; x += 1) {
    const under = g * x + i * y + 1;
    const u = Math.min(width - 1.001, Math.max(0, (a * x + b * y + c) / under - 0.5));
    const v = Math.min(height - 1.001, Math.max(0, (d * x + e * y + f) / under - 0.5));
    const [left, top] = [u | 0, v | 0];
    const [right, low] = [u - left, v - top];
    const at = (top * width + left) * 4;
    const next = at + width * 4;
    const [w1, w2, w3, w4] = [(1 - right) * (1 - low), right * (1 - low), (1 - right) * low, right * low];
    page[to] = data[at] * w1 + data[at + 4] * w2 + data[next] * w3 + data[next + 4] * w4;
    page[to + 1] = data[at + 1] * w1 + data[at + 5] * w2 + data[next + 1] * w3 + data[next + 5] * w4;
    page[to + 2] = data[at + 2] * w1 + data[at + 6] * w2 + data[next + 2] * w3 + data[next + 6] * w4;
    page[to + 3] = 255;
    to += 4;
  }
  return { width: w, height: h, data: page };
}

/** The colour of the empty paper in every part of the page, with its shadows. @param {Pixels} page */
function paperOf({ width, height, data }) {
  const block = Math.max(4, Math.round(Math.max(width, height) / 2400 * BLOCK * 2));
  const [columns, rows] = [Math.ceil(width / block), Math.ceil(height / block)];
  let paper = new Float32Array(columns * rows * 3);
  const counts = new Uint32Array(256);
  const step = Math.max(1, block >> 3);
  for (let row = 0; row < rows; row += 1) for (let column = 0; column < columns; column += 1) for (let color = 0; color < 3; color += 1) {
    counts.fill(0);
    let count = 0;
    for (let y = row * block; y < Math.min(height, (row + 1) * block); y += step) for (let x = column * block; x < Math.min(width, (column + 1) * block); x += step) {
      counts[data[(y * width + x) * 4 + color]] += 1;
      count += 1;
    }
    let value = 255;
    for (let left = count * 0.2; value > 0; value -= 1) { left -= counts[value]; if (left <= 0) break; }
    paper[(row * columns + column) * 3 + color] = value;
  }
  const around = (/** @type {(values: number[]) => number} */ join) => {
    const next = new Float32Array(paper.length);
    for (let row = 0; row < rows; row += 1) for (let column = 0; column < columns; column += 1) for (let color = 0; color < 3; color += 1) {
      const values = [];
      for (let y = Math.max(0, row - 1); y <= Math.min(rows - 1, row + 1); y += 1) for (let x = Math.max(0, column - 1); x <= Math.min(columns - 1, column + 1); x += 1) values.push(paper[(y * columns + x) * 3 + color]);
      next[(row * columns + column) * 3 + color] = join(values);
    }
    paper = next;
  };
  // Pictures and thick letters are darker than their surroundings. The paper around them covers them, unless they are large.
  const most = [0, 1, 2].map(color => { const sorted = paper.filter((_, at) => at % 3 === color).sort(); return sorted[Math.floor(sorted.length * 0.85)]; });
  around(values => Math.max(...values));
  around(values => Math.max(...values));
  around(values => values.reduce((sum, value) => sum + value, 0) / values.length);
  around(values => values.reduce((sum, value) => sum + value, 0) / values.length);
  paper = paper.map((value, at) => Math.max(value, most[at % 3] * 0.45, 24));
  return { paper, columns, rows, block };
}

/** Make the paper white and the writing dark. This changes the page itself. @param {Pixels} page @param {Look} look */
export function clean(page, look) {
  if (look === 'photo') return page;
  const { width, height, data } = page;
  const { paper, columns, rows, block } = paperOf(page);
  const white = [0, 0, 0];
  for (let y = 0; y < height; y += 1) {
    const row = Math.min(rows - 1, Math.max(0, (y + 0.5) / block - 0.5));
    const [above, low] = [Math.floor(row), row % 1];
    const under = Math.min(rows - 1, above + 1);
    for (let x = 0; x < width; x += 1) {
      const column = Math.min(columns - 1, Math.max(0, (x + 0.5) / block - 0.5));
      const [left, right] = [Math.floor(column), column % 1];
      const next = Math.min(columns - 1, left + 1);
      const at = (y * width + x) * 4;
      for (let color = 0; color < 3; color += 1) {
        const here = (paper[(above * columns + left) * 3 + color] * (1 - right) + paper[(above * columns + next) * 3 + color] * right) * (1 - low)
          + (paper[(under * columns + left) * 3 + color] * (1 - right) + paper[(under * columns + next) * 3 + color] * right) * low;
        white[color] = data[at + color] / here;
      }
      if (look === 'colour') for (let color = 0; color < 3; color += 1) data[at + color] = (white[color] - 0.1) * 255 / 0.8;
      else {
        const light = white[0] * 0.299 + white[1] * 0.587 + white[2] * 0.114;
        data[at] = data[at + 1] = data[at + 2] = look === 'grey' ? (light - 0.1) * 255 / 0.8 : (light - 0.68) * 255 / 0.12;
      }
    }
  }
  return page;
}

/** @param {Pixels} page @param {number} turn quarters, clockwise @returns {Pixels} */
export function turned({ width, height, data }, turn) {
  if (!turn) return { width, height, data };
  const from = new Uint32Array(data.buffer, data.byteOffset, width * height);
  const next = new Uint32Array(width * height);
  const [w, h] = turn === 2 ? [width, height] : [height, width];
  for (let y = 0; y < height; y += 1) for (let x = 0; x < width; x += 1) {
    const [column, row] = turn === 1 ? [height - 1 - y, x] : turn === 2 ? [width - 1 - x, height - 1 - y] : [y, width - 1 - x];
    next[row * w + column] = from[y * width + x];
  }
  return { width: w, height: h, data: new Uint8ClampedArray(next.buffer) };
}

/** @param {Pixels} photo @param {Recipe} recipe @param {number} edge */
export const makePage = (photo, { corners, look, turn }, edge) => turned(clean(flatten(photo, corners, edge), look), turn);
