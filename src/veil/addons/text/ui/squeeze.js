/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Makes bytes smaller without losing anything. For every bit, several models guess what comes next: they
// look back one to six bytes, at the word, and at the last place where the same words stood. A small
// network weighs the guesses and learns from every bit. Before it starts, it reads a text with common words,
// so it is also good with a single sentence, where other methods have nothing to learn from yet.
// Only whole numbers are used, so every browser computes exactly the same. What is here belongs to the
// format: any change would make old results unreadable, so a better one needs a tag of its own.

import { PRIMER } from './words/primer.js';

const MODELS = 9;
const INPUTS = MODELS * 2 + 2;
/** How sure a guess is, as a chance of 65536, for every step of 128. */
const CURVE = [22, 36, 60, 98, 162, 267, 439, 720, 1179, 1921, 3108, 4967, 7812, 11982, 17625, 24743, 32768, 40793, 47911, 53554, 57724, 60569, 62428, 63615, 64357, 64816, 65097, 65269, 65374, 65438, 65476, 65500, 65514];
const SQUASH = new Uint16Array(4096);
const STRETCH = new Int16Array(4096);
for (let at = 0; at < 4096; at += 1) {
  const [step, rest] = [at >> 7, at & 127];
  SQUASH[at] = (CURVE[step] * (128 - rest) + CURVE[step + 1] * rest + 64) >> 7;
}
for (let chance = 0, at = 0; chance < 4096; chance += 1) {
  while (at < 4095 && SQUASH[at] >> 4 < chance) at += 1;
  STRETCH[chance] = at - 2048;
}
/** @param {number} value */
const squash = value => SQUASH[value > 2047 ? 4095 : value < -2047 ? 1 : value + 2048];
/** How much a guess moves after having been used so often. */
const RATE = Int32Array.from({ length: 256 }, (_, times) => Math.trunc(65536 * 20 / (20 * times + 23)));

