/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Compares two texts: first line by line, then word by word in lines that changed.

/**
 * @typedef {{ text: string, changed: boolean }} Piece
 * @typedef {{ kind: 'same' | 'less' | 'more' | 'gap', left: number, right: number, pieces: Piece[] }} Row ``left`` and ``right`` are line numbers, or 0. In a gap, ``left`` counts the equal lines that are left out
 */

/** More differences than this take too long. Then the rest counts as different. */
const MAX_LINES = 1500;
const MAX_WORDS = 200;
const MAX_MARKED = 1000;
const MAX_ROWS = 2000;
const AROUND = 3;
const LONGEST = 5000;

/**
 * The shortest way from one list to another, after Myers: which items stay the same.
 * @param {string[]} a @param {string[]} b @param {number} most differences
 * @returns {[number, number][] | null} pairs of places, or null if the lists differ too much
 */
export function pairs(a, b, most) {
  const limit = Math.min(a.length + b.length, most);
  let reach = new Int32Array(2 * limit + 3).fill(-1);
  const middle = limit + 1;
  reach[middle + 1] = 0;
  /** @type {Int32Array[]} */
  const steps = [];
  for (let d = 0; d <= limit; d += 1) {
    steps.push(reach.slice(middle - d - 1, middle + d + 2));
    for (let k = -d; k <= d; k += 2) {
      let x = k === -d || (k !== d && reach[middle + k - 1] < reach[middle + k + 1]) ? reach[middle + k + 1] : reach[middle + k - 1] + 1;
      let y = x - k;
      while (x < a.length && y < b.length && a[x] === b[y]) { x += 1; y += 1; }
      reach[middle + k] = x;
      if (x < a.length || y < b.length) continue;
      /** @type {[number, number][]} */
      const found = [];
      for (let step = d; step >= 0; step -= 1) {
        const old = steps[step];
        const now = x - y;
        const from = (/** @type {number} */ at) => old[at + step + 1];
        const last = now === -step || (now !== step && from(now - 1) < from(now + 1)) ? now + 1 : now - 1;
        const startX = step ? from(last) : 0;
        const startY = step ? startX - last : 0;
        while (x > startX && y > startY && a[x - 1] === b[y - 1]) { x -= 1; y -= 1; found.push([x, y]); }
        [x, y] = [startX, startY];
      }
      return found.reverse();
    }
  }
  return null;
}

/** @param {string} a @param {string} b @returns {[Piece[], Piece[]]} */
function words(a, b) {
  const [left, right] = [a, b].map(line => line.slice(0, LONGEST).match(/[\p{L}\p{M}\p{N}_]+|\s+|[^]/gu) || []);
  const same = a.length > LONGEST || b.length > LONGEST ? null : pairs(left, right, MAX_WORDS);
  // If hardly a word is the same, single marked words only confuse.
  if (!same || same.filter(([x]) => left[x].trim()).length * 4 < Math.min(left.length, right.length)) return [[{ text: a, changed: false }], [{ text: b, changed: false }]];
  const mark = (/** @type {string[]} */ list, /** @type {Set<number>} */ kept) => {
    /** @type {Piece[]} */
    const pieces = [];
    list.forEach((text, index) => {
      const changed = !kept.has(index);
      const last = pieces.at(-1);
      if (last?.changed === changed) last.text += text; else pieces.push({ text, changed });
    });
    return pieces;
  };
  return [mark(left, new Set(same.map(([x]) => x))), mark(right, new Set(same.map(([, y]) => y)))];
}

/** Leave out equal lines that are far from any difference. @param {Row[]} rows */
function folded(rows) {
  /** @type {Row[]} */
  const short = [];
  for (let at = 0; at < rows.length;) {
    let end = at;
    while (end < rows.length && rows[end].kind === 'same') end += 1;
    if (end === at) { short.push(rows[at]); at += 1; continue; }
    const [first, last] = [at ? at + AROUND : at, end < rows.length ? end - AROUND : end];
    if (last - first < 2) short.push(...rows.slice(at, end));
    else short.push(...rows.slice(at, first), { kind: 'gap', left: last - first, right: 0, pieces: [] }, ...rows.slice(last, end));
    at = end;
  }
  return short;
}

/**
 * @param {string} before @param {string} after @param {boolean} loose whether spaces and capital letters count as the same
 * @returns {{ rows: Row[], less: number, more: number, rough: boolean, cut: boolean }}
 */
export function compare(before, after, loose) {
  const [left, right] = [before.split('\n'), after.split('\n')];
  const key = (/** @type {string} */ line) => (loose ? line.replace(/\s+/g, ' ').trim().toLocaleLowerCase() : line);
  const [a, b] = [left.map(key), right.map(key)];
  let start = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start += 1;
  let end = 0;
  while (end < a.length - start && end < b.length - start && a[a.length - 1 - end] === b[b.length - 1 - end]) end += 1;
  const middle = pairs(a.slice(start, a.length - end), b.slice(start, b.length - end), MAX_LINES);
  /** @type {[number, number][]} */
  const same = [
    ...Array.from({ length: start }, (_, index) => /** @type {[number, number]} */ ([index, index])),
    ...(middle || []).map(([x, y]) => /** @type {[number, number]} */ ([x + start, y + start])),
    ...Array.from({ length: end }, (_, index) => /** @type {[number, number]} */ ([a.length - end + index, b.length - end + index])),
    [a.length, b.length],
  ];
  /** @type {Row[]} */
  const rows = [];
  let [x, y, less, more, pairsMarked] = [0, 0, 0, 0, 0];
  for (const [nextX, nextY] of same) {
    const [gone, come] = [left.slice(x, nextX), right.slice(y, nextY)];
    const both = middle ? Math.min(gone.length, come.length, MAX_MARKED - pairsMarked) : 0;
    pairsMarked += both;
    const marked = gone.slice(0, both).map((line, index) => words(line, come[index]));
    gone.forEach((text, index) => rows.push({ kind: 'less', left: x + index + 1, right: 0, pieces: marked[index]?.[0] || [{ text, changed: false }] }));
    come.forEach((text, index) => rows.push({ kind: 'more', left: 0, right: y + index + 1, pieces: marked[index]?.[1] || [{ text, changed: false }] }));
    less += gone.length;
    more += come.length;
    if (nextX < a.length || nextY < b.length) rows.push({ kind: 'same', left: nextX + 1, right: nextY + 1, pieces: [{ text: right[nextY], changed: false }] });
    [x, y] = [nextX + 1, nextY + 1];
  }
  const short = folded(rows);
  return { rows: short.slice(0, MAX_ROWS), less, more, rough: !middle, cut: short.length > MAX_ROWS };
}
