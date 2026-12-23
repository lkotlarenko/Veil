/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The only way out of this process: questions and answers with Veil through the standard input and output.
// A message is its length in four bytes, the length of its head in four bytes, the head as JSON, and then data.

/** @typedef {{ head: any, parts: Uint8Array<ArrayBuffer>[] }} Message */

const { stdin, stdout } = Deno;
const MAX_MESSAGE = 128 * 1024 ** 2;
const letters = new TextEncoder();
const texts = new TextDecoder();

/** @param {number} size @returns {Uint8Array<ArrayBuffer>} */
function read(size) {
  const data = new Uint8Array(size);
  for (let at = 0; at < size;) {
    const count = stdin.readSync(data.subarray(at));
    if (!count) Deno.exit(0); // Veil is gone, or does not need this process any more.
    at += count;
  }
  return data;
}

/** Wait for the next message. @returns {Message} */
export function receive() {
  const size = new DataView(read(4).buffer).getUint32(0);
  if (size > MAX_MESSAGE) throw new Error('This message is too long.');
  const data = read(size);
  const length = new DataView(data.buffer).getUint32(0);
  const head = JSON.parse(texts.decode(data.subarray(4, 4 + length)));
  let at = 4 + length;
  const parts = (head.parts || []).map((/** @type {number} */ part) => data.slice(at, at += part));
  return { head, parts };
}

/** @param {any} head @param {Uint8Array[]} [parts] */
export function send(head, parts = []) {
  const text = letters.encode(JSON.stringify({ ...head, parts: parts.map(part => part.length) }));
  const start = new Uint8Array(8);
  const view = new DataView(start.buffer);
  view.setUint32(0, 4 + text.length + parts.reduce((sum, part) => sum + part.length, 0));
  view.setUint32(4, text.length);
  for (const part of [start, text, ...parts]) for (let at = 0; at < part.length;) at += stdout.writeSync(part.subarray(at));
}

/** @param {any} head @param {Uint8Array[]} [parts] @returns {Message} */
export function ask(head, parts) { send(head, parts); return receive(); }