/** @param {number} size so many bits has the address of a place in the memory */
function createModel(size) {
  const memory = new Uint32Array(1 << size); // Sixteen bits for the chance, eight to know the owner, eight for the count.
  const places = new Int32Array(MODELS);
  const hashes = new Int32Array(MODELS);
  const inputs = new Int32Array(INPUTS);
  const weights = new Int32Array(INPUTS * 8).fill(9000);
  const others = new Int32Array(INPUTS * 16).fill(9000);
  let seen = new Uint8Array(1 << 16);
  const last = new Int32Array(1 << 16);
  const limits = [30, 60, 127, 127, 255, 255, 255, 127, 255];
  let length = 0;
  let recent = 0;
  let older = 0;
  let word = 0;
  let before = 0;
  let bits = 1;
  let match = 0;
  let run = 0;
  let chance = 32768;
  let mixed = [0, 0];
  let sets = [0, 0];
  const expected = new Uint32Array(64 * 2).map((_, at) => (at & 1 ? 40000 : 25536));
  let guess = -1;

  const mix = (/** @type {Int32Array} */ table, /** @type {number} */ set) => {
    let sum = 0;
    for (let at = 0; at < INPUTS; at += 1) sum += inputs[at] * table[set + at];
    const value = Math.trunc(sum / 65536);
    return value > 2047 ? 2047 : value < -2047 ? -2047 : value;
  };
  const learn = (/** @type {Int32Array} */ table, /** @type {number} */ set, /** @type {number} */ value, /** @type {number} */ bit) => {
    const miss = ((bit << 16) - squash(value)) >> 4;
    for (let at = 0; at < INPUTS; at += 1) table[set + at] += (inputs[at] * miss * 9 + 0x4000) >> 15;
  };
  const predict = () => {
    for (let at = 0; at < MODELS; at += 1) {
      let hash = Math.imul(hashes[at] ^ Math.imul(bits, 0x2f0b4c47), 0x6b43a9b5);
      hash ^= hash >>> 15;
      const place = hash >>> (32 - size);
      const owner = (hash & 0xff) << 8;
      places[at] = place;
      let value = memory[place];
      if ((value & 0xff00) !== owner) { value = (0x80000000 | owner) >>> 0; memory[place] = value; }
      const times = value & 0xff;
      const now = value >>> 20;
      const known = STRETCH[now];
      inputs[at * 2] = times ? known : 0;
      inputs[at * 2 + 1] = times ? ((now - 2048) * (times > 24 ? 24 : times)) >> 5 : 0;
    }
    guess = -1;
    inputs[INPUTS - 2] = 0;
    if (run > 0) {
      const next = seen[match] | 256;
      const depth = 31 - Math.clz32(bits);
      if (next >> (8 - depth) === bits) {
        guess = (next >> (7 - depth)) & 1;
        const sure = STRETCH[expected[Math.min(run, 63) * 2 + 1] >>> 4];
        inputs[INPUTS - 2] = guess ? sure : -sure;
      }
    }
    inputs[INPUTS - 1] = 256;
    sets = [(31 - Math.clz32(bits)) * INPUTS, Math.min(run, 15) * INPUTS];
    mixed = [mix(weights, sets[0]), mix(others, sets[1])];
    chance = squash((mixed[0] + mixed[1]) >> 1);
    chance = chance < 24 ? 24 : chance > 65512 ? 65512 : chance;
  };
  /** @param {number} bit */
  const update = bit => {
    const aim = bit ? 65535 : 0;
    for (let at = 0; at < MODELS; at += 1) {
      const value = memory[places[at]];
      const times = value & 0xff;
      const now = value >>> 16;
      const next = now + (((aim - now) * RATE[times]) >> 16);
      memory[places[at]] = ((next << 16) | (value & 0xff00) | (times < limits[at] ? times + 1 : times)) >>> 0;
    }
    learn(weights, sets[0], mixed[0], bit);
    learn(others, sets[1], mixed[1], bit);
    if (guess >= 0) {
      const spot = Math.min(run, 63) * 2 + 1;
      expected[spot] += ((guess === bit ? 65535 : 0) - expected[spot]) >> 6;
      if (expected[spot] < 32768) expected[spot] = 32768;
      if (guess !== bit) run = 0;
    }
    bits = (bits << 1) | bit;
    if (bits > 255) { byte(bits & 0xff); bits = 1; }
    predict();
  };
  const hash = (/** @type {number} */ a, /** @type {number} */ b) => { const value = Math.imul(a ^ Math.imul(b, 0x1b873593), 0x4cf5ad43); return value ^ (value >>> 13); };
  /** @param {number} code */
  const byte = code => {
    if (length === seen.length) { const more = new Uint8Array(seen.length * 2); more.set(seen); seen = more; }
    seen[length] = code;
    length += 1;
    older = (older << 8) | (recent >>> 24);
    recent = (recent << 8) | code;
    const lower = code > 64 && code < 91 ? code + 32 : code;
    if ((lower > 96 && lower < 123) || code > 127 || (code > 47 && code < 58)) word = hash(word + 1, lower);
    else if (word) { before = word; word = 0; }
    if (run > 0 && seen[match] === code) { match += 1; run += 1; } else run = 0;
    const key = (hash(recent, older & 0xff) >>> 8) & 0xffff;
    if (!run) {
      match = last[key];
      if (match > 0) while (run < 32 && run < match && seen[match - 1 - run] === seen[length - 1 - run]) run += 1;
      if (run < 4) run = 0;
    }
    last[key] = length;
    hashes[0] = 0;
    hashes[1] = hash(1, recent & 0xff);
    hashes[2] = hash(2, recent & 0xffff);
    hashes[3] = hash(3, recent & 0xffffff);
    hashes[4] = hash(4, recent);
    hashes[5] = hash(hash(5, recent), older & 0xff);
    hashes[6] = hash(hash(6, recent), older & 0xffff);
    hashes[7] = hash(hash(7, word), lower === code || word ? 0 : code);
    hashes[8] = hash(hash(8, word), before ^ (word ? 0 : code));
  };
  byte(0);
  predict();
  return { chance: () => chance, update };
}

