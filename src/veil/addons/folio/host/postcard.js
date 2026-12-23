/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The compact format (postcard) in which extensions exchange values with the program that runs them.

/** @template T @typedef {{ read: (from: Reader) => T, write: (to: Writer, value: T) => void }} Shape */

const texts = new TextDecoder();
const letters = new TextEncoder();

export class Reader {
  /** @param {Uint8Array} data */
  constructor(data) {
    this.data = data;
    this.view = new DataView(data.buffer, data.byteOffset, data.byteLength);
    this.at = 0;
  }

  /** @param {number} size @returns {number} the place of so many bytes */
  take(size) {
    const at = this.at;
    if (size > this.data.length - at) throw new Error('This value is cut off.');
    this.at += size;
    return at;
  }

  byte() { return this.data[this.take(1)]; }

  /** @returns {bigint} */
  big() {
    let value = 0n;
    for (let shift = 0n; shift < 70n; shift += 7n) {
      const part = this.byte();
      value |= BigInt(part & 127) << shift;
      if (part < 128) return value;
    }
    throw new Error('This number is too long.');
  }

  /** @returns {number} */
  count() { return Number(this.big()); }

  /** @returns {number} */
  signed() { const value = this.big(); return Number(value & 1n ? -((value + 1n) >> 1n) : value >> 1n); }

  bytes() { const size = this.count(); const at = this.take(size); return this.data.subarray(at, at + size); }
}

export class Writer {
  constructor() {
    /** @type {number[]} */
    this.data = [];
  }

  /** @param {number | bigint} value */
  count(value) {
    let rest = BigInt(value);
    while (rest > 127n) { this.data.push(Number(rest & 127n) | 128); rest >>= 7n; }
    this.data.push(Number(rest));
  }

  /** @param {number} value */
  signed(value) { const whole = BigInt(Math.trunc(value) || 0); this.count(whole < 0n ? -whole * 2n - 1n : whole * 2n); }

  /** @param {Uint8Array} value */
  bytes(value) { this.count(value.length); for (const part of value) this.data.push(part); }

  /** @param {(view: DataView) => void} fill @param {number} size */
  fixed(fill, size) { const part = new Uint8Array(size); fill(new DataView(part.buffer)); this.data.push(...part); }
}

/** @type {Shape<number>} */
export const byte = { read: from => from.byte(), write: (to, value) => { to.data.push(value & 255); } };
/** @type {Shape<boolean>} */
export const bool = { read: from => from.byte() !== 0, write: (to, value) => { to.data.push(value ? 1 : 0); } };
/** @type {Shape<number>} */
export const whole = { read: from => from.signed(), write: (to, value) => to.signed(value) };
/** @type {Shape<number>} */
export const count = { read: from => from.count(), write: (to, value) => to.count(value) };
/** @type {Shape<number>} */
export const float = { read: from => from.view.getFloat32(from.take(4), true), write: (to, value) => to.fixed(view => view.setFloat32(0, value, true), 4) };
/** @type {Shape<number>} */
export const double = { read: from => from.view.getFloat64(from.take(8), true), write: (to, value) => to.fixed(view => view.setFloat64(0, value, true), 8) };
/** @type {Shape<string>} */
export const text = { read: from => texts.decode(from.bytes()), write: (to, value) => to.bytes(letters.encode(value)) };

/** @template T @param {Shape<T>} shape @returns {Shape<T | null>} */
export const maybe = shape => ({
  read: from => (from.byte() ? shape.read(from) : null),
  write: (to, value) => { if (value === null || value === undefined) to.data.push(0); else { to.data.push(1); shape.write(to, value); } },
});

/** @template T @param {Shape<T>} shape @returns {Shape<T[]>} */
export const list = shape => ({
  read: from => { const size = from.count(); const found = []; for (let index = 0; index < size; index += 1) found.push(shape.read(from)); return found; },
  write: (to, value) => { to.count(value.length); for (const item of value) shape.write(to, item); },
});

/** Texts by name. @type {Shape<Record<string, string>>} */
export const table = {
  read: from => { const size = from.count(); const found = []; for (let index = 0; index < size; index += 1) found.push([text.read(from), text.read(from)]); return Object.fromEntries(found); },
  write: (to, value) => { const entries = Object.entries(value); to.count(entries.length); for (const [name, item] of entries) { text.write(to, name); text.write(to, item); } },
};

/** Several values with names, one after the other. @param {Record<string, Shape<any>>} parts @returns {Shape<any>} */
export const record = parts => ({
  read: from => { const found = /** @type {Record<string, any>} */ ({}); for (const name in parts) found[name] = parts[name].read(from); return found; },
  write: (to, value) => { for (const name in parts) parts[name].write(to, value[name]); },
});

/** One of several kinds of values. ``type`` says which. @param {[string, Record<string, Shape<any>>][]} kinds @returns {Shape<any>} */
export const either = kinds => ({
  read: from => { const kind = kinds[from.count()]; if (!kind) throw new Error('This kind of value is not known.'); return { type: kind[0], ...record(kind[1]).read(from) }; },
  write: (to, value) => { const index = kinds.findIndex(([name]) => name === value.type); if (index < 0) throw new Error('This kind of value is not known.'); to.count(index); record(kinds[index][1]).write(to, value); },
});

/** @template T @param {Shape<T>} shape @param {T} value @returns {Uint8Array<ArrayBuffer>} */
export function encode(shape, value) { const to = new Writer(); shape.write(to, value); return Uint8Array.from(to.data); }

/** @template T @param {Shape<T>} shape @param {Uint8Array} data @param {boolean} [exact] whether nothing may be left over @returns {T} */
export function decode(shape, data, exact = false) {
  const from = new Reader(data);
  const value = shape.read(from);
  if (exact && from.at !== data.length) throw new Error('This value has another shape.');
  return value;
}
