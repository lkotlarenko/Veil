/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Finds a sheet of paper in a photo. The edges of the picture vote for straight lines, and of all shapes that
// four of these lines make, the one with the most edge along its sides wins.

/**
 * ``data`` has four bytes for each pixel, like ImageData.
 * @typedef {{ width: number, height: number, data: Uint8ClampedArray<ArrayBuffer> }} Pixels
 * @typedef {[number, number]} Point a place in a picture, from 0 to 1
 * @typedef {[Point, Point, Point, Point]} Corners from the top left one, clockwise
 * @typedef {{ angle: number, distance: number, border: boolean }} Line
 */

const EDGE = 320; // The longer side of the picture in which lines are looked for.
const ANGLES = 180;
const LINES = 14;
const SAMPLES = 48;
const BORDER_SUPPORT = 0.45; // A sheet may reach over the border of the photo.
const ENOUGH = 0.56;
const INSIDE = 0.006; // The part of the way to the middle that keeps the table out of the page.

/** @type {Corners} */
export const WHOLE = [[0, 0], [1, 0], [1, 1], [0, 1]];

/** A smaller picture with three values for each pixel. @param {Pixels} picture */
function shrink({ width, height, data }) {
  const scale = Math.min(1, EDGE / Math.max(width, height));
  const [w, h] = [Math.max(8, Math.round(width * scale)), Math.max(8, Math.round(height * scale))];
  const small = new Float32Array(w * h * 3);
  for (let y = 0; y < h; y += 1) {
    const [top, bottom] = [Math.floor(y * height / h), Math.max(Math.floor(y * height / h) + 1, Math.floor((y + 1) * height / h))];
    for (let x = 0; x < w; x += 1) {
      const [left, right] = [Math.floor(x * width / w), Math.max(Math.floor(x * width / w) + 1, Math.floor((x + 1) * width / w))];
      const [stepX, stepY] = [Math.max(1, (right - left) >> 2), Math.max(1, (bottom - top) >> 2)];
      let [r, g, b, count] = [0, 0, 0, 0];
      for (let row = top; row < bottom; row += stepY) for (let column = left; column < right; column += stepX) {
        const at = (row * width + column) * 4;
        r += data[at]; g += data[at + 1]; b += data[at + 2]; count += 1;
      }
      const to = (y * w + x) * 3;
      small[to] = r / count; small[to + 1] = g / count; small[to + 2] = b / count;
    }
  }
  return { w, h, small };
}

/** Make text and grain disappear, so that large edges are left. @param {Float32Array} from @param {number} w @param {number} h */
function blur(from, w, h) {
  const across = new Float32Array(from.length);
  const result = new Float32Array(from.length);
  const weights = [1, 4, 6, 4, 1];
  for (const [source, target, step, length, lines, jump] of /** @type {[Float32Array, Float32Array, number, number, number, number][]} */ ([[from, across, 3, w, h, w * 3], [across, result, w * 3, h, w, 3]])) {
    for (let line = 0; line < lines; line += 1) for (let at = 0; at < length; at += 1) for (let color = 0; color < 3; color += 1) {
      let sum = 0;
      for (let k = -2; k <= 2; k += 1) sum += weights[k + 2] * source[line * jump + Math.min(length - 1, Math.max(0, at + k)) * step + color];
      target[line * jump + at * step + color] = sum / 16;
    }
  }
  return result;
}

/** How strong the change is at each pixel, and its direction towards the brighter side. @param {Float32Array} small @param {number} w @param {number} h */
function changes(small, w, h) {
  const [strength, dx, dy] = [new Float32Array(w * h), new Float32Array(w * h), new Float32Array(w * h)];
  for (let y = 1; y < h - 1; y += 1) for (let x = 1; x < w - 1; x += 1) {
    const at = y * w + x;
    let [best, sum] = [0, 0];
    for (let color = 0; color < 3; color += 1) {
      const value = (/** @type {number} */ column, /** @type {number} */ row) => small[((y + row) * w + x + column) * 3 + color];
      const gx = value(1, -1) + 2 * value(1, 0) + value(1, 1) - value(-1, -1) - 2 * value(-1, 0) - value(-1, 1);
      const gy = value(-1, 1) + 2 * value(0, 1) + value(1, 1) - value(-1, -1) - 2 * value(0, -1) - value(1, -1);
      const size = Math.hypot(gx, gy);
      sum += size;
      if (size > best) { best = size; dx[at] = gx / size; dy[at] = gy / size; }
    }
    strength[at] = (best + sum / 3) / 2;
  }
  return { strength, dx, dy };
}

