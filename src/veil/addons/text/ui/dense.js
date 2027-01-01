/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Writes bytes with as few characters as possible. The more different characters there are to choose from,
// the more each of them can hold. None of these lists holds a character that joins with its neighbour,
// runs from right to left, or is changed when a program brings text into its normal form.
// The lists belong to the format: any change would make old results unreadable.

/** @typedef {'wide' | 'safe' | 'emoji' | 'letters' | 'ascii'} Density */

/** Every list as steps from one range to the next, in base 36: how far to the first character, and how many follow it. */
const LISTS = {
  wide: 'a9s+52t 23+g4l 2j+wc 1h0+8mb 1mjh+jua',
  safe: 'a9s+52t 23+g4l 2j+wc 1h0+36e',
  emoji: '2pz8 5n fl+w d+8 2+1x 2+2 2+h d+16 5+4 d+g 8+2 6+1q 2 2+4j 2+l 3+1q e+3 2+n j s e 2f+2c 1d+1x 7 4+2 3+2 k+1 8+8 6c+b 81+1a 2+9 2+1d 2+29 2+11 2+b 35+4 4+2 6+6 a+o 8+6 a+2 e+2',
  letters: '1c+9 8+p 7+p 14+1 2 r+m 2+2h 3+a 3+7 2+1g 2+1v a+z 4+57 5d+3 3+1 4+2 2 7 2+2 2 2+j 2+18 8+o 4 4+1 2+3r 9+4l 2+11 a+12 2 a0+9 ej+1h 4 j g+1 5+9 3+e 5+7 3+1 3+l 2+6 2 4+3 4 h i+1 5+b b 9+5 5+1 3+l 2+6 2 3 3+1 z a+9 3+2 h+8 2+2 2+l 2+6 2+1 2+4 4 j g+1 5+9 a c+7 3+1 3+l 2+6 2+1 2+4 4 y+2 5+9 2 i 2+5 4+2 2+3 4+1 2 2+1 4+1 4+2 4+b n m+9 m+7 2+2 2+m 2+f 4 r+2 3 3+1 5+9 h 5+7 2+2 2+m 2+9 2+4 4 w+1 2+1 5+9 2+1 i+8 2+2 2+14 3 h 6+2 9+2 5+9 b+5 6+h 4+n 2+8 2 3+6 w+9 i+1b 2 e+5 b+9 14+1 2 2+4 2+n 2 2+9 2 b 3+4 c+9 5+1 x w+9 n+2 2+3 2+3 2+3 2+3 2+3 2+b 2+2 s+4 38+16 l+a 7+5 5+3 4 4+1 8+2 5+c d 2+9 7+11 2 6 3+16',
  ascii: 'x 2+3 2+1f 2+x',
};
/** So many bits does a character hold. Two characters of a plain keyboard hold 13 bits together. */
const BITS = { wide: 16, safe: 15, emoji: 10, letters: 11, ascii: 13 };
const SIGNS = 91;
export const DENSITIES = /** @type {Density[]} */ (Object.keys(LISTS));

/** @type {Map<Density, { list: Uint32Array, places: Map<number, number> }>} */
const ready = new Map();
/** @param {Density} density */
export function alphabet(density) {
  const known = ready.get(density);
  if (known) return known;
  /** @type {number[]} */
  const list = [];
  let at = 0;
  for (const range of LISTS[density].split(' ')) {
    const [step, more = 0] = range.split('+').map(part => parseInt(part, 36));
    at += step;
    for (let count = 0; count <= more; count += 1) list.push(at + count);
    at += more;
  }
  const made = { list: Uint32Array.from(list), places: new Map(list.map((code, place) => [code, place])) };
  ready.set(density, made);
  return made;
}

/** @param {number[]} codes */
const written = codes => { let text = ''; for (let at = 0; at < codes.length; at += 8192) text += String.fromCodePoint(...codes.slice(at, at + 8192)); return text; };

/** Zeros at the end are left out: whoever reads this thinks of as many as needed. @param {Uint8Array} data @param {Density} density */
export function dense(data, density) {
  const { list } = alphabet(density);
  const width = BITS[density];
  /** @type {number[]} */
  const places = [];
  const put = (/** @type {number} */ value) => { if (density === 'ascii') places.push(Math.floor(value / SIGNS), value % SIGNS); else places.push(value); };
  let hold = 0;
  let count = 0;
  for (const value of data) {
    hold = (hold << 8) | value;
    count += 8;
    while (count >= width) { count -= width; put(hold >>> count); hold &= (1 << count) - 1; }
  }
  if (count) put(hold << (width - count));
  while (places.length && !places[places.length - 1]) places.pop();
  return written(places.map(place => list[place]));
}

/** @param {string} text @param {Density} density @returns {Uint8Array | null} nothing if a character is not in the list */
export function undense(text, density) {
  const { places } = alphabet(density);
  const width = BITS[density];
  const out = new Uint8Array(Math.ceil(text.length * width / 8) + 2);
  let size = 0;
  let hold = 0;
  let count = 0;
  const take = (/** @type {number} */ value) => {
    hold = (hold << width) | value;
    count += width;
    while (count >= 8) { count -= 8; out[size] = hold >>> count; size += 1; hold &= (1 << count) - 1; }
  };
  let first = -1;
  for (const sign of text) {
    const place = places.get(/** @type {number} */ (sign.codePointAt(0)));
    if (place === undefined) return null;
    if (density !== 'ascii') take(place);
    else if (first < 0) first = place;
    else { const value = first * SIGNS + place; if (value >> width) return null; take(value); first = -1; }
  }
  if (first >= 0) { if (first * SIGNS >> width) return null; take(first * SIGNS); }
  if (count) { out[size] = hold << (8 - count); size += 1; }
  return out.slice(0, size);
}