/** @param {ReturnType<typeof createModel>} model @param {Uint8Array} data */
function teach(model, data) {
  for (const code of data) for (let bit = 7; bit >= 0; bit -= 1) model.update((code >> bit) & 1);
}

const HALF = 32768;

/** @param {number} size */
function prepared(size) {
  const model = createModel(size);
  teach(model, new TextEncoder().encode(PRIMER));
  return model;
}

/** @param {Uint8Array} data @param {number} size @param {number} check eight bits that tell whether something is broken */
export function squeeze(data, size, check) {
  const model = prepared(size);
  const out = [];
  let low = 0;
  let high = 0xffffffff;
  /** @param {number} bit @param {number} chance */
  const code = (bit, chance) => {
    const span = high - low;
    const middle = low + Math.floor(span / 65536) * chance + Math.floor((span % 65536) * chance / 65536);
    if (bit) high = middle; else low = middle + 1;
    while (((low ^ high) >>> 24) === 0) { out.push(high >>> 24); low = (low << 8) >>> 0; high = ((high << 8) | 255) >>> 0; }
  };
  const put = (/** @type {number} */ value) => { for (let bit = 7; bit >= 0; bit -= 1) { const one = (value >> bit) & 1; code(one, model.chance()); model.update(one); } };
  // A zero is the end. A zero that belongs to the text says so.
  for (const value of data) { put(value); if (!value) code(1, 64); }
  put(0);
  code(0, 64);
  for (let bit = 7; bit >= 0; bit -= 1) code((check >> bit) & 1, HALF);
  // The shortest number that lies between both ends. Everything behind it counts as zero.
  for (let keep = 0; keep <= 32; keep += 1) {
    const unit = 2 ** (32 - keep);
    const value = Math.ceil(low / unit) * unit;
    if (value > high) continue;
    for (let at = 24; at >= 0 && at > 24 - Math.ceil(keep / 8) * 8; at -= 8) out.push((value >>> at) & 255);
    break;
  }
  return Uint8Array.from(out);
}

/** @param {Uint8Array} packed @param {number} size @param {number} most so many bytes may come out @returns {{ data: Uint8Array, check: number } | null} nothing if this is no such text */
export function unsqueeze(packed, size, most) {
  const model = prepared(size);
  let data = new Uint8Array(1024);
  let length = 0;
  let at = 0;
  let low = 0;
  let high = 0xffffffff;
  const next = () => { const value = packed[at] ?? 0; at += 1; return value; };
  let now = 0;
  for (let count = 0; count < 4; count += 1) now = ((now << 8) | next()) >>> 0;
  /** @param {number} chance */
  const read = chance => {
    const span = high - low;
    const middle = low + Math.floor(span / 65536) * chance + Math.floor((span % 65536) * chance / 65536);
    const bit = now <= middle ? 1 : 0;
    if (bit) high = middle; else low = middle + 1;
    while (((low ^ high) >>> 24) === 0) { low = (low << 8) >>> 0; high = ((high << 8) | 255) >>> 0; now = ((now << 8) | next()) >>> 0; }
    return bit;
  };
  for (;;) {
    let value = 1;
    while (value < 256) { const bit = read(model.chance()); model.update(bit); value = (value << 1) | bit; }
    value &= 255;
    if (!value && !read(64)) break;
    if (length >= most || at > packed.length + 64) return null;
    if (length === data.length) { const more = new Uint8Array(length * 2); more.set(data); data = more; }
    data[length] = value;
    length += 1;
  }
  let check = 0;
  for (let count = 0; count < 8; count += 1) check = (check << 1) | read(HALF);
  return { data: data.slice(0, length), check };
}