/** Only the middle of an edge counts, and only edges that stand out. @param {ReturnType<typeof changes>} found @param {number} w @param {number} h */
function thin({ strength, dx, dy }, w, h) {
  /** @type {number[]} */
  const all = [];
  for (let y = 2; y < h - 2; y += 1) for (let x = 2; x < w - 2; x += 1) {
    const at = y * w + x;
    const step = Math.round(dy[at]) * w + Math.round(dx[at]);
    if (strength[at] > 6 && strength[at] >= strength[at + step] && strength[at] >= strength[at - step]) all.push(at);
  }
  const strongest = all.map(at => strength[at]).sort((a, b) => b - a);
  const least = Math.max(8, (strongest[Math.floor(strongest.length * 0.02)] || 0) * 0.08);
  return all.filter(at => strength[at] >= least).sort((a, b) => strength[b] - strength[a]).slice(0, 12_000);
}

/** The straight lines that most edges lie on. @param {number[]} edges @param {ReturnType<typeof changes>} found @param {number} w @param {number} h @returns {Line[]} */
function lines(edges, { strength, dx, dy }, w, h) {
  const reach = Math.ceil(Math.hypot(w, h));
  const wide = 2 * reach + 1;
  const votes = new Float32Array(ANGLES * wide);
  const [cos, sin] = [Math.cos, Math.sin].map(turn => Float32Array.from({ length: ANGLES }, (_, angle) => turn(angle * Math.PI / ANGLES)));
  for (const at of edges) {
    const [x, y] = [at % w, Math.floor(at / w)];
    const middle = Math.round(Math.atan2(dy[at], dx[at]) * ANGLES / Math.PI) + 2 * ANGLES;
    for (let k = -4; k <= 4; k += 1) {
      const angle = (middle + k) % ANGLES;
      votes[angle * wide + Math.round(x * cos[angle] + y * sin[angle]) + reach] += Math.min(strength[at], 90) ** 0.5 * (1 - Math.abs(k) / 8);
    }
  }
  /** @type {Line[]} */
  const best = [];
  const sums = votes.map((vote, at) => vote + (votes[at - 1] || 0) + (votes[at + 1] || 0));
  while (best.length < LINES) {
    let top = 0;
    for (let at = 1; at < sums.length; at += 1) if (sums[at] > sums[top]) top = at;
    if (sums[top] < Math.min(w, h) * 0.6) break;
    const [angle, place] = [Math.floor(top / wide), top % wide];
    const distance = place - reach;
    best.push(sharpen({ angle: angle * Math.PI / ANGLES, distance, border: false }, edges, dx, dy, w));
    for (let k = -7; k <= 7; k += 1) { // The same line, a little off, is not another one.
      const near = (angle + k + ANGLES) % ANGLES;
      const other = near === angle + k ? distance : -distance;
      const [from, to] = [Math.max(0, other + reach - 9), Math.min(wide, other + reach + 10)];
      sums.fill(0, near * wide + from, near * wide + to);
    }
  }
  return [...best, { angle: 0, distance: 0, border: true }, { angle: 0, distance: w - 1, border: true }, { angle: Math.PI / 2, distance: 0, border: true }, { angle: Math.PI / 2, distance: h - 1, border: true }];
}

/** Lay a line exactly through the edges next to it. @param {Line} line @param {number[]} edges @param {Float32Array} dx @param {Float32Array} dy @param {number} w @returns {Line} */
function sharpen(line, edges, dx, dy, w) {
  let { angle, distance } = line;
  for (const near of [3, 1.6]) {
    const [c, s] = [Math.cos(angle), Math.sin(angle)];
    let [n, sx, sy, xx, yy, xy] = [0, 0, 0, 0, 0, 0];
    for (const at of edges) {
      const [x, y] = [at % w, Math.floor(at / w)];
      if (Math.abs(x * c + y * s - distance) > near || Math.abs(dx[at] * c + dy[at] * s) < 0.9) continue;
      n += 1; sx += x; sy += y; xx += x * x; yy += y * y; xy += x * y;
    }
    if (n < 12) break;
    const [mx, my] = [sx / n, sy / n];
    const along = 0.5 * Math.atan2(2 * (xy / n - mx * my), xx / n - mx * mx - (yy / n - my * my));
    let next = along + Math.PI / 2;
    if (Math.cos(next - angle) < 0) next += Math.PI;
    if (Math.abs(Math.sin(next - angle)) > 0.12) break;
    angle = next;
    distance = mx * Math.cos(angle) + my * Math.sin(angle);
  }
  return { ...line, angle, distance };
}

/** @param {Line} a @param {Line} b @returns {Point | null} */
function crossing(a, b) {
  const under = Math.sin(b.angle - a.angle);
  if (Math.abs(under) < 0.35) return null;
  return [(a.distance * Math.sin(b.angle) - b.distance * Math.sin(a.angle)) / under, (b.distance * Math.cos(a.angle) - a.distance * Math.cos(b.angle)) / under];
}

