/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Things that an extension only knows by number, and the memory that it shares with this program.

import { encode } from './postcard.js';

const MAX_THINGS = 500_000;
const strict = new TextDecoder('utf-8', { fatal: true });
const letters = new TextEncoder();

/**
 * @typedef {{ width: number, height: number, data: Uint8Array<ArrayBuffer> | null, drawing: Drawing | null }} Picture
 * @typedef {{ width: number, height: number, steps: any[], pictures: Picture[] }} Drawing
 * @typedef {{ status: number, url: string, headers: Record<string, string>, data: Uint8Array<ArrayBuffer> }} Response
 * @typedef {{ method: string, url: string, headers: Record<string, string>, body: Uint8Array | null, timeout: number, response: Response | null }} Request
 * @typedef {{ data?: Uint8Array, node?: any, nodes?: any[], request?: Request, picture?: Picture, drawing?: Drawing, font?: number, script?: number }} Thing
 */

export class Store {
  constructor() {
    /** @type {Map<number, Thing>} */
    this.things = new Map();
    this.last = 0;
    /** @type {WebAssembly.Memory | null} */
    this.memory = null;
  }

  /** @param {Thing} thing @returns {number} */
  keep(thing) {
    if (this.things.size >= MAX_THINGS) throw new Error('This extension keeps too much.');
    this.last += 1;
    this.things.set(this.last, thing);
    return this.last;
  }

  /** @param {string} text */
  keepText(text) { return this.keep({ data: letters.encode(text) }); }

  /** @template T @param {import('./postcard.js').Shape<T>} shape @param {T} value */
  keepValue(shape, value) { return this.keep({ data: encode(shape, value) }); }

  /** @param {number} number @returns {Thing} */
  get(number) { return this.things.get(number) || {}; }

  /** A copy of a part of the memory. @param {number} at @param {number} size */
  bytes(at, size) {
    const { buffer } = /** @type {WebAssembly.Memory} */ (this.memory);
    [at, size] = [at >>> 0, size >>> 0];
    if (at + size > buffer.byteLength) throw new RangeError('This is outside of the memory.');
    return new Uint8Array(buffer, at, size).slice();
  }

  /** @param {number} at @param {number} size @returns {string | null} nothing if this is no text */
  text(at, size) { try { return strict.decode(this.bytes(at, size)); } catch { return null; } }

  /** A value with its length in front. @param {number} at */
  item(at) { return this.bytes(at + 8, Math.max(0, this.number(at) - 8)); }

  /** @param {number} at */
  number(at) { return new DataView(this.bytes(at, 4).buffer).getInt32(0, true); }

  /** @param {number} at @param {Uint8Array} data */
  write(at, data) { new Uint8Array(/** @type {WebAssembly.Memory} */ (this.memory).buffer).set(data, at >>> 0); }
}