/** @param {Point[]} points */
const areaOf = points => points.reduce((sum, [x, y], at) => { const [nx, ny] = points[(at + 1) % points.length]; return sum + x * ny - nx * y; }, 0) / 2;

/**
 * The corners of the paper, or null if none stands out.
 * @param {Pixels} picture @returns {Corners | null}
 */
export function findPaper(picture) {
  const { w, h, small } = shrink(picture);
  const found = changes(blur(blur(small, w, h), w, h), w, h);
  const edges = thin(found, w, h);
  const all = lines(edges, found, w, h);
  const marked = new Uint8Array(w * h);
  for (const at of edges) marked[at] = 1;

  /** How much of a side is an edge with the brighter side inside. @param {Point} from @param {Point} to @param {boolean} border */
  const support = (from, to, border) => {
    if (border) return BORDER_SUPPORT;
    const length = Math.hypot(to[0] - from[0], to[1] - from[1]) || 1;
    const [nx, ny] = [-(to[1] - from[1]) / length, (to[0] - from[0]) / length]; // Towards the inside.
    let [good, count] = [0, 0];
    for (let k = 1; k < SAMPLES; k += 1) {
      const [x, y] = [from[0] + (to[0] - from[0]) * k / SAMPLES, from[1] + (to[1] - from[1]) * k / SAMPLES];
      if (x < 2 || y < 2 || x > w - 3 || y > h - 3) continue;
      count += 1;
      for (const step of [0, 1, -1, 2, -2]) {
        const at = Math.round(y + ny * step) * w + Math.round(x + nx * step);
        if (!marked[at]) continue;
        const facing = found.dx[at] * nx + found.dy[at] * ny;
        if (Math.abs(facing) > 0.8) { good += facing > 0 ? 1 : 0.55; break; }
      }
    }
    return count > SAMPLES / 4 ? good / count : 0;
  };

  /** @type {{ score: number, corners: Point[] | null }} */
  let best = { score: ENOUGH, corners: null };
  /** @type {[Line, Line][]} */
  const pairs = all.flatMap((a, at) => all.slice(at + 1).filter(b => Math.abs(Math.sin(a.angle - b.angle)) < 0.6).map(b => /** @type {[Line, Line]} */ ([a, b])));
  for (let one = 0; one < pairs.length; one += 1) for (let two = one + 1; two < pairs.length; two += 1) {
    const [[a, c], [b, d]] = [pairs[one], pairs[two]];
    if (a === b || a === d || c === b || c === d || [a, b, c, d].every(line => line.border)) continue;
    const places = [crossing(a, b), crossing(b, c), crossing(c, d), crossing(d, a)];
    if (places.some(place => !place || place[0] < -w * 0.08 || place[1] < -h * 0.08 || place[0] > w * 1.08 || place[1] > h * 1.08)) continue;
    let corners = /** @type {Point[]} */ (places);
    let sides = [b, c, d, a]; // The side that starts at each corner.
    let area = areaOf(corners);
    if (area < 0) { corners = [corners[0], corners[3], corners[2], corners[1]]; sides = [a, d, c, b]; area = -area; }
    if (area < w * h * 0.12 || !convex(corners)) continue;
    const supports = corners.map((corner, at) => support(corner, corners[(at + 1) % 4], sides[at].border));
    const score = (supports.reduce((sum, part) => sum + part, 0) / 4 * 0.7 + Math.min(...supports) * 0.3) * (0.82 + 0.18 * Math.sqrt(Math.min(1, area / (w * h))));
    if (score > best.score) best = { score, corners };
  }
  if (!best.corners) return null;
  const [mx, my] = [0, 1].map(axis => /** @type {Point[]} */ (best.corners).reduce((sum, corner) => sum + corner[axis] / 4, 0));
  return inOrder(best.corners.map(([x, y]) => [Math.min(1, Math.max(0, (x + (mx - x) * INSIDE + 0.5) / w)), Math.min(1, Math.max(0, (y + (my - y) * INSIDE + 0.5) / h))]));
}

/** @param {number[][]} corners with a clockwise order */
export const convex = corners => corners.every(([x, y], at) => {
  const [[ax, ay], [bx, by]] = [corners[(at + 1) % 4], corners[(at + 2) % 4]];
  return (ax - x) * (by - ay) - (ay - y) * (bx - ax) > 0;
});

/** Start with the corner at the top left. @param {number[][]} corners @returns {Corners} */
function inOrder(corners) {
  const first = corners.reduce((best, [x, y], at) => (x + y < corners[best][0] + corners[best][1] ? at : best), 0);
  return /** @type {Corners} */ ([0, 1, 2, 3].map(at => corners[(first + at) % 4]));
}
